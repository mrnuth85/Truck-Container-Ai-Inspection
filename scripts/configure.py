import sys
import base64
import os
import secrets
from pathlib import Path

path = Path(".env")
if not path.exists():
    data = Path(".env.example").read_text()
    for key in [
        "MYSQL_PASSWORD",
        "JWT_SECRET",
        "ENCRYPTION_MASTER_KEY",
        "REPORT_SIGNING_SECRET",
    ]:
        value = (
            base64.urlsafe_b64encode(os.urandom(32)).decode()
            if key == "ENCRYPTION_MASTER_KEY"
            else secrets.token_hex(32)
        )
        data = data.replace(key + "=\n", key + "=" + value + "\n")
    if "--stdout" in sys.argv:
        sys.stdout.write(data)
        sys.exit(0)
    with open(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "w") as f:
        f.write(data)
