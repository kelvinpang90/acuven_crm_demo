"""User management leaves demo accounts alone (CRM-TASK-128).

docs/change-password.md items 3 and 4 of section 4 and item 5 of section 10:
PUT /api/users/{id} refuses to change a demo account's password, email, role
or active state, PATCH /api/users/{id}/toggle refuses demo accounts outright,
and every check of the update runs before any field is set. The database
session here commits after the route returns, as `database.get_db` does, so a
refusal that left a half-applied change behind would show up in the database.

Acceptance criteria referred to below:
AC1 update refuses the four fields on a demo account (judged by the stored
email), unchanged or null keys are no change, name and manager still change;
AC2 toggle refuses demo accounts before the own-account check, missing is 404;
AC3 checks in order before any assignment, duplicate email and invalid role
answer as before and leave nothing changed, a demo address (any case) on
another account is a duplicate email; AC4 non-demo accounts unchanged.
"""

import pytest
import pytest_asyncio

from app.database import get_db
from app.main import app
from app.models.user import User
from app.services.auth_service import generate_tokens
from app.utils.security import hash_password

ACTOR_ID = "u-actor"
BOSS_ID = "u-boss"
DEMO_ID = "u-demo"
DEMO_LOWER_ID = "u-demo-lower"
REP_ID = "u-rep"
OTHER_ID = "u-other"
# The public demo admin, as in design example 10.
ACTOR_EMAIL = "admin@crm.com"
BOSS_EMAIL = "boss@example.com"
# Stored in mixed case; the demo list compares case-insensitively.
DEMO_EMAIL = "Ryan@crm.com"
DEMO_LOWER_EMAIL = "sarah@crm.com"
REP_EMAIL = "rep@example.com"
OTHER_EMAIL = "other@example.com"

# bcrypt is slow; hash once for the module.
HASH = hash_password("secret-1")

DEMO_REFUSED = {
    "success": False,
    "error": {"code": "DEMO_ACCOUNT", "message": "Demo accounts cannot be changed", "fields": None},
}
EMAIL_TAKEN = {
    "success": False,
    "error": {"code": 400, "message": "Email already exists", "fields": None},
}
INVALID_ROLE = {
    "success": False,
    "error": {"code": 400, "message": "Invalid role", "fields": None},
}


def _user(user_id: str, email: str, role: str = "sales", name: str = "Name") -> User:
    return User(id=user_id, name=name, email=email, password_hash=HASH, role=role)


@pytest_asyncio.fixture
async def committing_db(async_session_maker):
    # Same shape as app.database.get_db: commit after the route returns. The
    # conftest stand-in never commits, so it cannot show a half-applied change.
    async def _get_db():
        async with async_session_maker() as session:
            try:
                yield session
                await session.commit()
            except Exception:
                await session.rollback()
                raise

    app.dependency_overrides[get_db] = _get_db
    return async_session_maker


@pytest_asyncio.fixture
async def people(committing_db):
    async with committing_db() as session:
        session.add_all(
            [
                _user(ACTOR_ID, ACTOR_EMAIL, role="admin", name="Actor"),
                _user(BOSS_ID, BOSS_EMAIL, role="admin", name="Boss"),
                _user(DEMO_ID, DEMO_EMAIL, name="Demo"),
                _user(DEMO_LOWER_ID, DEMO_LOWER_EMAIL, name="Demo Lower"),
                _user(REP_ID, REP_EMAIL, name="Rep"),
                _user(OTHER_ID, OTHER_EMAIL, name="Other"),
            ]
        )
        await session.commit()
    return committing_db


def _headers(user_id: str = ACTOR_ID, email: str = ACTOR_EMAIL) -> dict:
    tokens = generate_tokens(_user(user_id, email, role="admin"))
    return {"Authorization": f"Bearer {tokens['access_token']}"}


async def _put(client, user_id: str, body: dict, headers: dict | None = None):
    return await client.put(f"/api/users/{user_id}", json=body, headers=headers or _headers())


async def _toggle(client, user_id: str, headers: dict | None = None):
    return await client.patch(f"/api/users/{user_id}/toggle", headers=headers or _headers())


async def _stored(maker, user_id: str) -> dict:
    async with maker() as session:
        user = await session.get(User, user_id)
        return {
            "name": user.name,
            "email": user.email,
            "role": user.role,
            "manager_id": user.manager_id,
            "is_active": user.is_active,
            "password_hash": user.password_hash,
        }


# --------------------------------------------------------------------------- #
#  Toggle                                                                      #
# --------------------------------------------------------------------------- #


# AC2, design example 10: the demo admin deactivating another demo account
# (stored in either case) gets 403 DEMO_ACCOUNT; that account stays active.
@pytest.mark.parametrize("user_id", [DEMO_ID, DEMO_LOWER_ID])
async def test_toggle_demo_refused(client, people, user_id):
    before = await _stored(people, user_id)

    resp = await _toggle(client, user_id)

    assert resp.status_code == 403
    assert resp.json() == DEMO_REFUSED
    assert await _stored(people, user_id) == before
    assert before["is_active"] is True


# AC2: a demo admin toggling itself is DEMO_ACCOUNT, not the own-account error.
async def test_toggle_own_demo_account_is_demo_refusal(client, people):
    resp = await _toggle(client, ACTOR_ID)

    assert resp.status_code == 403
    assert resp.json() == DEMO_REFUSED
    assert (await _stored(people, ACTOR_ID))["is_active"] is True


# AC2: a missing user is still 404.
async def test_toggle_missing_is_404(client, people):
    resp = await _toggle(client, "u-missing")

    assert resp.status_code == 404


# AC4: a non-demo account still toggles both ways, and a non-demo admin still
# cannot deactivate itself.
async def test_toggle_non_demo_unchanged(client, people):
    resp = await _toggle(client, REP_ID)
    assert resp.status_code == 200
    assert resp.json()["data"]["is_active"] is False
    assert (await _stored(people, REP_ID))["is_active"] is False

    resp = await _toggle(client, REP_ID)
    assert resp.status_code == 200
    assert (await _stored(people, REP_ID))["is_active"] is True

    resp = await _toggle(client, BOSS_ID, headers=_headers(BOSS_ID, BOSS_EMAIL))
    assert resp.status_code == 400
    assert resp.json()["error"]["message"] == "Cannot deactivate your own account"
    assert (await _stored(people, BOSS_ID))["is_active"] is True


# --------------------------------------------------------------------------- #
#  Update: demo accounts                                                       #
# --------------------------------------------------------------------------- #


# AC1: each of the four fields changed on a demo account (stored in either
# case) is 403 DEMO_ACCOUNT and the whole request is void -- the name sent
# alongside is not written either. A case-only email change is a change.
@pytest.mark.parametrize("user_id", [DEMO_ID, DEMO_LOWER_ID])
@pytest.mark.parametrize(
    "change",
    [
        {"password": "new-secret-1"},
        {"email": "someone@example.com"},
        {"email": "RYAN@crm.com"},
        {"email": "Sarah@crm.com"},
        {"role": "manager"},
        {"is_active": False},
    ],
)
async def test_update_demo_field_refused(client, people, user_id, change):
    before = await _stored(people, user_id)

    resp = await _put(client, user_id, {"name": "Renamed", **change})

    assert resp.status_code == 403
    assert resp.json() == DEMO_REFUSED
    assert await _stored(people, user_id) == before


# AC1: the demo check reads the stored email, not the new one -- moving a demo
# account to an ordinary address is refused.
async def test_update_demo_judged_by_stored_email(client, people):
    before = await _stored(people, DEMO_ID)

    resp = await _put(client, DEMO_ID, {"email": "free@example.com"})

    assert resp.status_code == 403
    assert resp.json() == DEMO_REFUSED
    assert await _stored(people, DEMO_ID) == before


# AC1: the edit form's body -- unchanged email, role and active state, null
# password -- with a new name and manager succeeds on a demo account.
@pytest.mark.parametrize(
    "user_id,email", [(DEMO_ID, DEMO_EMAIL), (DEMO_LOWER_ID, DEMO_LOWER_EMAIL)]
)
async def test_update_demo_name_with_unchanged_fields(client, people, user_id, email):
    before = await _stored(people, user_id)

    resp = await _put(
        client,
        user_id,
        {
            "name": "Renamed",
            "email": email,
            "role": "sales",
            "is_active": True,
            "manager_id": BOSS_ID,
            "password": None,
        },
    )

    assert resp.status_code == 200
    assert resp.json()["data"]["name"] == "Renamed"
    assert await _stored(people, user_id) == {**before, "name": "Renamed", "manager_id": BOSS_ID}


# AC1: keys left out entirely are no change either; only the name is sent.
async def test_update_demo_name_only(client, people):
    before = await _stored(people, DEMO_ID)

    resp = await _put(client, DEMO_ID, {"name": "Renamed"})

    assert resp.status_code == 200
    assert await _stored(people, DEMO_ID) == {**before, "name": "Renamed"}


# AC3: the demo check comes before the role check -- an invalid role on a demo
# account is DEMO_ACCOUNT.
async def test_update_demo_checked_before_role(client, people):
    resp = await _put(client, DEMO_ID, {"role": "boss"})

    assert resp.status_code == 403
    assert resp.json() == DEMO_REFUSED


# --------------------------------------------------------------------------- #
#  Update: checks before assignment                                            #
# --------------------------------------------------------------------------- #


# AC3: a duplicate email answers as before, and the name sent with it is not
# written although the session commits.
async def test_duplicate_email_leaves_nothing(client, people):
    before = await _stored(people, REP_ID)

    resp = await _put(client, REP_ID, {"name": "Renamed", "email": OTHER_EMAIL, "role": "manager"})

    assert resp.status_code == 400
    assert resp.json() == EMAIL_TAKEN
    assert await _stored(people, REP_ID) == before


# AC3: an invalid role answers as before, and the name and new email sent with
# it are not written although the session commits.
async def test_invalid_role_leaves_nothing(client, people):
    before = await _stored(people, REP_ID)

    resp = await _put(
        client, REP_ID, {"name": "Renamed", "email": "fresh@example.com", "role": "boss"}
    )

    assert resp.status_code == 400
    assert resp.json() == INVALID_ROLE
    assert await _stored(people, REP_ID) == before


# AC3: moving another account to a demo address is a duplicate email, in any
# case and whether or not that demo account exists (emma is not in this
# database); nothing is written.
@pytest.mark.parametrize("email", ["RYAN@crm.com", "ryan@crm.com", "Sarah@CRM.com", "emma@crm.com"])
async def test_demo_address_on_other_account_is_duplicate(client, people, email):
    before = await _stored(people, REP_ID)

    resp = await _put(client, REP_ID, {"name": "Renamed", "email": email})

    assert resp.status_code == 400
    assert resp.json() == EMAIL_TAKEN
    assert await _stored(people, REP_ID) == before


# --------------------------------------------------------------------------- #
#  Update: non-demo accounts                                                   #
# --------------------------------------------------------------------------- #


# AC4: a non-demo account still takes every field in one request.
async def test_update_non_demo_all_fields(client, people):
    resp = await _put(
        client,
        REP_ID,
        {
            "name": "Renamed",
            "email": "fresh@example.com",
            "role": "manager",
            "manager_id": BOSS_ID,
            "is_active": False,
            "password": "new-secret-1",
        },
    )

    assert resp.status_code == 200
    after = await _stored(people, REP_ID)
    assert after["password_hash"] != HASH
    assert {k: v for k, v in after.items() if k != "password_hash"} == {
        "name": "Renamed",
        "email": "fresh@example.com",
        "role": "manager",
        "manager_id": BOSS_ID,
        "is_active": False,
    }


# AC4: a non-demo account keeping its own email is not a duplicate.
async def test_update_non_demo_same_email(client, people):
    resp = await _put(client, REP_ID, {"name": "Renamed", "email": REP_EMAIL})

    assert resp.status_code == 200
    assert (await _stored(people, REP_ID))["name"] == "Renamed"


# AC4: a missing user is still 404 on update.
async def test_update_missing_is_404(client, people):
    resp = await _put(client, "u-missing", {"name": "Renamed"})

    assert resp.status_code == 404


# AC4: user management still needs an admin.
async def test_non_admin_still_forbidden(client, people):
    sales = generate_tokens(_user(REP_ID, REP_EMAIL))
    headers = {"Authorization": f"Bearer {sales['access_token']}"}

    put = await _put(client, OTHER_ID, {"name": "Renamed"}, headers=headers)
    toggle = await _toggle(client, OTHER_ID, headers=headers)

    assert put.status_code == 403
    assert toggle.status_code == 403
    assert (await _stored(people, OTHER_ID))["name"] == "Other"
