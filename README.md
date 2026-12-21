# SV AI Damage Inspector

A local development build for SV Trucking. The application uses the existing Docker containers `mysql-container` and `Redis-On-Mac`. Only the web gateway publishes a port, on loopback at [localhost:8087](http://localhost:8087). See [implementation and test status](docs/status.md) before using real fleet photographs.

## Start on macOS

**Double-click Start.command** in this folder. Docker Desktop with Compose v2.24 or newer is required. The launcher opens the site after the web, API, MySQL, Redis and worker checks pass. No local Python, Node.js or Make installation is needed.

The equivalent command in Terminal from this folder is

```sh
./Start.command
```

### First launch

1. The launcher checks the two existing containers, starts them if stopped, attaches the shared network and builds the application images. The first build needs registry access. It preserves the existing .env file and generates private settings in Docker only when that file is absent.
2. If this is a new installation and MySQL needs a dedicated account, review the prompt. Type CREATE only to provision the new schema and user. Enter the existing MySQL administrative password in Terminal. It is used once by the MySQL client in mysql-container. If the account already exists, cancel and supply the application credentials in .env instead.
3. The temporary setup container runs the migrations and asks for the initial administrator email and password. Choose a password of at least 12 characters. Keep the encryption key from .env backed up privately.

The application connects to mysql-container on internal port 3306 and Redis-On-Mac on 6379. The host MySQL port 3307 is not used. If Redis requires authentication, supply the URL-encoded credentials in REDIS_URL in .env before starting.

### Later starts

Use Start.command again for full verification. Once initial setup is complete and both external containers are running, you can also launch from the project directory with

```sh
docker compose up -d --build --wait
```

The setup service exits successfully after its checks. The API and workers depend on that successful exit. A stopped setup container with exit code 0 is normal. Open [localhost:8087](http://localhost:8087) or [API docs](http://localhost:8087/api/docs). Run `./scripts/verify.sh` for the full live checks. To stop the application, use `docker compose down`. The external containers and evidence volume remain intact.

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
- Create vehicles with unique identifiers in Vehicles. Inactivate obsolete records to preserve history. The initial 69-component catalog loads from backend/components.json.
- Add an image-capable model under AI providers. Set the full inference endpoint, key, model name and modes. For OpenAI-style services use the chat completions endpoint. Gemini needs the model-specific generateContent endpoint. Ollama uses /api/generate. Custom HTTP accepts flat JSON field names for model, prompt and base64 image, plus a dotted result path. Custom keys use bearer authentication.
- Only allowlisted hosts are accepted. For a trusted additional host, change AI_ALLOWED_HOSTS in .env and restart. Use HTTPS. Local HTTP is limited to explicitly approved host.docker.internal or ollama. No redirects are followed. For a dedicated HTTP gateway, AI_HTTP_GATEWAY_ENDPOINT optionally permits one exact URL ending in /v1/chat/completions with the Compatible adapter. HTTP transmits keys and images unencrypted. Clear the setting and recreate the containers to revoke the exception. Review every destination before enabling it. The vision test sends a blank JPEG and can incur a charge.
- Routing settings control priority, measured speed, estimated cost or configured quality. Estimated cost is in millionths of a US dollar per image. The quality score is a configured preference. Three consecutive failures temporarily exclude a model for two minutes. Fallback to another provider requires explicit authorization. Configure spending limits with the provider before deployment.
- The AI configuration can be empty. In this state photos are preserved and a failed inspection can be reanalyzed after configuration. Changes to environment variables require a restart.

### Telegram bot

1. Open **Telegram bot** as an admin. Create a dedicated bot with /newbot in @BotFather, paste its token, then use **Test connection**. This checks identity and webhook conflicts without saving credentials or sending chat messages.
2. Check the username before choosing **Save and enable**. The polling service runs with Compose and waits while disabled. Changes apply automatically. Wait for **Connected** before sending photos. Only one polling instance may use the bot.
3. Anyone can start a private chat or send a photo immediately. The bot recognizes senders by numeric Telegram ID. **Telegram accounts** shows the latest name and optional username, first and last contact times, and Telegram inspection count. Search by ID, name or username. Select an account to browse all its Telegram photos, newest first. Open a photo to see annotations and findings, use the arrow keys to browse that page, or choose Full report to open the inspection in another tab. Existing linked users retain their inspections. Profile details update on the next message. New senders have no dashboard credentials or access to registered fleet numbers. Group messages are ignored.
4. Enable a vision model under **AI providers** before requesting analysis. Send /inspect or a photo with a caption and check **Recent uploads** for the latest 20 Telegram inspections. Open a reference to review the report.

5. Results default to Khmer. Use /language en or /language km before uploading to choose the language for the next inspections. After analysis the bot replies to each unique photo with an annotated JPEG and a short caption. The bot removes its temporary confirmation after the first successful image reply for that upload. Failed cleanup is retried independently of delivery. Numbers match the colored severity labels. The caption prioritizes up to five findings with recommended next steps. Uncertain locations have no box. The original file stays unchanged. Review the complete results in the dashboard. Failed analyses receive a retry message.

For the configured Compatible HTTP gateway, FAST requests use a compact list of visible parts, retain the damage and recommendation fields, and share one configured timeout across retries. STANDARD and ADVANCED keep the full analysis prompt.

Public uploads can consume storage and billable provider requests. Configure spending limits and review provider data handling before sharing the bot.

The encrypted database setting overrides TELEGRAM_ENABLED and TELEGRAM_BOT_TOKEN for polling after the first save. Disable stops polling and notifications while retaining the token. Revoke compromised tokens in BotFather. Webhook mode remains managed through environment variables. Set TELEGRAM_PUBLIC_BASE_URL to an approved HTTPS gateway for mobile report links. A phone cannot open the Mac's localhost address.

## Inspection and review

Choose **New inspection**, select the vehicle or quick scan, add the purpose and mode, and upload still JPEG, PNG or WebP images. Limits are 12 photos, 12 MiB each, 60 MiB total and 32 megapixels per image. Telegram accepts photos, documents and short albums. Use /inspect for guided capture, /language km or /language en for prompts, and /mode FAST, /mode STANDARD or /mode ADVANCED, then send evidence. Use /history to check recent reports.

The viewer shows the original, provisional observations, available boxes, visible component coverage and missing views. A blank location means human localization is needed. Confirm the vehicle and compare prior approved observations when available. Reanalysis replaces current findings. Submit for review. A supervisor starts review, corrects descriptions and boxes, verifies findings per photo and records the decision. Unprocessed evidence prevents approval. Approved inspections may proceed to repair assignment, technician work, verification and closure.

Export CSV or XLSX from an authenticated report. Use Generate PDF and Download PDF for a worker-generated report, or Print for a browser copy. PDFs expire after one day. Temporary links grant read-only access to anyone holding the link until expiration or revocation. Revoke links from the report. Review observations against the source evidence. Photographs alone cannot establish structural safety.

## Operations

Run `make test` from a Python environment with backend dependencies installed. Run `make benchmark` for the synthetic local image benchmark. The frontend uses Node 22 and TypeScript. Run `npm install`, `npm run typecheck` and `npm run build` in frontend. See [architecture and operations](docs/operations.md) for deployment and backup details.

## Additional controls

- Open the account icon to change your password or revoke other sessions. Administrators can generate a one-time password reset link in Users. Verify identity and deliver it privately. The link expires after 15 minutes.
- Vehicles includes fleet import and driver assignment history. Fleet reports summarize inspections, component observations, severity and repairs for a selected period and department.
- The bell lists unread status changes. Audit log exports before and after reviewer corrections in JSON Lines format. Protect this file as private inspection data.
- The API documentation describes the versioned routes under /api/v1. Web uploads accept an Idempotency-Key header for safe retries. Reusing a key with different evidence or inspection parameters returns HTTP 409.
- Advanced analysis can make an additional billable request to evaluate safety-sensitive or unclear evidence. The first assessment is preserved. Compare disagreements manually.
