"""Changing one's own password: the endpoint (CRM-TASK-127).

docs/change-password.md 3.2, item 2 of section 4 and item 4 of section 10:
POST /api/auth/change-password hands the body to auth_service.change_password
and turns its errors into statuses; login and /api/auth/me return
`is_demo_account`. Real tokens from the real login, the real get_current_user;
only Redis is swapped for an in-memory stand-in.

Acceptance criteria referred to below:
AC1 request body, user from the token, 422 from the framework; AC2 error codes
to statuses in the project's failure envelope, `fields.remaining`, never 401;
AC3 success body and Cache-Control; AC4 `is_demo_account` on login and /me,
user management unchanged.
"""

from datetime import timedelta

import pytest
import pytest_asyncio
from sqlalchemy import update

from app.models.user import User
from app.services import auth_service
from app.utils.security import create_access_token, hash_password, password_fingerprint

REP_ID = "u-rep"
OTHER_ID = "u-other"
DEMO_ID = "u-demo"
ADMIN_ID = "u-admin"
REP_EMAIL = "rep@example.com"
OTHER_EMAIL = "other@example.com"
# Mixed case as stored; the demo list compares case-insensitively. The domain is
# lowercase because EmailStr lowercases it on login (it keeps the local part).
DEMO_EMAIL = "Ryan@crm.com"
ADMIN_EMAIL = "boss@example.com"
REP_SECRET = "rep-secret-1"
NEW_SECRET = "rep-secret-2"
OTHER_SECRET = "other-secret-1"
DEMO_SECRET = "demo-secret-1"
ADMIN_SECRET = "admin-secret-1"

# bcrypt is slow; hash once for the module.
REP_HASH = hash_password(REP_SECRET)
OTHER_HASH = hash_password(OTHER_SECRET)
DEMO_HASH = hash_password(DEMO_SECRET)
ADMIN_HASH = hash_password(ADMIN_SECRET)

URL = "/api/auth/change-password"
ERROR_KEYS = {"code", "message", "fields"}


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
                User(id=REP_ID, name="Rep", email=REP_EMAIL, password_hash=REP_HASH, role="sales"),
                User(
                    id=OTHER_ID,
                    name="Other",
                    email=OTHER_EMAIL,
                    password_hash=OTHER_HASH,
                    role="sales",
                ),
                User(
                    id=DEMO_ID, name="Demo", email=DEMO_EMAIL, password_hash=DEMO_HASH, role="sales"
                ),
                User(
                    id=ADMIN_ID,
                    name="Boss",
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


async def _post(client, access_token, body):
    headers = {"Authorization": f"Bearer {access_token}"} if access_token is not None else {}
    return await client.post(URL, json=body, headers=headers)


async def _change(client, access_token: str, current: str, new: str):
    return await _post(client, access_token, {"current_password": current, "new_password": new})


async def _stored_hash(maker, user_id: str = REP_ID) -> str:
    async with maker() as session:
        user = await session.get(User, user_id)
        return user.password_hash


def _attempts(redis: _FakeRedis, email: str) -> int:
    return int(redis.store.get(f"{auth_service.LOGIN_ATTEMPT_PREFIX}{email.lower()}", "0"))


def _assert_failure(resp, status_code: int, code: str, fields=None) -> None:
    assert resp.status_code == status_code, resp.text
    body = resp.json()
    assert body["success"] is False
    assert set(body["error"]) == ERROR_KEYS
    assert body["error"]["code"] == code
    assert isinstance(body["error"]["message"], str) and body["error"]["message"]
    assert body["error"]["fields"] == fields
    assert resp.headers["cache-control"] == "no-store"


# --------------------------------------------------------------------------- #
#  Error codes                                                                 #
# --------------------------------------------------------------------------- #


# AC2: each new-password and current-password code of the 3.2 table maps to its
# status in the failure envelope, with no-store; none is 401; the password stays.
@pytest.mark.parametrize(
    "current,new,status_code,code",
    [
        (REP_SECRET, "short", 400, "PASSWORD_TOO_SHORT"),
        (REP_SECRET, "abcdefg\x00", 400, "PASSWORD_INVALID"),
        (REP_SECRET, "a" * 73, 400, "PASSWORD_TOO_LONG"),
        (REP_SECRET, REP_SECRET, 400, "PASSWORD_UNCHANGED"),
    ],
)
async def test_rule_codes(client, people, current, new, status_code, code):
    rep = await _login(client, REP_EMAIL, REP_SECRET)

    resp = await _change(client, rep["access_token"], current, new)

    _assert_failure(resp, status_code, code)
    assert await _stored_hash(people) == REP_HASH
    assert (await _me(client, rep["access_token"])).status_code == 200


# AC2: WRONG_PASSWORD is 400 with fields.remaining counting down 4..1; the
# fifth is 423 ACCOUNT_LOCKED without fields, and the lock then holds for the
# right password too. None of them is 401, and the session keeps working.
async def test_wrong_password_remaining_then_locked(client, people):
    rep = await _login(client, REP_EMAIL, REP_SECRET)

    for remaining in (4, 3, 2, 1):
        resp = await _change(client, rep["access_token"], "wrong-secret", NEW_SECRET)
        _assert_failure(resp, 400, "WRONG_PASSWORD", {"remaining": remaining})

    resp = await _change(client, rep["access_token"], "wrong-secret", NEW_SECRET)
    _assert_failure(resp, 423, "ACCOUNT_LOCKED")

    resp = await _change(client, rep["access_token"], REP_SECRET, NEW_SECRET)
    _assert_failure(resp, 423, "ACCOUNT_LOCKED")

    assert await _stored_hash(people) == REP_HASH
    assert (await _me(client, rep["access_token"])).status_code == 200


# AC2: an account already locked (here by wrong logins) is 423 ACCOUNT_LOCKED.
async def test_locked_by_login(client, people):
    rep = await _login(client, REP_EMAIL, REP_SECRET)
    for _ in range(auth_service.MAX_LOGIN_ATTEMPTS):
        await client.post("/api/auth/login", json={"email": REP_EMAIL, "password": "wrong-secret"})

    resp = await _change(client, rep["access_token"], REP_SECRET, NEW_SECRET)

    _assert_failure(resp, 423, "ACCOUNT_LOCKED")
    assert await _stored_hash(people) == REP_HASH


# AC2: the password written elsewhere between verification and the update is
# 409 PASSWORD_CHANGED_ELSEWHERE, and the other write stays.
async def test_changed_elsewhere_is_409(client, people, monkeypatch):
    rep = await _login(client, REP_EMAIL, REP_SECRET)
    reset = auth_service.reset_login_attempts

    async def reset_then_other_window_writes(email: str) -> None:
        await reset(email)
        async with people() as session:
            await session.execute(
                update(User).where(User.id == REP_ID).values(password_hash=OTHER_HASH)
            )
            await session.commit()

    monkeypatch.setattr(auth_service, "reset_login_attempts", reset_then_other_window_writes)

    resp = await _change(client, rep["access_token"], REP_SECRET, NEW_SECRET)

    _assert_failure(resp, 409, "PASSWORD_CHANGED_ELSEWHERE")
    assert await _stored_hash(people) == OTHER_HASH


# AC2, design example 7: a demo account is 403 DEMO_ACCOUNT even with the
# right current password; its password stays and nothing is counted.
async def test_demo_account_refused(client, people, fake_redis):
    demo = await _login(client, DEMO_EMAIL, DEMO_SECRET)

    resp = await _change(client, demo["access_token"], DEMO_SECRET, NEW_SECRET)

    _assert_failure(resp, 403, "DEMO_ACCOUNT")
    assert await _stored_hash(people, DEMO_ID) == DEMO_HASH
    assert _attempts(fake_redis, DEMO_EMAIL) == 0
    assert (await _me(client, demo["access_token"])).status_code == 200


# --------------------------------------------------------------------------- #
#  Authentication                                                              #
# --------------------------------------------------------------------------- #


def _rep_claims() -> dict:
    return {
        "sub": REP_ID,
        "email": REP_EMAIL,
        "role": "sales",
        "pwd": password_fingerprint(REP_HASH),
    }


# AC1: an invalid token, a refresh token in place of an access token, and an
# expired access token are 401 from the shared login dependency; nothing changes.
@pytest.mark.parametrize("kind", ["garbage", "refresh", "expired"])
async def test_bad_token_is_401(client, people, kind):
    rep = await _login(client, REP_EMAIL, REP_SECRET)
    token = {
        "garbage": "not-a-token",
        "refresh": rep["refresh_token"],
        "expired": create_access_token(_rep_claims(), expires_delta=timedelta(minutes=-5)),
    }[kind]

    resp = await _change(client, token, REP_SECRET, NEW_SECRET)

    assert resp.status_code == 401
    assert await _stored_hash(people) == REP_HASH


# AC1: no Authorization header is the framework's existing 403 (HTTPBearer),
# unchanged by this task.
async def test_no_token_is_framework_403(client, people):
    resp = await _post(client, None, {"current_password": REP_SECRET, "new_password": NEW_SECRET})

    assert resp.status_code == 403
    assert resp.json() == {"detail": "Not authenticated"}
    assert await _stored_hash(people) == REP_HASH


# --------------------------------------------------------------------------- #
#  Request body                                                                #
# --------------------------------------------------------------------------- #


# AC1: a missing field, a wrong type or null is the framework's default 422.
@pytest.mark.parametrize(
    "body",
    [
        {},
        {"current_password": REP_SECRET},
        {"new_password": NEW_SECRET},
        {"current_password": REP_SECRET, "new_password": 12345678},
        {"current_password": 12345678, "new_password": NEW_SECRET},
        {"current_password": REP_SECRET, "new_password": None},
        {"current_password": [REP_SECRET], "new_password": NEW_SECRET},
    ],
)
async def test_bad_body_is_422(client, people, body):
    rep = await _login(client, REP_EMAIL, REP_SECRET)

    resp = await _post(client, rep["access_token"], body)

    assert resp.status_code == 422
    assert "detail" in resp.json()
    assert await _stored_hash(people) == REP_HASH


# AC1: passwords are used as typed -- surrounding spaces are kept on the new
# password and make the current one wrong.
async def test_passwords_not_stripped(client, people):
    rep = await _login(client, REP_EMAIL, REP_SECRET)

    resp = await _change(client, rep["access_token"], f" {REP_SECRET} ", NEW_SECRET)
    _assert_failure(resp, 400, "WRONG_PASSWORD", {"remaining": 4})

    spaced = f"  {NEW_SECRET}  "
    resp = await _change(client, rep["access_token"], REP_SECRET, spaced)
    assert resp.status_code == 200

    fail_login = await client.post(
        "/api/auth/login", json={"email": REP_EMAIL, "password": NEW_SECRET}
    )
    assert fail_login.status_code == 401
    await _login(client, REP_EMAIL, spaced)


# AC1: the request model sets no length limit of its own -- a 7-character or
# over-long new password reaches the business rules, not a 422.
@pytest.mark.parametrize(
    "new,code", [("1234567", "PASSWORD_TOO_SHORT"), ("a" * 5000, "PASSWORD_TOO_LONG")]
)
async def test_lengths_left_to_business_rules(client, people, new, code):
    rep = await _login(client, REP_EMAIL, REP_SECRET)

    resp = await _change(client, rep["access_token"], REP_SECRET, new)

    _assert_failure(resp, 400, code)


# AC1: another user's id (and email) in the body is ignored; only the token's
# user changes, the other user's password and logins stay.
async def test_other_user_id_in_body_ignored(client, people):
    rep = await _login(client, REP_EMAIL, REP_SECRET)
    other = await _login(client, OTHER_EMAIL, OTHER_SECRET)

    resp = await _post(
        client,
        rep["access_token"],
        {
            "current_password": REP_SECRET,
            "new_password": NEW_SECRET,
            "id": OTHER_ID,
            "user_id": OTHER_ID,
            "email": OTHER_EMAIL,
        },
    )

    assert resp.status_code == 200
    assert (await _stored_hash(people, OTHER_ID)) == OTHER_HASH
    assert (await _stored_hash(people, REP_ID)) != REP_HASH
    assert (await _me(client, other["access_token"])).status_code == 200
    await _login(client, OTHER_EMAIL, OTHER_SECRET)
    await _login(client, REP_EMAIL, NEW_SECRET)


# AC1: another user's current password does not help either; the token's user
# is checked against their own password.
async def test_other_users_current_password_is_wrong(client, people):
    rep = await _login(client, REP_EMAIL, REP_SECRET)

    resp = await _post(
        client,
        rep["access_token"],
        {"current_password": OTHER_SECRET, "new_password": NEW_SECRET, "user_id": OTHER_ID},
    )

    _assert_failure(resp, 400, "WRONG_PASSWORD", {"remaining": 4})
    assert await _stored_hash(people, OTHER_ID) == OTHER_HASH


# --------------------------------------------------------------------------- #
#  Success                                                                     #
# --------------------------------------------------------------------------- #


# AC3, design example 1: 200 with exactly the refresh endpoint's three keys and
# no-store; the new tokens work on /me and refresh, the old ones on neither.
async def test_success_tokens(client, people):
    old = await _login(client, REP_EMAIL, REP_SECRET)

    resp = await _change(client, old["access_token"], REP_SECRET, NEW_SECRET)

    assert resp.status_code == 200
    assert resp.headers["cache-control"] == "no-store"
    body = resp.json()
    assert body["success"] is True
    new = body["data"]
    assert set(new) == {"access_token", "refresh_token", "token_type"}
    assert new["token_type"] == "bearer"

    me = await _me(client, new["access_token"])
    assert me.status_code == 200
    assert me.json()["data"]["id"] == REP_ID
    refreshed = await _refresh(client, new["refresh_token"])
    assert refreshed.status_code == 200
    assert set(refreshed.json()["data"]) == set(new)

    assert (await _me(client, old["access_token"])).status_code == 401
    stale = await _refresh(client, old["refresh_token"])
    assert stale.status_code == 401
    assert stale.json()["error"]["code"] == "TOKEN_ERROR"


# --------------------------------------------------------------------------- #
#  is_demo_account                                                             #
# --------------------------------------------------------------------------- #


# AC4: login and /me say true for a demo account (stored in mixed case) and
# false for everyone else.
@pytest.mark.parametrize(
    "email,secret,expected",
    [
        (DEMO_EMAIL, DEMO_SECRET, True),
        (REP_EMAIL, REP_SECRET, False),
        (ADMIN_EMAIL, ADMIN_SECRET, False),
    ],
)
async def test_is_demo_account_on_login_and_me(client, people, email, secret, expected):
    data = await _login(client, email, secret)
    assert data["user"]["is_demo_account"] is expected

    me = await _me(client, data["access_token"])
    assert me.status_code == 200
    assert me.json()["data"]["is_demo_account"] is expected


# AC4: user management returns what it did before -- no is_demo_account.
async def test_user_management_unchanged(client, people):
    admin = await _login(client, ADMIN_EMAIL, ADMIN_SECRET)
    headers = {"Authorization": f"Bearer {admin['access_token']}"}

    listed = await client.get("/api/users/all", headers=headers)
    assert listed.status_code == 200
    expected = {
        "id",
        "name",
        "email",
        "role",
        "avatar_url",
        "language",
        "manager_id",
        "is_active",
        "created_at",
        "updated_at",
    }
    for user in listed.json()["data"]:
        assert set(user) == expected

    updated = await client.put(f"/api/users/{REP_ID}", json={"name": "Rep R"}, headers=headers)
    assert updated.status_code == 200
    assert set(updated.json()["data"]) == expected
