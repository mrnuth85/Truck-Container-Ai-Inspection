#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
umask 077
password=$(sed -n 's/^MYSQL_PASSWORD=//p' .env)
test -n "$password"
mysql_tool(){
    { printf '%s\n' "$password"; cat; } | docker exec -i mysql-container sh -c 'IFS= read -r MYSQL_PWD && export MYSQL_PWD && exec "$@"' sh "$@"
}
if [ "$1" = backup ]; then
    path=backups/$(date '+%Y%m%d-%H%M%S')
    mkdir -p backups
    mkdir "$path"
    mysql_tool mysqldump -usv_damage_app --single-transaction --skip-lock-tables --no-tablespaces --set-gtid-purged=OFF --skip-add-locks --skip-add-drop-table sv_ai_damage_inspector </dev/null >"$path/data.sql"
    docker compose run --rm -T --no-deps api tar cf - -C /app/storage . >"$path/evidence.tar"
    (cd "$path" && shasum -a 256 data.sql evidence.tar > checksums)
    echo "$path"
elif [ "$1" = restore ]; then
    path=${2:?Specify a trusted backup directory}
    (cd "$path" && shasum -a 256 -c checksums)
    count=$(printf '%s\n' 'SELECT COUNT(*) FROM information_schema.tables WHERE table_schema=DATABASE();' | mysql_tool mysql -N -usv_damage_app sv_ai_damage_inspector)
    test "$count" = 0 || { echo 'Requires empty destination database'; exit 1; }
    docker compose run --rm -T --no-deps api sh -c 'test -z "$(ls -A /app/storage)"'
    mysql_tool mysql -usv_damage_app sv_ai_damage_inspector <"$path/data.sql"
    docker compose run --rm -T --no-deps api tar xf - -C /app/storage <"$path/evidence.tar"
else exit 2; fi
