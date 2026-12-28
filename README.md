# SV AI Damage Inspector

Inspect vehicle photos from a browser or Telegram, review annotated damage and Khmer or English findings, and export inspection reports. This guide runs the application locally with Docker and **reuses your existing MySQL and Redis containers**.

[Deploy on a VPS using port 8087](docs/vps-8087.md) · [Local install](#1-prepare-docker) · [Database and Redis](#2-choose-your-database-setup) · [First login](#3-start-and-verify) · [AI providers](#4-configure-a-vision-provider) · [Telegram](#5-connect-the-telegram-bot) · [Troubleshooting](#troubleshooting)

> **Already installed?** Start Docker and double-click `Start.command` on macOS. Keep your existing `.env`. Open [localhost:8087](http://localhost:8087) after verification finishes.

## 1. Prepare Docker

Use Docker Desktop on macOS or Docker Engine with Compose v2.24+ on Linux. The terminal scripts use a POSIX shell, Bash, curl and lsof. Docker builds the Python backend and Node frontend. The first build needs internet access. Install Git to clone the repository.

```sh
git clone https://github.com/mrtimdev/sv-ai-damage-inspector.git
cd sv-ai-damage-inspector
docker info --format '{{.ServerVersion}}'
docker compose version
docker ps -a --format 'table {{.Names}}\t{{.Image}}\t{{.Status}}'
```

If you already have a checkout, run the remaining commands from its root. Check that both containers appear in the same Docker context.

| Dependency | Required container name for scripts | Address from the app |
| --- | --- | --- |
| MySQL | `mysql-container` | `mysql-container:3306` |
| Redis | `Redis-On-Mac` | `redis://Redis-On-Mac:6379/0` |

The launcher starts stopped dependencies, creates the external network `sv-damage-shared` if missing and connects both containers. It leaves their existing networks and volumes in place. Use internal ports even if MySQL is published on host port 3307. Inside a container, `localhost` points back to that container.

The default Compose file publishes only the web gateway on `127.0.0.1:8087`. The API, workers and bot use the shared network. A local `docker-compose.override.yml` can change the binding and is excluded from Git.

## 2. Choose your database setup

Back up existing data before running migrations. Choose **one** path.

### A. New application database and account

If the containers exist, Redis accepts the default connection and the application account has never been created, go straight to [step 3](#3-start-and-verify). The launcher generates `.env` and prompts for provisioning when MySQL rejects the initial connection.

### B. Existing installation, existing MySQL account or authenticated Redis

For an existing installation, restore the original private `.env` before starting. Preserve `ENCRYPTION_MASTER_KEY` to decrypt saved bot and provider credentials. A fresh clone does not include the database, evidence volume or secrets. See [backup and restore](docs/operations.md#backups) when moving machines.

For a **new** installation that needs custom credentials, generate the settings before launch. The following command needs only Python 3's standard library and skips an existing `.env`.

```sh
python3 scripts/configure.py
```

Without local Python, run the launcher in step 3 once, cancel at the provisioning prompt or stop after the Redis authentication error, then edit the generated `.env` and rerun it. Copying `.env.example` alone leaves the secret fields empty.

Edit only the relevant fields in `.env`. Keep all generated secrets private.

| Setting | Value |
| --- | --- |
| `MYSQL_HOST`, `MYSQL_PORT` | `mysql-container`, `3306` |
| `MYSQL_DATABASE` | Keep `sv_ai_damage_inspector`. The backend and preflight require this exact schema. |
| `MYSQL_USER`, `MYSQL_PASSWORD` | Dedicated application account and its actual password. The backend rejects `root`. Keep the generated password if provisioning a new account. |
| `REDIS_URL` | Default `redis://Redis-On-Mac:6379/0`. For password authentication use `redis://:ENCODED_PASSWORD@Redis-On-Mac:6379/0`. For ACLs insert the encoded username before the password colon. |
| `APP_PORT`, `APP_BASE_URL` | Defaults are `8087` and `http://localhost:8087`. Keep them in sync. The launcher checks port 8087 explicitly. |

The MySQL account must accept connections from the Docker network. The provisioning script grants SELECT, INSERT, UPDATE, DELETE, CREATE, ALTER, INDEX and REFERENCES on the application schema. Ask the database owner to check those grants if using an existing account. Avoid flushing shared Redis data.

## 3. Start and verify

**macOS** — double-click `Start.command` in Finder or run it in Terminal.

```sh
./Start.command
```

**Linux** — use an interactive terminal for the first run.

```sh
./scripts/start.sh
./scripts/verify.sh
```

1. If prompted to create the schema and account, type `CREATE` **only for a new** `sv_damage_app` **account**. Enter the existing MySQL root password at the hidden prompt. The script uses it once inside `mysql-container`. It cannot reset an existing account. Cancel if you expected an existing login to work.
2. Setup runs migrations. If there is no active admin, enter your administrator email and confirm a password of at least 12 characters. There is no default dashboard password.
3. Wait for `Web, API, database, Redis and Celery checks passed.` Open [the dashboard](http://localhost:8087) and sign in with the admin credentials. The macOS launcher opens it automatically.

Check the installation at any time with these commands.

```sh
docker compose ps -a
curl -fsS http://localhost:8087/api/v1/ready
./scripts/verify.sh
```

Expect `setup` to exit with code 0. The long-running services are `web`, `api`, `worker`, `notifications`, `exports`, `scheduler` and `bot`. The bot waits until enabled. The [API docs](http://localhost:8087/api/docs) are available through the same gateway.

### Sign-in and trusted devices

Standard sign-ins last eight hours. **Remember me** is off by default. Select it only on a private device. Remembered sessions have no server-side expiry. The app renews a 365-day HttpOnly cookie when it loads your account. Clearing cookies or leaving the app unopened beyond that period requires another sign-in. Use the account icon to revoke a lost device's session. Signing out removes the current session. Changing or resetting a password revokes all sessions.

Redis limits sign-in to eight failed or pending attempts per normalized email and 60 per client IP over five minutes. The login page shows the wait from the server’s `Retry-After` header. Docker Compose sets `LOGIN_PROXY_HOST=web` for the API. Only requests from that proxy can use the client address it supplies. Keep the API private and enable HTTPS with `APP_ENV=production` for production use.

## 4. Configure a vision provider

Sign in as admin and open **AI providers → + Add provider**. Configure at least one route before testing photo analysis. Without one, uploads are retained and failed inspections can be reanalyzed later.

| Field | What to enter |
| --- | --- |
| Name | A unique label, such as `Fleet FAST` |
| Adapter | **OpenAI** for OpenAI, **Compatible** for a gateway that implements OpenAI Chat Completions |
| Model | Exact image-capable model ID supplied by your provider |
| Full vision endpoint | For example, `https://api.openai.com/v1/chat/completions` or `https://vision.example.com/v1/chat/completions`. Include the full path. |
| API key | Enter the key in the password field. Keep credentials out of URLs and Git. |
| Priority and quality | Start with 10 and 50. Lower priorities run first under priority routing. |
| Modes | Select only the modes this route should handle. Leave custom mapping as `{}` for Compatible. |
| Enabled | Clear while testing. Save, select **Test vision**, then **Edit → Enabled → Save** after success. |

**Test vision** sends a blank JPEG and displays elapsed milliseconds. It can incur charges. Set spending limits with your provider before accepting uploads. An in-app daily limit requires a nonzero estimated cost per image. Both fields use micro-USD (1,000,000 = USD 1).

### Approve a gateway

For a custom HTTPS host, append its hostname to `AI_ALLOWED_HOSTS` in `.env`. Keep the other hosts you use. Replace the example hostname throughout.

```dotenv
AI_ALLOWED_HOSTS=api.openai.com,generativelanguage.googleapis.com,api.anthropic.com,openrouter.ai,vision.example.com
```

For an HTTP-only gateway, **HTTP exposes the API key and photos in transit**. Prefer HTTPS. If your organization accepts this risk, the following optional exception permits one exact **Compatible** endpoint. Use the identical URL in the form, with no query string or trailing slash.

```dotenv
AI_HTTP_GATEWAY_ENDPOINT=http://gateway.example.com:3003/v1/chat/completions
```

Apply changes to `.env` before saving the provider. Clear the exception and repeat this command to revoke it.

```sh
docker compose up -d --wait
```

### Routing example for GPT-6.3

If your gateway offers these model IDs, create two separately named **Compatible** routes using its full endpoint. Test each before enabling it.

| Route | Model | Checked modes |
| --- | --- | --- |
| Fleet FAST | `cx/gpt-6.3-astra` | FAST only |
| Fleet Detailed | `codex/gpt-6.3-astra-medium` | STANDARD and ADVANCED |

Under **Routing and analysis settings**, select **Priority**, choose **FAST** as the default and **Save settings**. Authorize fallback only if photos may be sent to another enabled provider. On the exact configured gateway endpoint, the FAST Astra route requests priority processing and uses local Khmer advice for Khmer output. The gateway may ignore the request. Routing priority controls provider order and cannot guarantee a response within ten seconds.

All models respect the configured retry count and share provider cooldowns through Redis. After a rate limit the worker follows Retry-After (60 seconds by default), with up to 120 seconds of cooldown waiting per photo per provider, separate from the FAST request deadline. Longer waits are saved in MySQL. The scheduler resumes pending photos after the cooldown, keeping completed album photos and respecting the remaining retry count. Changing the configured model or endpoint allows a fresh route to run on the next scheduler check. OpenAI-compatible requests switch to buffered responses after stream failures. Retries can incur additional charges. Fallback still requires explicit configuration.

Other adapters include Gemini (model-specific `generateContent` endpoint), Ollama (`/api/generate`) and Custom (flat model, prompt and base64 image fields plus a dotted result path). Review [implementation status](docs/status.md) before using fleet photos.

The gateway-specific FAST path also recognizes `codex/gpt-6.3-astra`. Khmer FAST uses numeric part IDs and streamed JSON. It validates the complete response before annotating. STANDARD and ADVANCED use the Medium route and can take longer. ADVANCED can incur a second request.

The [catalog](backend/components.json) defines 65 container parts. Keep IDs and codes permanent within each vehicle type. Add new entries with unused IDs. Left and right follow the view from the doors looking inward. Use the generic side panel when orientation is unclear. A gray entry means there is no visible evidence for that code. Coverage counts reported part codes, including generic and specific alternatives. It does not measure inspection completeness. Historical results retain the original checklist until reanalysis.

See [timing and recognition checks](docs/fast-vision-benchmark.md#container-catalog-v2) for the benchmark and local measurement command.

## 5. Connect the Telegram bot

Polling works from a local Docker installation with outbound internet access. It needs no public inbound port. **Anyone who can reach the bot in a private chat can submit photos and consume storage and provider credits.** Keep the bot private during testing.

1. Open [@BotFather](https://t.me/BotFather) in Telegram. Send `/newbot`, follow the prompts and copy the token privately.
2. Keep `TELEGRAM_MODE=polling`. In **Telegram bot**, paste the token and select **Test connection**. This checks identity and webhook conflicts without saving the token or sending a chat message.
3. Verify the username, choose **Save and enable** and wait for **Connected**. Use only one poller per token. Stop any competing bot process and resolve any existing webhook before switching to polling.
4. Open a **private chat** with that username. Send each command separately, then upload a non-sensitive test photo.

```text
/start
/language km
/mode FAST
```

5. Expect **one reply per unique photo**. The annotated JPEG includes driver guidance and the numbered AI findings in its caption. A temporary receipt appears during processing and is removed after the last result for the upload is sent. Open **Telegram bot → Recent uploads** for the full report.

**Telegram photo screening** runs inside the configured vision request in every mode. The provider sees the image and normal charges may apply. Use HTTPS for confidential uploads. The bot accepts identifiable vehicles, trailers, shipping containers and relevant close-ups. Inappropriate, unrelated or unverifiable images receive a private Khmer warning without action buttons. When group delivery is enabled, unrelated photos are also posted with a Khmer warning and sender name. Inappropriate and unverified images stay private. Only approved photos appear in Quick View or shared reports, including in mixed albums. Older Telegram images without a screening decision are also excluded from these links. Originals remain in private inspection storage. AI screening can make mistakes and does not ban accounts.

Each finding has a number, severity label and color. 🛑 marks critical damage, 🔶 major, 🟡 moderate, 🔵 minor and ◻️ unknown. The image and Quick View include all findings. Telegram captions display up to five numbered findings with severity icons and advice. Priority goes to critical, major and safety-flagged findings. Quick View includes the rest.

A ✅ beside “No clear damage visible” describes that photo only. An authorized reviewer can separately confirm in-person clearance in the **Approved** form after checking the container. Report approval by itself does not clear the driver. Confirmed permission appears in Quick View, the report and Telegram `/history` while the report is approved. A change to repair-required removes the clearance indication. Existing Telegram messages are unchanged.

Serious damage or a safety warning triggers **Do not use**. Other concerns require an in-person inspection. Even a clear-looking photo cannot authorize loading or transport. If analysis fails, the retry message includes a hold instruction. Videos receive a request for clear still photos and are not analyzed.

### Send final Telegram results to a group

1. Add your bot to a trusted group or supergroup. Allow it to send photos.
2. In **Telegram bot → Inspection group**, enter the negative numeric chat ID. **Check access** verifies the group name, membership and permissions without posting.
3. Turn on **Send results and unrelated photo warnings** and choose **Save group**. The group receives the same annotated JPEG and AI caption as the submitter in one standalone photo message per successfully analyzed photo. The group caption shows the sender’s Telegram display name below the inspection reference, falling back to their @username if needed. A second line shows the submission time in Cambodia (UTC+7), for example `Tue, Dec 22 11:20 AM`. The original message and reply preview are excluded. Quick View still gives link holders access to the inspection photos.
4. The group receives every completed Telegram photo result regardless of damage type or severity, including photos with no visible damage. After the private warning, each unrelated photo is posted with a Khmer warning and no Quick View link. This includes unrelated photos in mixed albums. Use a trusted group because unrelated images may include personal information. Temporary confirmations, failure notices and private feedback controls stay in the sender’s chat.

Web uploads and historical inspections are excluded. Retrying an already delivered photo does not repeat its group message. The panel shows results sent and errors for the current configuration. The worker retries transient failures via the 30-second recovery task. Pausing or switching groups cancels outstanding deliveries for the old configuration. A changed bot must be verified and saved again.

### Sender and group Quick View

For a permanent public hostname, point your HTTPS reverse proxy at the dedicated Docker origin `http://web:8090` on the viewer network. Keep dashboard port 80 private. Set `TELEGRAM_QUICK_VIEW_URL` to that HTTPS origin and recreate the notification worker. If absent, the app uses `TELEGRAM_PUBLIC_BASE_URL` when configured for HTTPS. A private IPv4 HTTP origin is supported for trusted Wi-Fi tests only. For an intentional public HTTP exception, set both `TELEGRAM_QUICK_VIEW_URL` and `TELEGRAM_QUICK_VIEW_HTTP_ORIGIN` to the same exact `http://IPv4:port` origin. HTTP exposes the link and photos to network observers. Do not use localhost for phone links.

For temporary mobile testing, add both lines to the local `.env` and run `docker compose up -d --build` after building the backend with `docker compose build setup`.

```dotenv
COMPOSE_PROFILES=quick-view
TELEGRAM_QUICK_VIEW_URL=quick-tunnel
```

This starts a Cloudflare Quick Tunnel with a temporary HTTPS hostname. Cloudflare terminates TLS. The notification worker looks up the current hostname before sending each result. Restarting the connector can invalidate previous links. The Mac, Docker and tunnel must stay online. To stop public access, run `docker compose --profile quick-view stop viewer-tunnel`, remove the profile setting, restore the previous viewer URL and recreate the notifications worker.

Sender and group captions include driver guidance and color-coded findings at every severity. Numbers match the complete annotated photo. **Quick View** opens the matching photo and its inspection album without signing in, including details that exceed Telegram message limits. Anyone with the link can view those photos until expiry. The encrypted token is carried in the URL fragment and sent to the read-only `/api/public/inspection` endpoints via the X-Report header. The existing report lifetime applies. Revoking report links or starting a new analysis run invalidates the viewer. Each successful private reply adds Quick View below any enabled feedback and retry buttons. The group receives its own link.

### Reply buttons

In **Telegram bot → System settings · Reply buttons**, admins can enable **👍 Good**, **👎 Bad** and **🔄 Retry** independently and select **Save actions**. All start off. New replies show the enabled buttons. Disabling a button also blocks its use on older replies. In webhook mode, include `callback_query` alongside `message` in allowed updates.

Only the original sender can rate a result. Changing a vote replaces it in the totals. Retry creates one new inspection per reply for that photo alone, bypasses the cache and may incur provider charges. Failed analyses offer only Retry when enabled.

Admins can open **Inspections → photo thumbnail → Telegram · Combined reply**. Timing starts at bot receipt and ends when Telegram accepts the reply, including retries. Historical two-message timings remain available. Telegram does not report when the driver actually viewed the message.

Use `/inspect` for guided capture, `/language en` for English, `/mode STANDARD` or `/mode ADVANCED` for more detail, and `/history` for recent reports. Incoming group messages are ignored. **Telegram accounts** lets administrators search by numeric ID, name or username and open the sender's photo history. New Telegram senders receive no dashboard login.

After the first save, the encrypted polling settings in MySQL override `TELEGRAM_ENABLED` and `TELEGRAM_BOT_TOKEN`. **Disable** retains the token. Revoke a compromised token in BotFather and save its replacement. Webhook mode is managed separately in `.env`. For mobile report links, set `TELEGRAM_PUBLIC_BASE_URL` to an approved HTTPS gateway reachable from the phone. A phone's localhost points to the phone.

## Restart, update and stop

Run these commands from the project root after first setup. Start both external containers first or use the launcher again. Back up the database, evidence volume and private settings before upgrades.

```sh
git pull --ff-only
docker compose up -d --build --wait
./scripts/verify.sh
```

To stop just the application, run `docker compose down`. The external containers and named evidence volume remain. **Avoid `docker compose down -v`** because it removes the evidence volume.

## Troubleshooting

| Symptom | Check |
| --- | --- |
| Missing container or connection timeout | Check `docker context show`, `docker ps -a` and `docker network inspect sv-damage-shared`. The scripts use literal container names. Rerun the launcher to reconnect the network. |
| MySQL 1045, 1044 or 1049 / setup exit 42 | Check the application password, network grants and schema respectively. Restore matching settings for an existing database before retrying. |
| Redis authentication failed | Verify URL encoding, username, password and database index in `REDIS_URL`. |
| No initial administrator | Run `docker compose run --rm setup` interactively after network and credentials are ready, then rerun the launcher. |
| Endpoint rejected | Check the exact hostname, scheme and full path. Verify the adapter and recreate services after editing `.env`. |
| Photo queued or no Telegram reply | Check **Connected**, the bot username, private chat, matching enabled mode, **Test vision**, and `./scripts/verify.sh`. Inspect the bot, analysis and notification logs below. |

```sh
docker compose logs --tail=80 setup api bot worker notifications
```

Keep logs private and redact credentials and personal data before sharing. The macOS launcher also records progress in `startup.log`.

## Live dashboard

Open **Live dashboard** at `/monitor` as an admin or administrator. The daily counts and hourly chart use Phnom Penh time. The active count includes unfinished jobs from previous days. Search the latest 50 inspections by submitter, Telegram handle or ID, reference or purpose. Select a photo to review its findings, a Telegram name to see the sender’s history, or a reference to open the report.

New web and Telegram submissions and additional photos create persistent in-app alerts for active administrators. The bell opens your unread inbox, 30 at a time. Opening a report or using the checkmark marks one notification as read. **Mark all as read** applies across all filters and pages for your account, up to the newest notification in the inbox when clicked. It leaves later arrivals unread. **History** includes both read and unread notifications, newest first. Use search or filter by submissions and updates, then use **Older** and **Newer** to browse. Dismissing the temporary banner leaves the notification in the bell.

### Browser alerts

Open the bell as an administrator. **Enable push** asks for permission on this browser. **Sound off** turns on the two-note chime and previews it. Use **Test sound** to check playback. Both options are opt-in. New Telegram and web inspections trigger them once per submission. Adding photos to an existing inspection and AI status changes keep their normal in-app behavior.

Push works on supported browsers at localhost or a trusted HTTPS origin. A plain HTTP Wi-Fi address supports the live dashboard and in-page sound only. On iOS 16.4 or later, add the HTTPS app to the Home Screen, open it there and enable push. After a reload, interact with the page to unlock audio. Background notification sound is controlled by the device and browser.

The service worker opens the associated report. Push includes the inspection number and source only. Encrypted subscriptions are tied to the current admin session. Re-enable push after signing in again. Signing out or revoking the session removes its registration. The notification worker retries temporary failures for up to five minutes and removes expired subscriptions. The server generates a VAPID key on first setup and stores it encrypted with the existing application master key. Set VAPID_SUBJECT to a monitored mailto address when deploying outside this local environment. Both backend requirements files are installed by Docker.

The same-origin WebSocket at `/api/admin/live` checks the current session and committed activity every second. The browser reloads authorized data on changes, reconnects after interruption and polls every ten seconds when disconnected. Keep the WebSocket upgrade and original Host header when placing another proxy in front of nginx. The socket and the dashboard API both require an active admin session.

## Administrator guide

- Add users in Users. The first admin has full access. Administrators manage non-admin users. Inspectors and drivers see their own inspections. Supervisors, technicians and viewers see records within their department. The empty department is a shared group. Set department names before granting access.

### Trash and recovery

Admins can select rows in **Recent submissions** or **Inspections** and choose **Move to Trash**. The header checkbox selects eligible rows on the current page. Wait for active analysis and PDF generation to finish first.

Open **Administration → Trash** to select records, review their references and confirm **Restore** or **Delete permanently**. Automatic deletion is off by default. Restoring brings back photos and findings and may resume queued work. Issue new sharing links after restoring. Old links stay revoked.

Admins can enable **Auto-delete after 30 days** on the Trash page. The deadline is 30 full days from when the inspection entered Trash, including existing records. The page shows remaining days rounded up and the deadline in Phnom Penh time. A worker checks every five minutes, processing up to 50 records per run. During the last 72 hours, each active admin receives one reminder per inspection in **Notifications → Updates**. Open the reminder to review that inspection in Trash. Restore a record before its deadline to keep it. Moving it back to Trash starts a fresh countdown. Disabling auto-delete pauses cleanup without changing the original dates.

Permanent deletion removes the records and associated files. Audit history and messages already delivered to Telegram remain. Inspections permanently deleted before Trash was added cannot be restored here.

## Inspection and review

Choose **New inspection**, add the purpose and mode, and upload still JPEG, PNG or WebP images. Administrators can open **Telegram bot → System settings · Upload limit** to set the maximum photos per inspection for both Web and Telegram. Choose 1–5 or enter a custom count from 1 to 50 and select **Save limit**. The initial value is 12. Existing inspections are preserved. Each Telegram album or single submission is checked independently before download. Telegram's own album limits still apply. Limits remain 12 MiB per file, 60 MiB per upload and 32 megapixels per image. Telegram accepts photos, documents and short albums. Use /inspect for guided capture, /language km or /language en for prompts, and /mode FAST, /mode STANDARD or /mode ADVANCED, then send evidence. Use /history to check recent reports.

The viewer shows the original, provisional observations, available boxes, visible component coverage and missing views. A blank location means human localization is needed. Check the vehicle identification and compare prior approved observations when available. Reanalysis replaces current findings. Submit for review. A supervisor starts review, corrects descriptions and boxes, verifies findings per photo and records the decision. Unprocessed evidence prevents approval. Approved inspections may proceed to repair assignment, technician work, verification and closure.

Export CSV or XLSX from an authenticated report. Use Generate PDF and Download PDF for a worker-generated report, or Print for a browser copy. PDFs expire after one day. Temporary links grant read-only access to anyone holding the link until expiration or revocation. Revoke links from the report. Review observations against the source evidence. Photographs alone cannot establish structural safety.

## Operations

Run `make test` from a Python environment with backend dependencies installed. Run `make benchmark` for the synthetic local image benchmark. The frontend uses Node 22 and TypeScript. Run `npm install`, `npm run typecheck` and `npm run build` in frontend. See [architecture and operations](docs/operations.md) for deployment and backup details.

## Additional controls

- Open the account icon to change your password or revoke other sessions. Administrators can generate a one-time password reset link in Users. Verify identity and deliver it privately. The link expires after 15 minutes.
- The bell lists unread status changes. Audit log exports before and after reviewer corrections in JSON Lines format. Protect this file as private inspection data.
- The API documentation describes the versioned routes under /api/v1. Web uploads accept an Idempotency-Key header for safe retries. Reusing a key with different evidence or inspection parameters returns HTTP 409.
- Advanced analysis can make an additional billable request to evaluate safety-sensitive or unclear evidence. The first assessment is preserved. Compare disagreements manually.
