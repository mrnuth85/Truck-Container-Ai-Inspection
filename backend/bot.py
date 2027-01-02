from driver_advice import cleared
from telegram_flow import phrase, advance, language, status_text
from routing import settings
import asyncio
import io
import time
from aiogram import Bot, Dispatcher, F, BaseMiddleware
from aiogram.filters import Command
from aiogram.exceptions import TelegramAPIError
from aiogram.types import Message
from db import TelegramGroup
from telegram_welcome import languages, menu, welcome
from aiogram.fsm.storage.redis import RedisStorage, DefaultKeyBuilder
from aiogram.fsm.context import FSMContext
from fastapi import HTTPException
from db import env, Session, User, Inspection, TelegramConfirmation, uid, now
from sqlalchemy.exc import IntegrityError
from workflow import submit, MODES
from video import extract_frames
from telegram_config import MAX_VIDEO_BYTES, bot_session

dp = Dispatcher(
    storage=RedisStorage.from_url(
        env["REDIS_URL"],
        key_builder=DefaultKeyBuilder(prefix="sv:fsm", with_bot_id=True),
    )
)


@dp.callback_query(F.data.startswith("sv:"))
async def result_action(query):
    from telegram_actions import respond

    chat = query.message.chat if query.message else None
    if not chat or chat.type != "private" or chat.id != query.from_user.id:
        await query.answer("Unavailable · មិនអាចប្រើបានទេ")
        return
    try:
        answer = await asyncio.to_thread(respond, query.data, chat.id)
    except (OSError, HTTPException):
        answer = "Action failed · មិនអាចអនុវត្តបានទេ"
    await query.answer(answer)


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
        data["received_ms"] = time.time_ns() // 1_000_000
        owner = await asyncio.to_thread(track_sender, sender)
        if owner is None:
            return await event.answer("Account disabled.")
        data["owner"] = owner
        return await handler(event, data)


dp.message.outer_middleware(PrivateSender())


def preferences(data):
    return {k: data[k] for k in ("mode", "preferred_language") if k in data}


def menu_text(message, lang):
    with Session() as db:
        group = db.get(TelegramGroup, 1)
        sharing = bool(group and group.enabled and group.alerts and group.bot == message.bot.id)
    return welcome(lang, sharing)


@dp.message(Command("start"))
async def start_user(message: Message, state: FSMContext):
    data = await state.get_data()
    lang = language(data)
    # Starting fresh must accept a photo even after an unfinished guided prompt.
    if data.get("step") in ("purpose", "mode", "vehicle"):
        await state.set_data(preferences(data))
    await message.answer(menu_text(message, lang), reply_markup=menu(lang))


@dp.callback_query(F.data.in_({"menu:inspect", "menu:history", "menu:language", "menu:km", "menu:en"}))
async def menu_action(query, state: FSMContext):
    message = query.message
    sender = query.from_user
    if (not isinstance(message, Message) or message.chat.type != "private"
            or message.chat.id != sender.id or sender.is_bot):
        return await query.answer("មិនអាចប្រើបានទេ")
    # Callback queries do not pass through PrivateSender's message middleware.
    owner = await asyncio.to_thread(track_sender, sender)
    if owner is None:
        return await query.answer("គណនីនេះត្រូវបានផ្អាក។", show_alert=True)
    await query.answer()
    action = query.data.split(":")[1]
    data = await state.get_data()
    if action == "history":
        return await history(message, owner, state)
    if action == "inspect":
        await state.set_data(dict(preferences(data), step="photo"))
        return await message.answer(phrase("photo", data))
    if action == "language":
        prompt = "សូមជ្រើសរើសភាសា" if language(data) == "km" else "Choose a language"
        return await message.edit_text(prompt, reply_markup=languages())
    await state.update_data(preferred_language=action)
    return await message.edit_text(menu_text(message, action), reply_markup=menu(action))


@dp.message(Command("help", "upload", "settings"))
async def help_user(message: Message, state: FSMContext):
    data = await state.get_data()
    with Session() as db:
        policy = settings(db)
    current = data.get("mode") or policy.default_mode
    if language(data) == "km":
        text = (
            f"ផ្ញើរូបថត JPEG, PNG ឬ WebP រហូតដល់ {policy.upload_limit} រូប។\n"
            f"របៀបបច្ចុប្បន្ន · {current}\n\n"
            "/inspect · ពិនិត្យតាមជំហាន\n/history · ប្រវត្តិពិនិត្យ\n"
            "/mode FAST | STANDARD | ADVANCED\n/language en · English\n/cancel · បោះបង់\n\n"
            "យើងរក្សាទុកលេខសម្គាល់ ឈ្មោះ និងឈ្មោះអ្នកប្រើ Telegram ជាមួយការត្រួតពិនិត្យរបស់អ្នក។"
        )
    else:
        text = (
            f"Send an image or up to {policy.upload_limit} JPEG, PNG or WebP files.\n"
            f"Current mode · {current}\n\n"
            "/inspect · Guided inspection\n/history · Past inspections\n"
            "/mode FAST | STANDARD | ADVANCED\n/language km · ភាសាខ្មែរ\n/cancel · Cancel setup\n\n"
            "Your Telegram ID, name and username are recorded with your inspections."
        )
    await message.answer(text)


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
        permission = "✅ Cleared for use" if language(data) == "en" else "✅ អនុញ្ញាតឱ្យប្រើប្រាស់"
        text = "\n".join(
            i.ref() + " · " + (permission if cleared(db, i) else status_text(i.status, data))
            for i in items
        )
    await message.answer(text or phrase("empty", await state.get_data()))


@dp.message(F.text)
async def guide(message: Message, owner: int, state: FSMContext):
    new, question = await asyncio.to_thread(
        advance, await state.get_data(), message.text, owner
    )
    await state.set_data(new)
    await message.answer(phrase(question, new))


albums = {}


video_sends = {}  # media group id -> videos received from that send


@dp.message(
    F.video
    | F.video_note
    | F.animation
    | F.document.mime_type.startswith("video/")
    | F.document.file_name.lower().endswith(
        (".mp4", ".mov", ".mkv", ".webm", ".avi", ".m4v", ".3gp")
    )
)
async def scan_video(message: Message, owner: int, state: FSMContext, received_ms: int):
    # Videos sent together share a media group. Count before the first await.
    if group := message.media_group_id:
        key = (message.chat.id, group)
        position = video_sends[key] = video_sends.get(key, 0) + 1
        if len(video_sends) > 1000:
            video_sends.pop(next(iter(video_sends)))
        with Session() as db:
            limit = settings(db).video_send_limit
        if position > limit:
            # Say it once, however many videos are over the limit.
            if position == limit + 1:
                data = await state.get_data()
                await message.answer(phrase("video_limit", data).format(limit=limit))
            return
    await process_video(message, owner, state, received_ms)


async def process_video(message: Message, owner: int, state: FSMContext, received_ms: int):
    data = await state.get_data()
    if data.get("step") in ("vehicle", "purpose", "mode"):
        return await message.answer(phrase(data["step"], data))
    file = (
        message.video or message.video_note or message.animation or message.document
    )
    if (file.file_size or 0) > MAX_VIDEO_BYTES:
        return await message.answer(phrase("video", data))
    receipt = None
    try:
        try:
            receipt = await message.answer(phrase("received_video", data))
        except (TelegramAPIError, TimeoutError, OSError):
            pass
        buf = io.BytesIO()
        info = await message.bot.get_file(file.file_id, request_timeout=900)
        await message.bot.download_file(info.file_path, buf, timeout=900)
        with Session() as db:
            policy = settings(db)
        frames = await asyncio.to_thread(
            extract_frames, buf.getvalue(), policy.video_frame_limit
        )
        if not frames:
            return await message.answer(phrase("video", data))
        setting = data.get("mode") or policy.default_mode

        def create():
            with Session() as db:
                user = db.get(User, owner)
                if not user.active or user.telegram != str(message.from_user.id):
                    raise HTTPException(403, "Account changed")
                item = submit(
                    db,
                    user,
                    frames,
                    setting,
                    (data.get("purpose") or message.caption or "Video scan")[:180],
                    vehicle=data.get("vehicle"),
                    source="telegram",
                    telegram_messages=[message.message_id] * len(frames),
                    telegram_bot_id=message.bot.id,
                    telegram_arrivals=[received_ms] * len(frames),
                    confirmation=(message.bot.id, receipt.message_id) if receipt else None,
                    telegram_language=language(data),
                    request_key=f"{message.bot.id}:{message.from_user.id}:{message.message_id}",
                    video=True,
                )
                saved = db.get(TelegramConfirmation, item.id) if receipt else None
                return item, saved and saved.message_id == receipt.message_id

        item, tracked = await asyncio.to_thread(create)
        if tracked:
            receipt = None
        print(f"telegram_video inspection={item.id} frames={len(frames)}", flush=True)
        await state.set_data({"preferred_language": language(data), "mode": setting})
    except HTTPException as e:
        await message.answer(
            e.detail if language(data) == "en" else phrase("invalid", data)
        )
    finally:
        if isinstance(receipt, Message):
            try:
                await receipt.delete()
            except (TelegramAPIError, TimeoutError, OSError):
                pass


@dp.message(F.photo | F.document)
async def scan(message: Message, owner: int, state: FSMContext, received_ms: int):
    started = received_ms / 1000
    key = (owner, message.media_group_id or message.message_id)
    if key in albums:
        albums[key].append((message, received_ms))
        return
    albums[key] = [(message, received_ms)]
    receipt = None
    try:
        data = await state.get_data()
        if data.get("step") in ("vehicle", "purpose", "mode"):
            return await message.answer(phrase(data["step"], data))

        if message.media_group_id:
            await asyncio.sleep(1.2)
        batch, arrivals = zip(
            *sorted(albums.pop(key), key=lambda pair: pair[0].message_id)
        )
        files = [m.photo[-1] if m.photo else m.document for m in batch]
        with Session() as db:
            policy = settings(db)
        if (
            len(files) > policy.upload_limit
            or any((f.file_size or 0) > 12582912 for f in files)
            or sum(f.file_size or 0 for f in files) > 60 * 1024**2
        ):
            return await message.answer(phrase("limit", data).format(limit=policy.upload_limit))
        gate = asyncio.Semaphore(3)

        async def download(f):
            async with gate:
                buf = io.BytesIO()
                await message.bot.download(f, destination=buf)
                return buf.getvalue()

        async def acknowledge():
            # An unavailable receipt must never prevent analysis.
            try:
                async with asyncio.timeout(3):
                    return await message.answer(phrase("received", data))
            except (TelegramAPIError, TimeoutError, OSError):
                return None

        receipt, *images = await asyncio.gather(
            acknowledge(), *(download(f) for f in files), return_exceptions=True
        )
        if isinstance(receipt, BaseException):
            raise receipt
        for image in images:
            if isinstance(image, BaseException):
                raise image
        setting = data.get("mode") or policy.default_mode

        def create():
            with Session() as db:
                user = db.get(User, owner)
                if not user.active or user.telegram != str(message.from_user.id):
                    raise HTTPException(403, "Account changed")
                item = submit(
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
                    telegram_bot_id=message.bot.id,
                    telegram_arrivals=arrivals,
                    confirmation=(message.bot.id, receipt.message_id) if receipt else None,
                    telegram_language=language(data),
                    request_key=f"{message.bot.id}:{message.from_user.id}:{key[1]}",
                )

                # A redelivered update may return an existing inspection.
                saved = db.get(TelegramConfirmation, item.id) if receipt else None
                return item, saved and saved.message_id == receipt.message_id

        item, tracked = await asyncio.to_thread(create)
        if tracked:
            receipt = None
        print(
            f"telegram_upload inspection={item.id} mode={setting} start={started:.3f} posted={int(message.date.timestamp())} queued={time.time():.3f}",
            flush=True,
        )
        await state.set_data({"preferred_language": language(data), "mode": setting})
    except HTTPException as e:
        if e.status_code == 422:
            from telegram_screening import WARNINGS, NEXT_STEP
            return await message.answer(WARNINGS["UnverifiedPhoto"] + NEXT_STEP)
        await message.answer(
            e.detail if language(data) == "en" else phrase("invalid", data)
        )
    finally:
        albums.pop(key, None)
        if isinstance(receipt, Message):
            try:
                await receipt.delete()
            except (TelegramAPIError, TimeoutError, OSError):
                pass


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
                allowed_updates=["message", "callback_query"],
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
                async with Bot(token=token, session=bot_session()) as bot:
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
