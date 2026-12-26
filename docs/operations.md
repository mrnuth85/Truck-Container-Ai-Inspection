# Architecture and operations

## Request lifecycle

Nginx serves the static Next.js export and forwards API and event-stream requests to FastAPI. The browser uses an HTTP-only session cookie with an eight-hour lifetime and a per-session CSRF header. The application stores only a hash of each session token. Redis tracks login attempts and Telegram preferences. Web and Telegram use the same ingestion function. Original images are stored with randomly assigned filenames on a private Docker volume. MySQL records the hash, ownership, lifecycle, findings, repairs and audit events.

The API commits queued inspections before publishing to Celery. Workers lock an inspection and compare its run identifier before claiming it and writing results. Old deliveries cannot overwrite reanalysis. The scheduler requeues expired processing leases and retries queued jobs. A crash during a remote request can still cause repeated provider billing. The worker preprocesses images and sends bounded concurrent HTTP requests. Pydantic checks component codes, severity and normalized rectangles. Validated results are encrypted in Redis for one hour. Reanalysis bypasses the cache. Partial results become visible through an event stream. A second queue handles Telegram notifications and recovery.

## Backups

The supplied scripts assume MySQL with mysqldump installed in mysql-container and the default generated account. Schedule a maintenance window, stop incoming traffic and wait for processing to finish. Run make stop then make backup. The command creates a private backup directory with the database, evidence and checksums. Move it to encrypted storage and protect the encryption key separately. The archive contains private evidence, session records and account hashes. Do not commit or distribute it.

Only restore trusted archives to a fresh empty application database and empty evidence volume. Provision the matching account on an isolated restore host. Install the same API image and restore the original encryption key. Run make restore BACKUP=backups/YYYYMMDD-HHMMSS. The script checks hashes and refuses nonempty targets. Rotate sessions and share tokens before reopening access. Test recovery on a separate host first. Backup and restore have not been exercised against the live containers.

## Ubuntu staging

Use Docker Engine with Compose, Bash, lsof and curl. Make is optional. Run ./scripts/start.sh on Ubuntu. The Start.command launcher uses the macOS open command. Provide the same external container names and verified grants. Use the macOS setup sequence with APP_ENV=production, APP_BASE_URL set to the public HTTPS origin, and TLS termination in front of 127.0.0.1:8087. Preserve request size limits, disable buffering on event streams and restrict ingress. Keep Redis and MySQL private and authenticated. Restrict outbound provider access at the network boundary. Use a separate Redis ACL and deployment-specific credentials. Ensure evidence storage is encrypted at rest. Validate provider data handling, retention, spend limits, restore drills and user permissions before enabling real uploads. Telegram defaults to polling. This is staging guidance, not a verified VPS release.

## Live verification and diagnostics

Run make verify after setup. It checks container state and shared network membership, an authenticated Redis PING, MySQL schema identity and migration head, storage writes, Celery analysis, notification and export queues, web response, readiness and the unauthenticated access boundary.

When Docker reports permission denied, first run docker info in the local macOS Terminal. A successful result there combined with operation not permitted inside an automation session indicates the session needs Docker socket and network access. Changing the socket to world-writable or exposing TCP port 2375 is unnecessary. If Docker Desktop is stopped, the startup script can start it under the desktop-linux context. Missing shared containers are reported by name.

For webhook delivery, set TELEGRAM_ENABLED=true, TELEGRAM_MODE=webhook and a high-entropy TELEGRAM_WEBHOOK_SECRET of at least 32 characters. Use a public HTTPS endpoint ending in /api/v1/telegram/webhook. Register it with Telegram using the same secret token, then restart the project. Registration is an external action and is not performed by setup. To switch back to polling, remove the webhook in Telegram first. Keep the bot token private. The application accepts webhook updates only in enabled webhook mode. The API checks the signed share token at read time. PDF QR codes open the authenticated inspection, not a public report.

Daily budget reservations use UTC day boundaries and the configured estimated price. Redis reserves against all requests including retries and second assessments. Capped requests require Redis script permission. The dashboard sums successful priced responses and only the token counts actually returned. The provider invoice is authoritative. Keep the provider's own spending cap enabled.

The fleet workbook import accepts up to 2,000 new vehicles per file and rejects duplicate identifiers. Use the export as a template, remove existing rows and supply real Excel Boolean values for active. Container IDs must satisfy ISO 6346. Repair assignment records estimated cost. Work and verification record actual cost in the same currency. Comparison labels indicate possible matches based on verified previous findings, side and normalized box overlap. A different camera angle can invalidate a match.
