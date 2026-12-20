"""Tokens carry a fingerprint of the password hash (CRM-TASK-125).

docs/change-password.md 3.1 and section 10 item 1: both tokens carry a `pwd`
claim, an HMAC of the user's current password hash keyed with SECRET_KEY. Once
the hash changes, every token signed before it stops working. Real tokens go
through the real endpoints; only Redis is swapped for an in-memory stand-in.
"""

import hashlib
import hmac
import json
import logging

import pytest
import pytest_asyncio
from sqlalchemy import update

from app.config import settings
from app.models.user import User
from app.services import auth_service
from app.utils.security import (
    create_access_token,
    create_refresh_token,
    decode_token,
    hash_password,
    password_fingerprint,
)

REP_ID = "u-rep"
ADMIN_ID = "u-admin"
REP_EMAIL = "rep@example.com"
ADMIN_EMAIL = "admin@example.com"
REP_SECRET = "rep-secret-1"
ADMIN_SECRET = "admin-secret-1"
NEW_SECRET = "rep-secret-2"

# bcrypt is slow; hash once for the module.
REP_HASH = hash_password(REP_SECRET)
ADMIN_HASH = hash_password(ADMIN_SECRET)


class _FakeRedis:
    def __init__(self) -> None:
        self.store: dict[str, str] = {}

    async def exists(self, key: str) -> int:
        return 1 if key in self.store else 0

    async def incr(self, key: str) -> int:
        value = int(self.store.get(key, "0")) + 1
        self.store[key] = str(value)
        return value

    async def expire(self, key: str, seconds: int) -> bool:
        return key in self.store

    async def setex(self, key: str, seconds: int, value: str) -> bool:
        self.store[key] = value
        return True

    async def delete(self, key: str) -> int:
        return 1 if self.store.pop(key, None) is not None else 0


@pytest.fixture(autouse=True)
def fake_redis(monkeypatch):
    redis = _FakeRedis()

    async def _get_redis():
        return redis

    monkeypatch.setattr(auth_service, "get_redis", _get_redis)
    return redis


@pytest_asyncio.fixture
async def people(async_session_maker):
    async with async_session_maker() as session:
        session.add_all(
            [
                User(
                    id=REP_ID,
                    name="Rep",
                    email=REP_EMAIL,
                    password_hash=REP_HASH,
                    role="sales",
                ),
                User(
                    id=ADMIN_ID,
                    name="Admin",
                    email=ADMIN_EMAIL,
                    password_hash=ADMIN_HASH,
                    role="admin",
                ),
            ]
        )
        await session.commit()
    return async_session_maker


async def _login(client, email: str, password: str) -> dict:
    resp = await client.post("/api/auth/login", json={"email": email, "password": password})
    assert resp.status_code == 200, resp.text
    return resp.json()["data"]


async def _me(client, access_token: str):
    return await client.get("/api/auth/me", headers={"Authorization": f"Bearer {access_token}"})


async def _refresh(client, refresh_token: str):
    return await client.post("/api/auth/refresh", json={"refresh_token": refresh_token})


def _assert_refresh_refused(resp) -> None:
    assert resp.status_code == 401
    assert resp.json()["error"]["code"] == "TOKEN_ERROR"


async def _set_user(maker, user_id: str, **values) -> None:
    async with maker() as session:
        await session.execute(update(User).where(User.id == user_id).values(**values))
        await session.commit()


def _claims(pwd) -> dict:
    return {"sub": REP_ID, "email": REP_EMAIL, "role": "sales", "pwd": pwd}


def _no_pwd_claims() -> dict:
    return {"sub": REP_ID, "email": REP_EMAIL, "role": "sales"}


# AC1: HMAC-SHA256 keyed with SECRET_KEY's UTF-8 bytes, first 32 hex chars.
def test_fingerprint_is_keyed_hmac_truncated_to_32_hex():
    expected = hmac.new(
        settings.secret_key.encode("utf-8"), REP_HASH.encode("utf-8"), hashlib.sha256
    ).hexdigest()[:32]

    assert password_fingerprint(REP_HASH) == expected
    assert len(expected) == 32
    assert password_fingerprint(ADMIN_HASH) != expected


# AC1 + AC5: both tokens from login carry `pwd`; other claims unchanged; the
# decoded tokens contain no password hash, nor an unkeyed digest of it.
async def test_decoded_tokens_carry_fingerprint_not_hash(client, people):
    data = await _login(client, REP_EMAIL, REP_SECRET)

    for token, kind in ((data["access_token"], "access"), (data["refresh_token"], "refresh")):
        payload = decode_token(token)
        assert set(payload) == {"sub", "email", "role", "pwd", "exp", "type"}
        assert payload["type"] == kind
        assert payload["sub"] == REP_ID
        assert payload["pwd"] == password_fingerprint(REP_HASH)
        dumped = json.dumps(payload)
        assert REP_HASH not in dumped
        assert hashlib.sha256(REP_HASH.encode("utf-8")).hexdigest()[:32] not in dumped


# AC5: both tokens from login work.
async def test_login_tokens_work(client, people):
    data = await _login(client, REP_EMAIL, REP_SECRET)

    me = await _me(client, data["access_token"])
    assert me.status_code == 200
    assert me.json()["data"]["id"] == REP_ID

    refreshed = await _refresh(client, data["refresh_token"])
    assert refreshed.status_code == 200
    new = refreshed.json()["data"]
    assert (await _me(client, new["access_token"])).status_code == 200


# AC2 + AC3 + AC5: once the hash changes, both earlier tokens are refused.
async def test_changed_hash_invalidates_both_tokens(client, people):
    data = await _login(client, REP_EMAIL, REP_SECRET)

    await _set_user(people, REP_ID, password_hash=hash_password(NEW_SECRET))

    assert (await _me(client, data["access_token"])).status_code == 401
    _assert_refresh_refused(await _refresh(client, data["refresh_token"]))


# AC2 + AC5: an access token without `pwd` is 401.
async def test_access_token_without_pwd_is_401(client, people):
    token = create_access_token(_no_pwd_claims())
    assert (await _me(client, token)).status_code == 401


# AC3 + AC5: a refresh token without `pwd` is 401 TOKEN_ERROR.
async def test_refresh_token_without_pwd_is_refused(client, people):
    token = create_refresh_token(_no_pwd_claims())
    _assert_refresh_refused(await _refresh(client, token))


# AC2 + AC5: `pwd` of the wrong type, or with non-ASCII characters, is 401
# rather than a 500 from hmac.compare_digest.
@pytest.mark.parametrize(
    "bad_pwd",
    [123, None, ["x"], {"a": 1}, True, "指纹" * 16, "é" + "0" * 31],
)
async def test_access_token_with_bad_pwd_is_401(client, people, bad_pwd):
    token = create_access_token(_claims(bad_pwd))
    assert (await _me(client, token)).status_code == 401


# AC3 + AC5: the same malformed `pwd` on a refresh token is 401 TOKEN_ERROR.
@pytest.mark.parametrize(
    "bad_pwd",
    [123, None, ["x"], {"a": 1}, True, "指纹" * 16, "é" + "0" * 31],
)
async def test_refresh_token_with_bad_pwd_is_refused(client, people, bad_pwd):
    token = create_refresh_token(_claims(bad_pwd))
    _assert_refresh_refused(await _refresh(client, token))


# AC2 + AC5: disabled and fingerprint mismatch together is 401, not 403.
async def test_disabled_and_changed_hash_is_401(client, people):
    data = await _login(client, REP_EMAIL, REP_SECRET)

    await _set_user(people, REP_ID, is_active=False, password_hash=hash_password(NEW_SECRET))

    assert (await _me(client, data["access_token"])).status_code == 401


# AC2 + AC3 + AC5: disabled alone with a matching fingerprint stays 403 on
# requests, and refresh is refused as before.
async def test_disabled_only_is_403(client, people):
    data = await _login(client, REP_EMAIL, REP_SECRET)

    await _set_user(people, REP_ID, is_active=False)

    assert (await _me(client, data["access_token"])).status_code == 403
    _assert_refresh_refused(await _refresh(client, data["refresh_token"]))


# AC3: a blacklisted (logged-out) refresh token is still refused.
async def test_logged_out_refresh_token_still_refused(client, people):
    data = await _login(client, REP_EMAIL, REP_SECRET)

    out = await client.post(
        "/api/auth/logout",
        json={"refresh_token": data["refresh_token"]},
        headers={"Authorization": f"Bearer {data['access_token']}"},
    )
    assert out.status_code == 200

    _assert_refresh_refused(await _refresh(client, data["refresh_token"]))


# AC3: an access token sent to the refresh endpoint is still refused.
async def test_access_token_on_refresh_still_refused(client, people):
    data = await _login(client, REP_EMAIL, REP_SECRET)
    _assert_refresh_refused(await _refresh(client, data["access_token"]))


# AC4 + AC5, design example 8: an admin resets the rep's password through the
# existing user update endpoint; the rep's earlier tokens both stop working,
# the new password logs in, and the admin's own session is untouched.
async def test_admin_reset_logs_the_user_out(client, people):
    rep = await _login(client, REP_EMAIL, REP_SECRET)
    admin = await _login(client, ADMIN_EMAIL, ADMIN_SECRET)

    resp = await client.put(
        f"/api/users/{REP_ID}",
        json={"password": NEW_SECRET},
        headers={"Authorization": f"Bearer {admin['access_token']}"},
    )
    assert resp.status_code == 200

    assert (await _me(client, rep["access_token"])).status_code == 401
    _assert_refresh_refused(await _refresh(client, rep["refresh_token"]))

    old = await client.post("/api/auth/login", json={"email": REP_EMAIL, "password": REP_SECRET})
    assert old.status_code == 401
    again = await _login(client, REP_EMAIL, NEW_SECRET)
    assert (await _me(client, again["access_token"])).status_code == 200

    assert (await _me(client, admin["access_token"])).status_code == 200


# AC4: when the hash does not change (admin edits only the name), the rep's
# tokens keep working across repeated requests and refreshes.
async def test_unchanged_hash_keeps_tokens_working(client, people):
    rep = await _login(client, REP_EMAIL, REP_SECRET)
    admin = await _login(client, ADMIN_EMAIL, ADMIN_SECRET)

    resp = await client.put(
        f"/api/users/{REP_ID}",
        json={"name": "Rep Renamed"},
        headers={"Authorization": f"Bearer {admin['access_token']}"},
    )
    assert resp.status_code == 200

    for _ in range(3):
        assert (await _me(client, rep["access_token"])).status_code == 200

    refresh_token = rep["refresh_token"]
    for _ in range(3):
        refreshed = await _refresh(client, refresh_token)
        assert refreshed.status_code == 200
        tokens = refreshed.json()["data"]
        assert (await _me(client, tokens["access_token"])).status_code == 200
        refresh_token = tokens["refresh_token"]


# AC4: the application's own logging writes no token, fingerprint or hash.
# Scoped to `app`: SQLAlchemy's statement parameters are task 126's
# `hide_parameters`, not this one.
async def test_tokens_fingerprints_and_hashes_not_logged(client, people, caplog):
    caplog.set_level(logging.DEBUG, logger="app")

    rep = await _login(client, REP_EMAIL, REP_SECRET)
    await _me(client, rep["access_token"])
    await _refresh(client, rep["refresh_token"])
    await _set_user(people, REP_ID, password_hash=hash_password(NEW_SECRET))
    await _me(client, rep["access_token"])
    await _refresh(client, rep["refresh_token"])

    text = caplog.text
    for secret in (
        rep["access_token"],
        rep["refresh_token"],
        password_fingerprint(REP_HASH),
        REP_HASH,
    ):
        assert secret not in text
