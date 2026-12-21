from telegram_flow import phrase, advance, language, status_text
from routing import settings
import asyncio
import io
import time
from aiogram import Bot, Dispatcher, F, BaseMiddleware
from aiogram.filters import Command
from aiogram.types import Message
from aiogram.fsm.storage.redis import RedisStorage, DefaultKeyBuilder
from aiogram.fsm.context import FSMContext
from fastapi import HTTPException
from db import env, Session, User, Inspection, uid, now
from sqlalchemy.exc import IntegrityError
from workflow import submit, MODES

dp = Dispatcher(
    storage=RedisStorage.from_url(
        env["REDIS_URL"],
        key_builder=DefaultKeyBuilder(prefix="sv:fsm", with_bot_id=True),
    )
)


def track_sender(sender):
    # The unique Telegram ID, never a changeable handle or name, owns history.
    telegram = str(sender.id)
    with Session() as db:

        user = db.query(User).filter_by(telegram=telegram).first()
        if user is None:
            user = User(
                telegram=telegram,
                role="telegram",
                department="telegram",
                email=uid() + "@telegram.invalid",
                password="!",
            )
            db.add(user)
            try:
                db.flush()
            except IntegrityError:
                # Two first messages (e.g. an album) can arrive simultaneously.
                db.rollback()
                user = (
                    db.query(User)
                    .filter_by(telegram=telegram)
                    .with_for_update()
                    .first()
                )
                if not user:
                    raise
        if not user.active:
            return None
        timestamp = now()
        user.telegram_first_seen = user.telegram_first_seen or timestamp
        user.telegram_last_seen = timestamp
        user.telegram_username = sender.username
        user.telegram_name = sender.full_name[:300]
        db.commit()
        return user.id


class PrivateSender(BaseMiddleware):
    async def __call__(self, handler, event, data):
        sender = event.from_user
        if (
            event.chat.type != "private"
            or not sender
            or sender.is_bot
            or event.chat.id != sender.id
        ):
            return
        owner = await asyncio.to_thread(track_sender, sender)
        if owner is None:
            return await event.answer("Account disabled.")
        data["owner"] = owner
        return await handler(event, data)


dp.message.outer_middleware(PrivateSender())


@dp.message(Command("start", "help", "upload", "settings"))
async def help_user(message: Message, state: FSMContext):
    with Session() as db:
        default = settings(db).default_mode
    mode = (await state.get_data()).get("mode", default)
    if language(await state.get_data()) == "km":
        return await message.answer(
            "យើងរក្សាទុកលេខសម្គាល់ ឈ្មោះ និងឈ្មោះអ្នកប្រើ Telegram ជាមួយការត្រួតពិនិត្យរបស់អ្នក។\n"
            "ផ្ញើរូបថត ឬប្រើ /inspect សម្រាប់ការត្រួតពិនិត្យ។ "
            + mode
            + "\n/history · /language en · /cancel"
        )
    await message.answer(
        "Your Telegram ID, name and username are recorded with your inspections.\n"
        "Send an image or original JPEG, WebP or PNG file. Add the purpose as a caption. Current mode: "
        + mode
        + "\n/inspect guided inspection · /language km\n/mode FAST | STANDARD | ADVANCED\n/history · /status · /cancel"
    )


@dp.message(Command("language"))
async def choose_language(message: Message, state: FSMContext):
    code = message.text.split()[-1].lower()
    if code not in ("en", "km"):
        return await message.answer("/language km · /language en")
    await state.update_data(preferred_language=code)
    await help_user(message, state)


@dp.message(Command("mode"))
async def mode(message: Message, state: FSMContext):
    value = message.text.split()[-1].upper()
    if value not in MODES:
        return await message.answer(phrase("mode", await state.get_data()))
    await state.update_data(mode=value, step="photo")
    await message.answer(value)


@dp.message(Command("history", "reports", "status"))
async def history(message: Message, owner: int, state: FSMContext):
    data = await state.get_data()
    with Session() as db:
        items = (
            db.query(Inspection)
            .filter_by(owner=owner, source="telegram")
            .order_by(Inspection.id.desc())
            .limit(10)
        )
        text = "\n".join(i.ref() + " · " + status_text(i.status, data) for i in items)
    await message.answer(text or phrase("empty", await state.get_data()))


@dp.message(F.text)
async def guide(message: Message, owner: int, state: FSMContext):
    new, question = await asyncio.to_thread(
        advance, await state.get_data(), message.text, owner
    )
    await state.set_data(new)
    await message.answer(phrase(question, new))


albums = {}


@dp.message(F.photo | F.document)
async def scan(message: Message, owner: int, state: FSMContext):
    started = time.time()
    key = (owner, message.media_group_id or message.message_id)
    if key in albums:
        albums[key].append(message)
        return
    albums[key] = [message]
    try:
        data = await state.get_data()
        if data.get("step") in ("vehicle", "purpose", "mode"):
            return await message.answer(phrase(data["step"], data))

        # aiogram returns an unhashable SendMessage awaitable. gather needs
        # hashable inputs, so await it inside a coroutine for photos and albums.
        async def acknowledge():
            return await message.answer(phrase("received", data))

        if message.media_group_id:
            # Keep the album collection window open while sending the acknowledgement.
            confirmation, _ = await asyncio.gather(acknowledge(), asyncio.sleep(1.2))
        batch = sorted(albums.pop(key), key=lambda m: m.message_id)
        files = [m.photo[-1] if m.photo else m.document for m in batch]
        if (
            len(files) > 12
            or any((f.file_size or 0) > 12582912 for f in files)
            or sum(f.file_size or 0 for f in files) > 60 * 1024**2
        ):
            return await message.answer(phrase("limit", data))
        gate = asyncio.Semaphore(3)

        async def download(f):
            async with gate:
                buf = io.BytesIO()
                await message.bot.download(f, destination=buf)
                return buf.getvalue()

        if message.media_group_id:
            images = await asyncio.gather(*(download(f) for f in files))
        else:
            image, confirmation = await asyncio.gather(
                download(files[0]), acknowledge()
            )
            images = [image]
        setting = data.get("mode")

        if not setting:
            with Session() as db:
                setting = settings(db).default_mode

        def create():
            with Session() as db:
                user = db.get(User, owner)
                if not user.active or user.telegram != str(message.from_user.id):
                    raise HTTPException(403, "Account changed")
                return submit(
                    db,
                    user,
                    images,
                    setting,
                    (
                        data.get("purpose")
                        or next((m.caption for m in batch if m.caption), "Quick scan")
                    )[:180],
                    vehicle=data.get("vehicle"),
                    source="telegram",
                    telegram_messages=[m.message_id for m in batch],
                    confirmation=(
                        (message.bot.id, confirmation.message_id)
                        if confirmation
                        else None
                    ),
                    telegram_language=language(data),
                    request_key=f"{message.bot.id}:{message.from_user.id}:{key[1]}",
                )

        item = await asyncio.to_thread(create)
        print(
            f"telegram_upload inspection={item.id} mode={setting} start={started:.3f} posted={int(message.date.timestamp())} queued={time.time():.3f}",
            flush=True,
        )
        await state.set_data({"preferred_language": language(data), "mode": setting})
    except HTTPException as e:
        await message.answer(
            e.detail if language(data) == "en" else phrase("invalid", data)
        )
    finally:
        albums.pop(key, None)


def polling_config():
    from telegram_config import configuration

    with Session() as db:
        enabled, token, _, revision = configuration(db)
        return (
            token if enabled and env.get("TELEGRAM_MODE") != "webhook" else "",
            revision,
        )


async def poll(bot, redis, revision):
    key = "sv:telegram:poll:" + revision
    offset = None
    pending = set()
    failed_until = 0
    loop = asyncio.get_running_loop()

    async def deliver(update):
        nonlocal failed_until
        try:
            await dp.feed_update(bot, update)
        except Exception as exc:
            print(f"telegram_update_failed error={type(exc).__name__}", flush=True)
            failed_until = loop.time() + 30

    try:
        while True:
            updates = await bot.get_updates(
                offset=offset,
                timeout=4,
                allowed_updates=["message"],
                request_timeout=12,
            )
            if await asyncio.to_thread(polling_config) != (bot.token, revision):
                return
            state = "delivery_error" if loop.time() < failed_until else "connected"
            await redis.set(key, state, ex=30)
            for update in updates:
                # Keep receiving while an album waits for photos in subsequent batches.
                if len(pending) >= 100:
                    await asyncio.wait(pending, return_when=asyncio.FIRST_COMPLETED)
                task = asyncio.create_task(deliver(update))
                pending.add(task)
                task.add_done_callback(pending.discard)
                offset = update.update_id + 1
            # Give incoming photos first use of the warm long-poll connection
            # for getFile before opening the next poll. Never wait for an album.
            if pending and any(
                getattr(getattr(u, "message", None), "photo", None) for u in updates
            ):
                await asyncio.wait(
                    pending.copy(), timeout=0.08, return_when=asyncio.FIRST_COMPLETED
                )
    finally:
        await asyncio.gather(*pending)


async def main():
    from redis.asyncio import Redis
    from aiogram.exceptions import (
        TelegramConflictError,
        TelegramUnauthorizedError,
        TelegramRetryAfter,
    )

    async with Redis.from_url(env["REDIS_URL"]) as redis:
        while True:
            token, revision = await asyncio.to_thread(polling_config)
            key = "sv:telegram:poll:" + revision
            if not token:
                await asyncio.sleep(4)
                continue
            delay = 5
            try:
                async with Bot(token=token) as bot:
                    await poll(bot, redis, revision)
                continue
            except TelegramConflictError:
                state = "conflict"
                delay = 15
            except TelegramUnauthorizedError:
                state = "unauthorized"
                delay = 15
            except TelegramRetryAfter as exc:
                state = "retrying"
                delay = exc.retry_after
            except Exception:
                # Telegram request exceptions can contain the full token URL.
                state = "unavailable"
            await redis.set(key, state, ex=delay + 15)
            await asyncio.sleep(delay)


if __name__ == "__main__":
    asyncio.run(main())
