#!/usr/bin/env bash
# Run from the repository root. Use --init once, then --start for restarts.
set -euo pipefail
umask 077
fail() { echo "$*" >&2; exit 1; }
[[ -f docker-compose.yml && -f scripts/configure.py ]] || fail 'Run from the SV AI Damage Inspector repository root.'
[[ -z ${COMPOSE_FILE:-} && -z ${COMPOSE_PROJECT_NAME:-} ]] || fail 'Unset COMPOSE_FILE and COMPOSE_PROJECT_NAME first.'
case "${1:-}" in
  --init)
    [[ $# == 1 || $# == 3 ]] || fail 'Usage: --init [domain /absolute/certificate-directory]'
    [[ ! -e .env && ! -e docker-compose.override.yml && ! -e .env.vps ]] || fail 'Existing installation or override found. Nothing was replaced.'
    docker info >/dev/null
    docker compose version
    for name in mysql-container Redis-On-Mac; do
      if docker container inspect "$name" >/dev/null 2>&1; then fail "$name already exists. Use the existing-container instructions."; fi
    done
    [[ -z $(docker volume ls -q --filter label=com.docker.compose.project=sv-ai-damage-inspector) ]] || fail 'Existing project data detected. Restore the original settings first.'
    [[ -z $(docker ps -aq --filter label=com.docker.compose.project=sv-ai-damage-inspector) ]] || fail 'Existing Compose project detected.'
    if docker network inspect sv-damage-shared >/dev/null 2>&1; then fail 'Existing shared network detected. Use an isolated fresh host or existing-container instructions.'; fi
    python3 - <<'PY'
import socket
with socket.socket() as sock:
    sock.bind(("0.0.0.0", 8087))
PY
    if [[ $# == 3 ]]; then
      [[ $2 =~ ^[a-zA-Z0-9.-]+$ && $2 == *.* && $3 =~ ^/[a-zA-Z0-9_./-]+$ ]] || fail 'Use a DNS name and an absolute certificate directory without spaces.'
      [[ -s "$3/fullchain.pem" && -s "$3/privkey.pem" ]] || fail 'Missing fullchain.pem or privkey.pem.'
    fi
    mkdir .env.vps
    python3 scripts/configure.py
    python3 - "${2:-}" <<'PY'
import secrets, sys
from pathlib import Path
domain = sys.argv[1]
env = Path(".env")
data = env.read_text()
password = secrets.token_hex(32)
data = data.replace("redis://Redis-On-Mac:6379/0", f"redis://:{password}@Redis-On-Mac:6379/0")
if domain:
    data = data.replace("APP_ENV=development", "APP_ENV=production")
    data = data.replace("APP_BASE_URL=http://localhost:8087", f"APP_BASE_URL=https://{domain}:8087")
    nginx = Path("frontend/nginx.conf").read_text()
    assert nginx.count("listen 80;") == 1 and "location = /api/admin/live {" in nginx
    nginx = nginx.replace("listen 80;", """listen 80;
  listen 443 ssl;
  ssl_certificate /tls/fullchain.pem;
  ssl_certificate_key /tls/privkey.pem;""")
    nginx = nginx.replace("location = /api/admin/live {", """location = /api/admin/live {
    proxy_set_header X-Forwarded-For $remote_addr;
    proxy_set_header X-Forwarded-Proto $scheme;""")
    nginx = nginx.replace("proxy_set_header Host $host;", "proxy_set_header Host $http_host;\n    proxy_set_header X-Forwarded-Proto $scheme;")
    Path(".env.vps/default.conf").write_text(nginx)
    Path(".env.vps/domain").write_text(domain + "\n")
env.write_text(data)
Path(".env.vps/mysql.env").write_text("MYSQL_ROOT_PASSWORD="+secrets.token_hex(32)+"\n")
Path(".env.vps/redis.env").write_text("REDIS_PASSWORD="+password+"\n")
PY
    cat > docker-compose.override.yml <<'YAML'
services:
  mysql:
    image: mysql:8.4
    container_name: mysql-container
    restart: unless-stopped
    networks: [shared]
    env_file: .env.vps/mysql.env
    environment:
      MYSQL_DATABASE: sv_ai_damage_inspector
      MYSQL_USER: sv_damage_app
      MYSQL_PASSWORD: ${MYSQL_PASSWORD:?Missing database password}
    volumes:
      - mysql-data:/var/lib/mysql
    healthcheck:
      test: ["CMD-SHELL", "MYSQL_PWD=$$MYSQL_PASSWORD mysql -h127.0.0.1 -u sv_damage_app sv_ai_damage_inspector -e 'SELECT 1' >/dev/null"]
      interval: 5s
      timeout: 4s
      retries: 30
  redis:
    image: redis:7-alpine
    container_name: Redis-On-Mac
    restart: unless-stopped
    networks: [shared]
    env_file: .env.vps/redis.env
    volumes: [redis-data:/data]
    command: ["/bin/sh", "-ec", "printf 'requirepass %s\\nappendonly yes\\n' \"$$REDIS_PASSWORD\" | exec redis-server -"]
    user: redis
    healthcheck:
      test: ["CMD-SHELL", "REDISCLI_AUTH=$$REDIS_PASSWORD redis-cli ping | grep -qx PONG"]
      interval: 5s
      timeout: 4s
      retries: 30
YAML
    if [[ $# == 3 ]]; then
      cat >> docker-compose.override.yml <<YAML
  web:
    ports: !override
      - "0.0.0.0:8087:443"
    volumes:
      - ./.env.vps/default.conf:/etc/nginx/conf.d/default.conf:ro
      - $3:/tls:ro
  api:
    environment:
      FORWARDED_ALLOW_IPS: "*"
YAML
    fi
    printf 'volumes:\n  mysql-data: {}\n  redis-data: {}\n' >> docker-compose.override.yml
    docker compose config --quiet
    echo 'Configuration prepared. Run --start to launch.'
    ;;
  --start)
    [[ -f .env.vps/mysql.env && -f docker-compose.override.yml && -s .env ]] || fail 'Missing VPS settings. Run --init on a fresh host.'
    docker compose config --quiet
    docker network inspect sv-damage-shared >/dev/null 2>&1 || docker network create sv-damage-shared
    docker compose build setup web
    docker compose up -d --wait --wait-timeout 200 mysql redis
    docker compose run --rm --no-deps setup
    docker compose up -d --no-build --wait --wait-timeout 200
    if [[ -f .env.vps/domain ]]; then
      domain=$(cat .env.vps/domain)
      curl -fsS --resolve "$domain:8087:127.0.0.1" "https://$domain:8087/api/v1/ready"
      printf '\nOpen https://%s:8087\n' "$domain"
    else
      ./scripts/verify.sh
      echo 'Use an SSH tunnel to 127.0.0.1:8087.'
    fi
    ;;
  *) fail 'Usage: bash scripts/vps-8087.sh --init [domain /absolute/certificate-directory] | --start' ;;
esac
