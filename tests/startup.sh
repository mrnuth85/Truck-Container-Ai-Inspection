#!/bin/sh
# Validate launch decisions without contacting a Docker daemon or remote services.
set -eu
cd "$(dirname "$0")/.."
project=$(mktemp -d)
trap 'rm -rf "$project"' EXIT
mkdir "$project/scripts" "$project/bin"
cp scripts/start.sh scripts/configure.py scripts/provision.sh "$project/scripts/"
cp Start.command "$project/"
cp .env.example "$project/"
cd "$project"
export PATH="$project/bin:$PATH" LOG="$project/actions"
cat >bin/docker <<'SH'
#!/bin/sh
echo "$*" >> "$LOG"
case "$*" in
  'compose run --rm -T --no-deps -v '*)
    mkdir -p isolated
    cp .env.example isolated/
    cd isolated
    python3 - --stdout ;;
  'compose run --rm setup') exit "${SETUP_CODE:-0}" ;;
  'exec -i mysql-container '*)
    cat > "$LOG.sql" ;;
  'info --format'*) if [ "${DENY:-}" = yes ]; then echo 'permission denied'; exit 1; fi ;;
  'inspect --type container'*) echo "${RUNNING:-true}" ;;
  'inspect --format '*NetworkSettings*) test "$ATTACHED" = yes && echo sv-damage-shared || echo bridge ;;
  'network inspect '*) test "$ATTACHED" = yes ;;
  'compose port web 80') echo 127.0.0.1:8087 ;;
esac
SH
printf '#!/bin/sh\nexit 1\n' >bin/lsof
printf '#!/bin/sh\necho "$*" >> "$LOG"\n' >bin/curl
chmod +x bin/*
ATTACHED=no ./scripts/start.sh >/dev/null
grep -qx 'network connect sv-damage-shared mysql-container' "$LOG"
grep -qx 'network connect sv-damage-shared Redis-On-Mac' "$LOG"
grep -q '127.0.0.1:8087/api/health' "$LOG"
grep -qx 'compose build setup web' "$LOG"
grep -qx 'compose run --rm setup' "$LOG"
cp .env original
: > "$LOG"
ATTACHED=yes ./scripts/start.sh >/dev/null
cmp original .env
if grep -Eq '^network (connect|create|disconnect)|^rm |^stop |^run ' "$LOG"; then exit 1; fi
RUNNING=false ATTACHED=yes ./scripts/start.sh >/dev/null
grep -qx 'start mysql-container' "$LOG"
grep -qx 'start Redis-On-Mac' "$LOG"
: > "$LOG"
if DENY=yes ATTACHED=yes ./scripts/start.sh 2>/dev/null; then exit 1; fi
if grep -Eq '^network |^start |^compose up|^desktop ' "$LOG"; then exit 1; fi
ATTACHED=yes SETUP_CODE=1 ./scripts/start.sh >/dev/null 2>&1 && exit 1
if grep -q '^compose up' "$LOG"; then exit 1; fi
printf 'CREATE\nexample-test-only\n' | ./scripts/provision.sh >/dev/null
grep -q 'CREATE DATABASE IF NOT EXISTS sv_ai_damage_inspector' "$LOG.sql"
grep -q 'CREATE USER' "$LOG.sql"
grep -q 'GRANT SELECT' "$LOG.sql"
if grep -q 'example-test-only' "$LOG"; then exit 1; fi
if DENY=yes ./Start.command </dev/null >/dev/null 2>&1; then exit 1; fi
grep -q 'Docker socket access denied' startup.log
grep -q 'Launcher exit 1' startup.log
if ATTACHED=yes SETUP_CODE=42 ./Start.command </dev/null >/dev/null 2>&1; then exit 1; fi
grep -q 'Setup container exit 42' startup.log
if grep -Eq 'example-test-only|MYSQL_PASSWORD|Docker socket access denied' startup.log; then exit 1; fi
echo "Startup command checks passed"
