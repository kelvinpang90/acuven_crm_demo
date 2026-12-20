"""Changing one's own password: the business rules (CRM-TASK-126).

docs/change-password.md 3.2, 3.3, the first two items of section 4 and items 2
and 3 of section 10. `auth_service.change_password` checks the rules of the 3.2
table in order and raises on the first that fails; wrong current passwords
share the login count and lock, keyed on the lowercased email. Only Redis is
swapped for an in-memory stand-in; login, /me and refresh are the real ones.

Acceptance criteria referred to below:
AC1 demo account list; AC2 check order and error codes; AC3 shared count and
lock; AC4 conditional write and tokens; AC5 hide_parameters on the engine.
"""

import logging
import re
from pathlib import Path

import pytest
import pytest_asyncio
from redis.exceptions import ConnectionError as RedisConnectionError
from sqlalchemy import event, insert, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.pool import StaticPool

from app.database import Base, engine
from app.demo_accounts import DEMO_ACCOUNT_EMAILS, is_demo_account
from app.models.user import User
from app.services import auth_service
from app.services.auth_service import PasswordChangeError, change_password
from app.utils.security import decode_token, hash_password, password_fingerprint, verify_password

REP_ID = "u-rep"
CASE_ID = "u-case"
DEMO_ID = "u-demo"
REP_EMAIL = "rep@example.com"
# Mixed case as stored; pydantic's EmailStr keeps the local part's case.
CASE_EMAIL = "Rep.Case@example.com"
DEMO_EMAIL = "Ryan@CRM.com"
REP_SECRET = "rep-secret-1"
NEW_SECRET = "rep-secret-2"
OTHER_SECRET = "rep-secret-3"
DEMO_SECRET = "demo-secret-1"

# bcrypt is slow; hash once for the module.
REP_HASH = hash_password(REP_SECRET)
OTHER_HASH = hash_password(OTHER_SECRET)
DEMO_HASH = hash_password(DEMO_SECRET)


class _FakeRedis:
    """In-memory Redis; `fail_on` makes one operation raise, `log` records order."""

    def __init__(self, log: list) -> None:
        self.store: dict[str, str] = {}
        self.fail_on: str | None = None
        self.log = log

    def _touch(self, op: str) -> None:
        self.log.append(f"redis:{op}")
        if op == self.fail_on:
            raise RedisConnectionError("redis down")

    async def exists(self, key: str) -> int:
        self._touch("exists")
        return 1 if key in self.store else 0

    async def incr(self, key: str) -> int:
        self._touch("incr")
        value = int(self.store.get(key, "0")) + 1
        self.store[key] = str(value)
        return value

    async def expire(self, key: str, seconds: int) -> bool:
        self._touch("expire")
        return key in self.store

    async def setex(self, key: str, seconds: int, value: str) -> bool:
        self._touch("setex")
        self.store[key] = value
        return True

    async def delete(self, key: str) -> int:
        self._touch("delete")
        return 1 if self.store.pop(key, None) is not None else 0


@pytest.fixture
def op_log() -> list:
    return []


@pytest.fixture(autouse=True)
def fake_redis(monkeypatch, op_log):
    redis = _FakeRedis(op_log)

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
                    id=CASE_ID, name="Case", email=CASE_EMAIL, password_hash=REP_HASH, role="sales"
                ),
                User(
                    id=DEMO_ID, name="Demo", email=DEMO_EMAIL, password_hash=DEMO_HASH, role="sales"
                ),
            ]
        )
        await session.commit()
    return async_session_maker


async def _change(maker, current: str, new: str, user_id: str = REP_ID) -> dict:
    async with maker() as session:
        user = await session.get(User, user_id)
        return await change_password(user, current, new, session)


async def _refused(maker, current: str, new: str, user_id: str = REP_ID) -> PasswordChangeError:
    with pytest.raises(PasswordChangeError) as info:
        await _change(maker, current, new, user_id)
    return info.value


async def _stored_hash(maker, user_id: str = REP_ID) -> str:
    async with maker() as session:
        user = await session.get(User, user_id)
        return user.password_hash


async def _set_hash(maker, user_id: str, password_hash: str) -> None:
    async with maker() as session:
        await session.execute(
            update(User).where(User.id == user_id).values(password_hash=password_hash)
        )
        await session.commit()


async def _lock(email: str) -> None:
    for _ in range(auth_service.MAX_LOGIN_ATTEMPTS):
        await auth_service.increment_login_attempts(email)


def _attempts(redis: _FakeRedis, email: str) -> int:
    return int(redis.store.get(f"{auth_service.LOGIN_ATTEMPT_PREFIX}{email.lower()}", "0"))


def _locked(redis: _FakeRedis, email: str) -> bool:
    return f"{auth_service.LOGIN_LOCK_PREFIX}{email.lower()}" in redis.store


async def _login(client, email: str, password: str):
    return await client.post("/api/auth/login", json={"email": email, "password": password})


async def _me(client, access_token: str):
    return await client.get("/api/auth/me", headers={"Authorization": f"Bearer {access_token}"})


async def _refresh(client, refresh_token: str):
    return await client.post("/api/auth/refresh", json={"refresh_token": refresh_token})


# --------------------------------------------------------------------------- #
#  Demo accounts                                                               #
# --------------------------------------------------------------------------- #


# AC1: the list is exactly the six emails seed.py creates users with.
def test_demo_list_is_the_seed_users():
    seed = (Path(__file__).resolve().parents[1] / "seed.py").read_text(encoding="utf-8")
    seeded = set(re.findall(r'\bemail="([^"]+)"', seed))
    assert len(seeded) == 6
    assert DEMO_ACCOUNT_EMAILS == seeded


# AC1: the comparison ignores case.
@pytest.mark.parametrize(
    "email,expected",
    [
        ("admin@crm.com", True),
        ("ADMIN@CRM.COM", True),
        ("Sarah@Crm.Com", True),
        ("marcus@CRM.com", True),
        ("rep@example.com", False),
        ("admin@crm.co", False),
        ("xadmin@crm.com", False),
        ("", False),
    ],
)
def test_is_demo_account_ignores_case(email, expected):
    assert is_demo_account(email) is expected


# AC2 + AC3, design example 7: a demo account (stored in mixed case) is refused
# first, whatever else is wrong; the password stays and nothing is counted.
@pytest.mark.parametrize(
    "current,new",
    [
        (DEMO_SECRET, NEW_SECRET),
        ("wrong-secret", NEW_SECRET),
        ("wrong-secret", "short"),
        ("\x00", "\ud800" * 100),
        (DEMO_SECRET, DEMO_SECRET),
    ],
)
async def test_example7_demo_account_refused_uncounted(people, fake_redis, current, new):
    await auth_service.increment_login_attempts(DEMO_EMAIL)

    err = await _refused(people, current, new, DEMO_ID)

    assert err.code == "DEMO_ACCOUNT"
    assert err.remaining is None
    assert await _stored_hash(people, DEMO_ID) == DEMO_HASH
    assert _attempts(fake_redis, DEMO_EMAIL) == 1
    assert not _locked(fake_redis, DEMO_EMAIL)


# AC2: a locked demo account is still DEMO_ACCOUNT (rule 1 before rule 5).
async def test_demo_before_lock(people):
    await _lock(DEMO_EMAIL)
    err = await _refused(people, DEMO_SECRET, NEW_SECRET, DEMO_ID)
    assert err.code == "DEMO_ACCOUNT"


# --------------------------------------------------------------------------- #
#  New password rules 2-4                                                      #
# --------------------------------------------------------------------------- #


# AC2: every bad new password raises PasswordChangeError with its own code,
# nothing else; characters are counted as code points, NUL and lone surrogates
# are PASSWORD_INVALID before the byte length is looked at; none is counted.
@pytest.mark.parametrize(
    "new,code",
    [
        ("", "PASSWORD_TOO_SHORT"),
        ("abcdefg", "PASSWORD_TOO_SHORT"),
        ("汉" * 7, "PASSWORD_TOO_SHORT"),  # 21 bytes, 7 characters
        ("😀" * 7, "PASSWORD_TOO_SHORT"),  # 28 bytes, 14 UTF-16 units, 7 code points
        ("\x00a", "PASSWORD_TOO_SHORT"),
        ("\x00" * 8, "PASSWORD_INVALID"),
        ("abcdefg\x00", "PASSWORD_INVALID"),
        ("\ud800" * 8, "PASSWORD_INVALID"),
        # the two UTF-16 halves of U+1F600 as separate code points: 8 lone
        # surrogates, long enough, but not encodable as UTF-8
        ((chr(0xD83D) + chr(0xDE00)) * 4, "PASSWORD_INVALID"),
        ("\x00" + "汉" * 30, "PASSWORD_INVALID"),  # also over 72 bytes
        ("\ud800" + "a" * 100, "PASSWORD_INVALID"),  # also over 72 bytes
        ("a" * 73, "PASSWORD_TOO_LONG"),
        ("汉" * 25, "PASSWORD_TOO_LONG"),  # 75 bytes
        ("😀" * 19, "PASSWORD_TOO_LONG"),  # 76 bytes
        ("a" * 100_000, "PASSWORD_TOO_LONG"),
    ],
)
async def test_bad_new_password_codes(people, fake_redis, new, code):
    err = await _refused(people, REP_SECRET, new)

    assert err.code == code
    assert err.remaining is None
    assert await _stored_hash(people) == REP_HASH
    assert _attempts(fake_redis, REP_EMAIL) == 0


# AC2 + AC4: the boundaries are accepted -- 8 code points, exactly 72 bytes.
@pytest.mark.parametrize("new", ["汉" * 8, "a" * 72, "😀" * 18])
async def test_boundary_new_passwords_accepted(people, new):
    tokens = await _change(people, REP_SECRET, new)

    stored = await _stored_hash(people)
    assert verify_password(new, stored)
    assert decode_token(tokens["access_token"])["pwd"] == password_fingerprint(stored)


# AC2: new-password rules 2-4 come before the lock (rule 5): a locked account
# with a bad new password gets the new-password code, and nothing is counted.
@pytest.mark.parametrize(
    "new,code",
    [
        ("short", "PASSWORD_TOO_SHORT"),
        ("\x00" * 8, "PASSWORD_INVALID"),
        ("a" * 73, "PASSWORD_TOO_LONG"),
    ],
)
async def test_new_password_rules_before_lock(people, fake_redis, new, code):
    await _lock(REP_EMAIL)
    err = await _refused(people, "wrong-secret", new)
    assert err.code == code
    assert _attempts(fake_redis, REP_EMAIL) == 0


# --------------------------------------------------------------------------- #
#  Lock and current password, rules 5-7                                        #
# --------------------------------------------------------------------------- #


# AC2 + AC3: a locked account is ACCOUNT_LOCKED even with the right current
# password, and the lock check does not count.
@pytest.mark.parametrize("current", [REP_SECRET, "wrong-secret"])
async def test_locked_before_current_password(people, fake_redis, current):
    await _lock(REP_EMAIL)

    err = await _refused(people, current, NEW_SECRET)

    assert err.code == "ACCOUNT_LOCKED"
    assert err.remaining is None
    assert _attempts(fake_redis, REP_EMAIL) == 0
    assert await _stored_hash(people) == REP_HASH


# AC2 + AC3: bad current passwords count as wrong and never reach bcrypt as an
# exception: NUL, lone surrogates, over 4096 characters; 4096 characters
# reaches bcrypt and is simply wrong.
@pytest.mark.parametrize(
    "current",
    [
        "",
        "\x00",
        REP_SECRET + "\x00",
        "\ud800",
        REP_SECRET + "\udfff",
        "x" * 4097,
        REP_SECRET * 400,
        REP_SECRET + "x" * (4096 - len(REP_SECRET)),
    ],
)
async def test_bad_current_password_is_wrong_and_counted(people, fake_redis, current):
    err = await _refused(people, current, NEW_SECRET)

    assert err.code == "WRONG_PASSWORD"
    assert err.remaining == 4
    assert _attempts(fake_redis, REP_EMAIL) == 1
    assert await _stored_hash(people) == REP_HASH


# AC2: the current password is checked before "new equals current": a wrong
# current password typed twice is WRONG_PASSWORD, not PASSWORD_UNCHANGED.
async def test_wrong_before_unchanged(people):
    err = await _refused(people, "wrong-secret", "wrong-secret")
    assert err.code == "WRONG_PASSWORD"


# AC2 + AC3, design example 2: one wrong current password leaves 4; the
# password and existing logins stay.
async def test_example2_wrong_current_password(client, people, fake_redis):
    login = (await _login(client, REP_EMAIL, REP_SECRET)).json()["data"]

    err = await _refused(people, "wrong-secret", NEW_SECRET)

    assert err.code == "WRONG_PASSWORD"
    assert err.remaining == 4
    assert await _stored_hash(people) == REP_HASH
    assert (await _me(client, login["access_token"])).status_code == 200
    assert (await _refresh(client, login["refresh_token"])).status_code == 200


# AC2 + AC3: remaining counts down 4..1, the fifth is ACCOUNT_LOCKED, and the
# lock holds afterwards even with the right password.
async def test_five_wrong_locks(people, fake_redis):
    for remaining in (4, 3, 2, 1):
        err = await _refused(people, "wrong-secret", NEW_SECRET)
        assert (err.code, err.remaining) == ("WRONG_PASSWORD", remaining)

    err = await _refused(people, "wrong-secret", NEW_SECRET)
    assert (err.code, err.remaining) == ("ACCOUNT_LOCKED", None)
    assert _locked(fake_redis, REP_EMAIL)

    err = await _refused(people, REP_SECRET, NEW_SECRET)
    assert err.code == "ACCOUNT_LOCKED"
    assert await _stored_hash(people) == REP_HASH


# AC2 + AC3, design example 5: new equal to current is PASSWORD_UNCHANGED; the
# password and logins stay, and the count is neither cleared nor raised.
async def test_example5_unchanged(client, people, fake_redis):
    login = (await _login(client, REP_EMAIL, REP_SECRET)).json()["data"]
    await auth_service.increment_login_attempts(REP_EMAIL)

    err = await _refused(people, REP_SECRET, REP_SECRET)

    assert err.code == "PASSWORD_UNCHANGED"
    assert await _stored_hash(people) == REP_HASH
    assert _attempts(fake_redis, REP_EMAIL) == 1
    assert (await _me(client, login["access_token"])).status_code == 200


# --------------------------------------------------------------------------- #
#  Shared count with login                                                     #
# --------------------------------------------------------------------------- #


# AC3, design example 3, with the email in different case on each side: three
# wrong logins with the stored spelling plus two wrong changes lock the account;
# login in another spelling and change-password are both refused; an existing
# login keeps working. Redis keys are lowercase.
async def test_example3_shared_count_across_case(client, people, fake_redis):
    login = (await _login(client, CASE_EMAIL, REP_SECRET)).json()["data"]

    for remaining in (4, 3, 2):
        resp = await _login(client, CASE_EMAIL, "wrong-secret")
        assert resp.status_code == 401
        assert resp.json()["error"]["message"] == (
            f"Incorrect password, {remaining} attempt(s) remaining"
        )
    assert fake_redis.store == {"login_attempts:rep.case@example.com": "3"}

    err = await _refused(people, "wrong-secret", NEW_SECRET, CASE_ID)
    assert (err.code, err.remaining) == ("WRONG_PASSWORD", 1)
    err = await _refused(people, "wrong-secret", NEW_SECRET, CASE_ID)
    assert err.code == "ACCOUNT_LOCKED"
    assert set(fake_redis.store) == {"login_lock:rep.case@example.com"}

    for spelling in (CASE_EMAIL, "rep.case@example.com", "REP.CASE@example.com"):
        resp = await _login(client, spelling, REP_SECRET)
        assert resp.status_code == 423
        assert resp.json()["error"]["code"] == "ACCOUNT_LOCKED"

    err = await _refused(people, REP_SECRET, NEW_SECRET, CASE_ID)
    assert err.code == "ACCOUNT_LOCKED"
    assert await _stored_hash(people, CASE_ID) == REP_HASH

    assert (await _me(client, login["access_token"])).status_code == 200


# AC3: the other way round -- a lock set by change-password is seen by login
# typed in another case, and login counts are seen by change-password.
async def test_change_password_lock_seen_by_login(client, people, fake_redis):
    await _login(client, CASE_EMAIL, "wrong-secret")
    err = await _refused(people, "wrong-secret", NEW_SECRET, CASE_ID)
    assert err.remaining == 3

    for _ in range(3):
        await _refused(people, "wrong-secret", NEW_SECRET, CASE_ID)

    resp = await _login(client, "REP.CASE@EXAMPLE.COM", REP_SECRET)
    assert resp.status_code == 423


# AC3: the Redis helpers fold case, so one spelling's count is another's.
async def test_redis_helpers_fold_case(fake_redis):
    await auth_service.increment_login_attempts("A.B@Example.COM")
    assert fake_redis.store == {"login_attempts:a.b@example.com": "1"}

    await auth_service.reset_login_attempts("a.b@example.com")
    assert fake_redis.store == {}

    await _lock("A.B@EXAMPLE.COM")
    assert await auth_service.is_account_locked("a.b@example.com")


# AC3: login's responses are unchanged -- wrong password, the locking attempt,
# a locked account, and success.
async def test_login_responses_unchanged(client, people):
    for remaining in (4, 3, 2, 1):
        resp = await _login(client, REP_EMAIL, "wrong-secret")
        assert resp.status_code == 401
        assert resp.json()["error"] == {
            "code": "AUTH_FAILED",
            "message": f"Incorrect password, {remaining} attempt(s) remaining",
            "fields": None,
        }

    resp = await _login(client, REP_EMAIL, "wrong-secret")
    assert resp.status_code == 423
    assert resp.json()["error"] == {
        "code": "ACCOUNT_LOCKED",
        "message": "Too many failed attempts, account locked for 10 minutes",
        "fields": None,
    }

    resp = await _login(client, REP_EMAIL, REP_SECRET)
    assert resp.status_code == 423
    assert resp.json()["error"]["message"] == "Account locked, please retry in 10 minutes"

    other = await _login(client, CASE_EMAIL, REP_SECRET)
    assert other.status_code == 200
    assert set(other.json()["data"]) == {"user", "access_token", "refresh_token", "token_type"}


# --------------------------------------------------------------------------- #
#  Writing, tokens                                                             #
# --------------------------------------------------------------------------- #


# AC4, design example 1: after the change the old tokens are both refused,
# both new tokens work (/me and refresh), and only the new password logs in.
async def test_example1_change_and_tokens(client, people):
    old = (await _login(client, REP_EMAIL, REP_SECRET)).json()["data"]

    new = await _change(people, REP_SECRET, NEW_SECRET)

    stored = await _stored_hash(people)
    assert verify_password(NEW_SECRET, stored)
    for token in (new["access_token"], new["refresh_token"]):
        assert decode_token(token)["pwd"] == password_fingerprint(stored)

    assert (await _me(client, old["access_token"])).status_code == 401
    refused = await _refresh(client, old["refresh_token"])
    assert refused.status_code == 401
    assert refused.json()["error"]["code"] == "TOKEN_ERROR"

    me = await _me(client, new["access_token"])
    assert me.status_code == 200
    assert me.json()["data"]["id"] == REP_ID
    refreshed = await _refresh(client, new["refresh_token"])
    assert refreshed.status_code == 200
    assert (await _me(client, refreshed.json()["data"]["access_token"])).status_code == 200

    assert (await _login(client, REP_EMAIL, REP_SECRET)).status_code == 401
    assert (await _login(client, REP_EMAIL, NEW_SECRET)).status_code == 200


# AC3 + AC4, design example 4: two earlier mistakes, then a success clears it.
async def test_example4_success_clears_count(people, fake_redis):
    for _ in range(2):
        await _refused(people, "wrong-secret", NEW_SECRET)
    assert _attempts(fake_redis, REP_EMAIL) == 2

    await _change(people, REP_SECRET, NEW_SECRET)

    assert fake_redis.store == {}


# AC4, design example 6: another window writes its password after this one's
# current password was verified and before its update; the conditional update
# matches no row, so PASSWORD_CHANGED_ELSEWHERE and the other password stays.
# A later attempt with the old password is then simply wrong.
async def test_example6_changed_elsewhere(people, monkeypatch):
    reset = auth_service.reset_login_attempts

    async def reset_then_other_window_writes(email: str) -> None:
        await reset(email)
        await _set_hash(people, REP_ID, OTHER_HASH)

    monkeypatch.setattr(auth_service, "reset_login_attempts", reset_then_other_window_writes)

    err = await _refused(people, REP_SECRET, NEW_SECRET)
    assert err.code == "PASSWORD_CHANGED_ELSEWHERE"
    assert await _stored_hash(people) == OTHER_HASH

    monkeypatch.setattr(auth_service, "reset_login_attempts", reset)
    err = await _refused(people, REP_SECRET, NEW_SECRET)
    assert (err.code, err.remaining) == ("WRONG_PASSWORD", 4)
    assert await _stored_hash(people) == OTHER_HASH


# AC4: success is decided by the row count, not the in-memory user -- the
# object still holds the verified hash, yet the database row has moved on.
async def test_in_memory_user_not_trusted(people):
    async with people() as session:
        user = await session.get(User, REP_ID)
        await _set_hash(people, REP_ID, OTHER_HASH)
        assert user.password_hash == REP_HASH

        with pytest.raises(PasswordChangeError) as info:
            await change_password(user, REP_SECRET, NEW_SECRET, session)
    assert info.value.code == "PASSWORD_CHANGED_ELSEWHERE"
    assert await _stored_hash(people) == OTHER_HASH


# AC4: the count is cleared before the write, and Redis is not touched after.
async def test_no_redis_after_write(people, op_log):
    sync_engine = people.kw["bind"].sync_engine

    def record(conn, cursor, statement, parameters, context, executemany):
        if statement.lstrip().upper().startswith("UPDATE"):
            op_log.append("db:update")

    event.listen(sync_engine, "before_cursor_execute", record)
    try:
        await _change(people, REP_SECRET, NEW_SECRET)
    finally:
        event.remove(sync_engine, "before_cursor_execute", record)

    assert op_log.count("db:update") == 1
    write = op_log.index("db:update")
    assert "redis:delete" in op_log[:write]
    assert all(not op.startswith("redis:") for op in op_log[write:])


# AC4: Redis failing anywhere on the way leaves the password unchanged; the
# error propagates as itself.
@pytest.mark.parametrize("op", ["exists", "delete"])
async def test_redis_failure_leaves_password(people, fake_redis, op):
    fake_redis.fail_on = op

    with pytest.raises(RedisConnectionError):
        await _change(people, REP_SECRET, NEW_SECRET)

    assert await _stored_hash(people) == REP_HASH


# AC4: Redis failing while counting a wrong password leaves it unchanged too.
@pytest.mark.parametrize("op", ["incr", "expire"])
async def test_redis_failure_while_counting(people, fake_redis, op):
    fake_redis.fail_on = op

    with pytest.raises(RedisConnectionError):
        await _change(people, "wrong-secret", NEW_SECRET)

    assert await _stored_hash(people) == REP_HASH


# AC4: tokens are signed only after the commit succeeds; a failed commit
# propagates and no tokens are produced.
async def test_tokens_only_after_commit(people, monkeypatch):
    signed = []
    monkeypatch.setattr(auth_service, "generate_tokens", lambda *a, **k: signed.append(1))

    async def failing_commit(self):
        raise RuntimeError("commit failed")

    async with people() as session:
        user = await session.get(User, REP_ID)
        monkeypatch.setattr(AsyncSession, "commit", failing_commit)
        with pytest.raises(RuntimeError):
            await change_password(user, REP_SECRET, NEW_SECRET, session)

    assert signed == []


# AC4: the application's logging writes no password, hash or token, and the
# error raised for a rule carries only its code. Scoped to `app`: the test
# driver (aiosqlite) logs its own statement arguments at DEBUG.
async def test_secrets_not_logged(people, caplog):
    caplog.set_level(logging.DEBUG, logger="app")

    err = await _refused(people, "wrong-secret", NEW_SECRET)
    assert str(err) == "WRONG_PASSWORD"
    tokens = await _change(people, REP_SECRET, NEW_SECRET)
    stored = await _stored_hash(people)

    text = caplog.text
    for secret in (
        "wrong-secret",
        REP_SECRET,
        NEW_SECRET,
        REP_HASH,
        stored,
        tokens["access_token"],
        tokens["refresh_token"],
    ):
        assert secret not in text


# --------------------------------------------------------------------------- #
#  Engine                                                                      #
# --------------------------------------------------------------------------- #


# AC5: the app's engine hides statement parameters; the other settings stay.
def test_engine_hides_parameters():
    assert engine.sync_engine.hide_parameters is True
    assert engine.sync_engine.echo is False
    assert engine.pool.size() == 10


# AC5: with the app engine's setting, a database error's text carries no
# parameter values -- here a password hash in a failed insert.
async def test_engine_setting_keeps_hash_out_of_errors():
    probe = create_async_engine(
        "sqlite+aiosqlite:///:memory:",
        poolclass=StaticPool,
        hide_parameters=engine.sync_engine.hide_parameters,
    )
    try:
        async with probe.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        row = {"id": REP_ID, "name": "Rep", "email": REP_EMAIL, "password_hash": REP_HASH}
        with pytest.raises(IntegrityError) as info:
            async with probe.begin() as conn:
                await conn.execute(insert(User).values(**row))
                await conn.execute(insert(User).values(**row))
    finally:
        await probe.dispose()

    assert REP_HASH not in str(info.value)
    assert REP_EMAIL not in str(info.value)
    assert "hide_parameters" in str(info.value)
