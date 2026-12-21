.PHONY: setup dev start stop restart logs migrate seed admin test lint format benchmark backup restore health provision
setup dev start:
	./scripts/start.sh
provision:
	./scripts/provision.sh
stop:
	docker compose down
restart: stop start
logs:
	docker compose logs --tail=100 -f
migrate:
	docker compose run --rm --no-deps api alembic upgrade head
seed:
	docker compose run --rm --no-deps api python -c "from db import catalog; print({k:len(v) for k,v in catalog.items()})"
admin:
	docker compose run --rm --no-deps api python admin.py
test:
	./tests/startup.sh
	cd backend && python -m pytest -q
lint:
	ruff check backend scripts
	cd frontend && npm run typecheck
format:
	black backend scripts
benchmark:
	cd backend && python benchmark.py
backup:
	./scripts/archive.sh backup
restore:
	./scripts/archive.sh restore "$(BACKUP)"
health:
	curl --fail http://localhost:8087/api/health

.PHONY: verify
verify:
	./scripts/verify.sh
