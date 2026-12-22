"""Optional integration check using an isolated Redis container."""

import os
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import HTTPException
from redis import Redis
from sign_in import reserve, release


@pytest.mark.skipif(
    not os.getenv("SV_TEST_REDIS_URL"), reason="requires isolated Redis"
)
def test_login_quotas():
    cache = Redis.from_url(os.environ["SV_TEST_REDIS_URL"])
    email = uuid4().hex
    request = SimpleNamespace(client=SimpleNamespace(host=uuid4().hex), headers={})
    for _ in range(12):
        release(cache, reserve(cache, email, request))
    for _ in range(8):
        keys, _ = reserve(cache, email, request)
    with pytest.raises(HTTPException) as blocked:
        reserve(cache, email, request)
    assert 0 < int(blocked.value.headers["Retry-After"]) <= 300
    assert 0 < cache.ttl(keys[0]) <= 300
    for _ in range(52):
        reserve(cache, uuid4().hex, request)
    with pytest.raises(HTTPException) as blocked:
        reserve(cache, uuid4().hex, request)
    assert blocked.value.status_code == 429
