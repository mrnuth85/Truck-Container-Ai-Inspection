import getpass
from db import Session, User, passwords, audit


def ensure_admin(db):
    if not db.query(User).filter_by(role="admin", active=True).first():
        email = input("Administrator email: ").strip().lower()
        secret = getpass.getpass("New password (12+ characters): ")
        if (
            "@" not in email
            or len(secret) < 12
            or secret != getpass.getpass("Confirm password: ")
        ):
            raise SystemExit("Invalid email, short password or confirmation mismatch")
        user = User(email=email, password=passwords.hash(secret), role="admin")
        db.add(user)
        db.flush()
        audit(db, user, "Administrator created")


if __name__ == "__main__":
    with Session.begin() as db:
        ensure_admin(db)
