#!/bin/bash
# Keep the MySQL administrator password out of files, process arguments and Compose.
set -euo pipefail
cd "$(dirname "$0")/.."
password=$(sed -n 's/^MYSQL_PASSWORD=//p' .env)
if ! grep -qx 'MYSQL_USER=sv_damage_app' .env || ! [[ "$password" =~ ^[0-9a-f]{64}$ ]]; then
    echo 'Automatic setup requires the generated sv_damage_app credentials. Check .env.' >&2
    exit 1
fi
read -r -p 'Create the dedicated schema and sv_damage_app in mysql-container? Type CREATE to proceed: ' answer
[[ "$answer" == CREATE ]] || { echo 'Cancelled.'; exit 1; }
IFS= read -r -s -p 'Existing MySQL root password (used once): ' admin
printf '\n'
[[ -n "$admin" ]] || { echo 'Missing password.'; exit 1; }
if ! {
    printf '%s\n' "$admin"
    printf '%s\n' 'CREATE DATABASE IF NOT EXISTS sv_ai_damage_inspector CHARACTER SET utf8mb4 COLLATE utf8mb4_general_ci;'
    printf "CREATE USER 'sv_damage_app'@'%%' IDENTIFIED BY '%s';\n" "$password"
    printf '%s\n' "GRANT SELECT,INSERT,UPDATE,DELETE,CREATE,ALTER,INDEX,REFERENCES ON \`sv\\_ai\\_damage\\_inspector\`.* TO 'sv_damage_app'@'%';"
} | docker exec -i mysql-container sh -c 'IFS= read -r MYSQL_PWD && export MYSQL_PWD && exec mysql -uroot --batch' 2>/dev/null; then
    echo 'Could not provision MySQL. Check root access or an existing sv_damage_app account. No passwords were reset.' >&2
    exit 1
fi
