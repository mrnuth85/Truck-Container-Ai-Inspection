#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
network=sv-damage-shared
record() {
    if [ -n "${SV_LAUNCH_LOG:-}" ]; then
        printf '%s %s\n' "$(date '+%Y-%m-%d %H:%M:%S')" "$1" >> "$SV_LAUNCH_LOG"
    fi
}
stage() {
    record "$1"
    printf '\n[%s] %s\n' "$(date '+%H:%M:%S')" "$1"
}
stage 'Checking Docker Desktop access'
fail() { record "$*"; printf '%s\n' "$*" >&2; exit 1; }
command -v docker >/dev/null || fail 'Install Docker Desktop first.'
docker compose version >/dev/null || fail "Docker Compose is unavailable."
if ! report=$(docker info --format '{{.ServerVersion}}' 2>&1); then
    case "$report" in
        *'ermission denied'*|*'peration not permitted'*)
            printf 'Docker context: %s\n' "$(docker context show)" >&2
            fail 'Docker socket access denied. Check docker info in macOS Terminal. No containers were changed.'  ;;
        *)
            [ "$(uname)" = Darwin ] && [ "$(docker context show)" = desktop-linux ] || fail 'Docker engine unavailable. Check docker context ls.'
            docker desktop start --timeout 90 || fail 'Start Docker Desktop and retry.'
            docker info >/dev/null ;;
    esac
fi
stage 'Checking project settings and existing containers'
docker compose config --quiet || fail "Compose configuration failed."
if [ -z "$(docker compose ps -q web)" ] && lsof -nP -iTCP:8087 -sTCP:LISTEN; then fail 'Port 8087 is already occupied.'; fi
for container in mysql-container Redis-On-Mac; do
    stage "Inspecting $container"
    running=$(docker inspect --type container --format '{{.State.Running}}' "$container") || fail "Missing existing container $container"
    if [ "$running" != true ]; then docker start "$container"; fi
    docker inspect --format '{{.Name}} {{.Config.Image}} {{range .Mounts}}{{.Destination}} {{end}}' "$container"
    docker port "$container"
done
stage 'Checking shared network for mysql-container and Redis-On-Mac'
docker network inspect "$network" >/dev/null 2>&1 || docker network create "$network"
for container in mysql-container Redis-On-Mac; do
    if ! docker inspect --format '{{range $name, $_ := .NetworkSettings.Networks}}{{println $name}}{{end}}' "$container" | grep -Fxq "$network"; then
        docker network connect "$network" "$container"
    fi
done
stage 'Building application images'
docker compose build setup web || fail "Image build failed. Check the latest Docker Desktop build."
if [ ! -f .env ]; then
    stage 'Generating private settings inside Docker'
    umask 077
    temp=$(mktemp ./.env.initial.XXXXXX)
    trap 'rm -f "$temp"' EXIT
    docker compose run --rm -T --no-deps -v "$PWD/.env.example:/app/.env.example:ro" setup python - --stdout <scripts/configure.py >"$temp"
    grep -Eq '^ENCRYPTION_MASTER_KEY=.{44}$' "$temp" || fail 'Settings generation failed.'
    ln "$temp" .env || fail 'Settings already exist. Rerun the launcher.'
    rm -f "$temp"
    trap - EXIT
fi
stage 'Running the setup container'
docker compose run --rm setup || {
    code=$?
    record "Setup container exit $code"
    if [ "$code" -eq 42 ] && [ -t 0 ]; then
        echo 'MySQL could not open the application database. Only provision a new installation.'
        stage "Waiting for first-time MySQL provisioning"
        ./scripts/provision.sh
        stage "Retrying setup after provisioning"
        docker compose run --rm setup
    else
        fail "Setup stopped (exit $code). See the error above."
    fi
}
stage 'Starting services and waiting for health checks'
if ! docker compose up -d --no-build --wait --wait-timeout 120; then
    docker compose ps -a
    fail 'One or more services failed to start. Inspect the failing service in Docker Desktop.'
fi
stage "Checking HTTP responses"
url="http://$(docker compose port web 80)"
curl --fail --silent --show-error --retry 5 --retry-connrefused --retry-delay 2 "$url/api/health"
curl --fail --silent --show-error "$url/" >/dev/null
echo
echo "Web and API are responding at $url"
