"""Guard direct pins, including extras, even if tests use a host environment."""
from importlib.metadata import distribution
from pathlib import Path

from packaging.requirements import Requirement
from packaging.utils import canonicalize_name


def test_mysql_authentication_dependency():
    source = Path(__file__).resolve().parents[1] / "requirements.txt"
    requirements = {
        canonicalize_name(r.name): r
        for r in map(Requirement, source.read_text().splitlines())
    }
    mysql = requirements["pymysql"]
    assert "rsa" in mysql.extras
    installed = distribution(mysql.name)
    assert installed.version in mysql.specifier
    crypto_pin = next(iter(requirements["cryptography"].specifier))
    assert crypto_pin.operator == "=="
    dependencies = [
        r
        for r in map(Requirement, installed.requires or [])
        if canonicalize_name(r.name) == "cryptography"
        and (not r.marker or r.marker.evaluate({"extra": "rsa"}))
    ]
    assert dependencies
    for dependency in dependencies:
        assert crypto_pin.version in dependency.specifier, str(dependency)
