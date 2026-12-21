#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
echo 'Verifying the shared containers, migrations, workers and web gateway'
docker compose config --quiet
for container in mysql-container Redis-On-Mac; do
    test "$(docker inspect --type container --format '{{.State.Running}}' "$container")" = true
    docker inspect --format '{{range $name, $_ := .NetworkSettings.Networks}}{{println $name}}{{end}}' "$container" | grep -Fxq sv-damage-shared
done
docker compose exec -T api python preflight.py
docker compose exec -T api alembic current
docker compose exec -T api python - <<'PY'
from jobs import app
from db import engine
from sqlalchemy import text
from alembic.config import Config
from alembic.script import ScriptDirectory
head=ScriptDirectory.from_config(Config('alembic.ini')).get_current_head()
with engine.connect() as connection:
    if connection.scalar(text('SELECT version_num FROM alembic_version'))!=head:
        raise SystemExit('Database migration incomplete')
for attempt in range(4):
    queues=app.control.inspect(timeout=3).active_queues() or {}
    missing={'sv.analysis','sv.notifications','sv.exports'}-{q['name'] for worker in queues.values() for q in worker}
    if not missing:break
if missing:raise SystemExit('Worker queues unavailable: '+str(sorted(missing)))
PY
url="http://$(docker compose port web 80)"
curl --fail --silent --show-error "$url/api/v1/ready"
curl --fail --silent --show-error "$url/" | grep -q 'Damage Inspector' || { echo 'Expected web page was not served.' >&2; exit 1; }
test "$(curl --silent --output /dev/null --write-out '%{http_code}' "$url/api/v1/inspections")" = 401
echo
echo 'Web, API, database, Redis and Celery checks passed.'
