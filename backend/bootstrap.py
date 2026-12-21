"""Run once before application services, also safe to repeat on restart."""

import subprocess
import sys
from alembic import command
from alembic.config import Config
from db import Session, User
from admin import ensure_admin


def main():
    # Preserve the database-specific exit code for the first-run launcher.
    result = subprocess.run([sys.executable, "preflight.py"])
    if result.returncode:
        raise SystemExit(result.returncode)
    command.upgrade(Config("alembic.ini"), "head")
    with Session.begin() as db:
        if db.query(User.id).filter_by(role="admin", active=True).first():
            print("Database and administrator ready.")
            return
        if not sys.stdin.isatty():
            raise SystemExit(
                "First launch needs an administrator. Run ./Start.command or docker compose run --rm setup in a terminal."
            )
        ensure_admin(db)


if __name__ == "__main__":
    main()
