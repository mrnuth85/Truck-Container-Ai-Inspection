"""Exercise the Compose entrypoint without requiring a live Docker daemon."""

from types import SimpleNamespace

import pytest
from sqlalchemy import inspect, text
from alembic.config import Config
from alembic.script import ScriptDirectory

import bootstrap
from db import Base, Session, User, engine, passwords


@pytest.fixture
def empty_database(monkeypatch):
    assert engine.dialect.name == "sqlite"
    Base.metadata.drop_all(engine)
    with engine.begin() as conn:
        conn.exec_driver_sql("DROP TABLE IF EXISTS alembic_version")
    monkeypatch.setattr(
        bootstrap.subprocess, "run", lambda *a: SimpleNamespace(returncode=0)
    )
    monkeypatch.setattr(bootstrap.sys, "stdin", SimpleNamespace(isatty=lambda: False))


def test_setup_first_launch_and_restart(empty_database, monkeypatch):
    # Background Compose launches cannot silently claim the first account.
    with pytest.raises(SystemExit, match="First launch"):
        bootstrap.main()
    with engine.connect() as conn:
        head = ScriptDirectory.from_config(Config("alembic.ini")).get_current_head()
        assert conn.scalar(text("select version_num from alembic_version")) == head
    monkeypatch.setattr(bootstrap.sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr("builtins.input", lambda _: "owner@example.test")
    monkeypatch.setattr("admin.getpass.getpass", lambda _: "test-credential-only")
    bootstrap.main()
    monkeypatch.setattr(bootstrap.sys.stdin, "isatty", lambda: False)
    bootstrap.main()
    with Session() as db:
        owner = db.query(User).one()
        assert owner.email == "owner@example.test" and owner.role == "admin"
        assert passwords.verify(owner.password, "test-credential-only")


def test_setup_preserves_preflight_exit(empty_database, monkeypatch):
    monkeypatch.setattr(
        bootstrap.subprocess, "run", lambda *a: SimpleNamespace(returncode=42)
    )
    with pytest.raises(SystemExit) as err:
        bootstrap.main()
    assert err.value.code == 42
    assert "users" not in inspect(engine).get_table_names()
