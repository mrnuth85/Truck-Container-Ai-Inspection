"""Verify container DNS, authenticated access and private storage before migrations."""

import sys
import time
import tempfile
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from redis import Redis
from redis.exceptions import RedisError, AuthenticationError
from db import cipher, engine, env, storage


def check():
    cipher()
    with tempfile.TemporaryFile(dir=storage) as stream:
        stream.write(b"ok")
    with Redis.from_url(
        env["REDIS_URL"], socket_connect_timeout=3, socket_timeout=3
    ) as client:
        client.ping()
    with engine.connect() as conn:
        schema, version = conn.execute(text("SELECT DATABASE(), VERSION()")).one()
        if schema != "sv_ai_damage_inspector":
            raise SystemExit("Wrong target schema")
        print("MySQL", version, schema, "and Redis ready")


if __name__ == "__main__":
    for attempt in range(10):
        try:
            check()
            break
        except AuthenticationError:
            sys.exit("Redis authentication failed. Check REDIS_URL.")
        except DBAPIError as exc:
            if exc.orig.args[0] in (1044, 1045, 1049):
                print(
                    "MySQL database or grant check failed",
                    exc.orig.args[0],
                    file=sys.stderr,
                )
                sys.exit(42)
        except RedisError:
            pass
        time.sleep(2)
    else:
        sys.exit(
            "Timed out connecting to existing MySQL or Redis. Check internal ports and shared network."
        )
