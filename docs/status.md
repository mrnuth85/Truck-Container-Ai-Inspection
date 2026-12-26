# Implementation and verification checklist

| Area | Implemented | Still open |
| --- | --- | --- |
| Infrastructure | Docker Desktop startup diagnostics, existing container network, health checks, gateway, one-shot setup container, provisioning, four migrations, worker and API verification | Run against the real Docker engine, grants, Redis, registry builds, backup and restore drill, Ubuntu deployment, dependency lockfiles |
| Authentication | Argon2id, cookie sessions, CSRF, rate limiting, per-user session revocation, password change, single-use administrator-issued resets, role and object checks | Refresh rotation, self-service recovery delivery, customizable roles and permissions |
| AI | Eight adapter shapes, encrypted keys, endpoint controls, runtime routing, opt-in fallback, cost and request limits, token accounting, advanced second assessment | Real model validation, capability discovery, trained detector and segmentation models, specialist OCR, evaluation on labeled images |
| Processing | Async HTTP, photo concurrency, hashing, encrypted cache, upload idempotency, worker recovery, status stream, separate export worker | Separate preprocessing queues, load tests, automated cross-view grouping, guaranteed recovery of partially collected albums |
| Telegram | Linked private accounts, photos, files, albums, guided inspection, language selection, polling and authenticated webhook route | Live registration and delivery, full inline menus, Telegram Mini App, persistent album collection, all localized replies |
| Web | Filters, live progress, responsive layout, theme, Khmer navigation and upload labels, SVG component evidence map, annotations and corrections | Complete Khmer translation, vehicle silhouettes, segmentation masks, live browser and accessibility validation |
| Fleet | Assignment history, import and export, ISO 6346 checks, approval, USD/KHR repairs, before and after evidence, in-app notices, provisional comparison | Dedicated department and driver records, per-finding repair items, confirmed image similarity matching, repair notification delivery to Telegram |
| Reporting | Background PDF generation, branded evidence, QR, Excel, CSV, signed links, fleet summaries, performance, human corrections | Production print QA including Khmer shaping, full normalized reporting schema, all requested integration endpoints |

## Evidence boundary

The test suite uses temporary SQLite databases, generated images, mocked HTTP responses and isolated cache substitutes. It runs Alembic upgrades, compares the resulting schema with the models, and compiles MySQL DDL. Backend tests exercise authorization, upload replay, quotas configuration, provider selection, structured parsing, second assessments, PDF decoding, reports, review, repairs, assignments, recovery links and Telegram state transitions. They do not measure damage detection accuracy. See benchmark.txt for measured local preprocessing only.

Frontend verification used locally available TypeScript, React and esbuild to check types and render components. Neither a full Next.js production build nor an interactive browser test ran. Docker Compose configuration validated locally. Shell tests use simulated Docker responses. The execution session denied the user's Docker socket, loopback binding and outbound registry DNS, so live Docker, worker, MySQL, Redis, Telegram and provider behavior remain unverified. No customer images were sent to external services.
