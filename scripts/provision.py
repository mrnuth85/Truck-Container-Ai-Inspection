"""Explicit first-time setup inside the existing MySQL container."""

from pathlib import Path
import subprocess
import re
from getpass import getpass

values = dict(
    line.split("=", 1) for line in Path(".env").read_text().splitlines() if "=" in line
)
password = values["MYSQL_PASSWORD"]
if values["MYSQL_USER"] != "sv_damage_app" or not re.fullmatch(
    "[a-f0-9]{64}", password
):
    raise SystemExit(
        "Automatic setup requires generated credentials. Use manual grants for custom credentials."
    )
if (
    input(
        "Create sv_ai_damage_inspector and sv_damage_app in mysql-container? Type CREATE: "
    )
    != "CREATE"
):
    raise SystemExit("Cancelled")
admin = getpass("Existing MySQL root password (used once): ")
if not admin or "\n" in admin:
    raise SystemExit("Invalid password")
# Pass credentials only on stdin. Existing accounts and databases are never reset.
statement = f"""
CREATE DATABASE IF NOT EXISTS sv_ai_damage_inspector CHARACTER SET utf8mb4 COLLATE utf8mb4_general_ci;
CREATE USER 'sv_damage_app'@'%' IDENTIFIED BY '{password}';
GRANT SELECT,INSERT,UPDATE,DELETE,CREATE,ALTER,INDEX,REFERENCES ON `sv\\_ai\\_damage\\_inspector`.* TO 'sv_damage_app'@'%';
"""
result = subprocess.run(
    [
        "docker",
        "exec",
        "-i",
        "mysql-container",
        "sh",
        "-c",
        "IFS= read -r MYSQL_PWD && export MYSQL_PWD && exec mysql -uroot --batch",
    ],
    input=admin + "\n" + statement,
    text=True,
    stderr=subprocess.PIPE,
)
if result.returncode:
    raise SystemExit(
        "Provisioning stopped. Verify administrative access and existing grants. No account was reset."
    )
