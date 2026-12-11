"""CRM-TASK-112: POST /api/contacts/{id}/workbench-link and the contact detail's
workbench_reply_available (docs/chatbot-workbench.md 5.1, 5.2 and example 12).

AC1 = the endpoint (503 / 403 / 200 with data {"url"} and Cache-Control no-store),
AC2 = identity only from the login and nothing logged, AC3 = the detail field
(and not the list).
"""

import logging
from datetime import datetime

import pytest
from jose import jwt

from app.config import settings
from app.dependencies import get_current_user
from app.main import app
from app.models.contact import Contact
from app.models.message import Message
from app.models.user import User

URL = "https://workbench.example.test:8443"
TENANT = "acuven-demo"
SECRET = "test-only-login-secret"

ADMIN = User(id="admin", name="Admin", email="admin@example.com", password_hash="x", role="admin")
S1 = User(id="s1", name="S1", email="s1@example.com", password_hash="x", role="sales")
S2 = User(id="s2", name="S2", email="s2@example.com", password_hash="x", role="sales")


@pytest.fixture
def configured(monkeypatch):
    monkeypatch.setattr(settings, "workbench_url", URL)
    monkeypatch.setattr(settings, "workbench_tenant", TENANT)
    monkeypatch.setattr(settings, "chatbot_login_secret", SECRET)


@pytest.fixture
def unconfigured(monkeypatch):
    monkeypatch.setattr(settings, "workbench_url", "")
    monkeypatch.setattr(settings, "workbench_tenant", TENANT)
    monkeypatch.setattr(settings, "chatbot_login_secret", SECRET)


def _users():
    return [
        User(id=u.id, name=u.name, email=u.email, password_hash="x", role=u.role)
        for u in (ADMIN, S1, S2)
    ]


def _contact(contact_id="c1", **kwargs):
    values = {"id": contact_id, "name": contact_id.upper(), "phone": "60123456789"}
    values.update({"assigned_to": "s2", "wa_conversation_ref": "501"}, **kwargs)
    return Contact(**values)


def _message(message_id, channel, contact_id="c1"):
    return Message(
        id=message_id,
        contact_id=contact_id,
        channel=channel,
        direction="inbound",
        sender_id="visitor",
        recipient_id="crm",
        body="hello",
        assigned_to="s2",
    )


async def _seed(maker, *rows):
    async with maker() as session:
        session.add_all([*_users(), *rows])
        await session.commit()


async def _request(client, user, method, path, **kwargs):
    app.dependency_overrides[get_current_user] = lambda: user
    try:
        return await client.request(method, path, **kwargs)
    finally:
        app.dependency_overrides.pop(get_current_user, None)


async def _link(client, user, contact_id="c1", **kwargs):
    return await _request(
        client, user, "POST", f"/api/contacts/{contact_id}/workbench-link", **kwargs
    )


def _claims(response):
    url = response.json()["data"]["url"]
    prefix = f"{URL}/workbench/#crm="
    assert url.startswith(prefix)
    return jwt.decode(
        url[len(prefix) :],
        SECRET.encode("utf-8"),
        algorithms=["HS256"],
        audience="acuven-workbench",
        issuer="crm",
    )


# --- POST /api/contacts/{id}/workbench-link ---


async def test_owner_gets_link_with_own_sub_and_conversation(
    client, async_session_maker, configured
):
    """Guards AC1 (200, success envelope, data is exactly {"url"}; sub is the logged-in
    owner, conv is the contact's wa_conversation_ref) -- example 12, S2 on C1."""
    await _seed(async_session_maker, _contact())

    response = await _link(client, S2)

    assert response.status_code == 200
    body = response.json()
    assert body["success"] is True
    assert set(body["data"]) == {"url"}
    claims = _claims(response)
    assert claims["sub"] == "s2"
    assert claims["conv"] == "501"
    assert claims["ten"] == TENANT
    assert claims["exp"] - claims["iat"] == 60


async def test_no_conv_claim_without_conversation_ref(client, async_session_maker, configured):
    """Guards AC1 (a contact without wa_conversation_ref signs a token with no conv)."""
    await _seed(async_session_maker, _contact(wa_conversation_ref=None))

    response = await _link(client, S2)

    assert response.status_code == 200
    assert "conv" not in _claims(response)


async def test_identity_is_not_taken_from_the_request(client, async_session_maker, configured):
    """Guards AC2 (no identity is read from the request: a body or query naming another
    user still signs for the logged-in one)."""
    await _seed(async_session_maker, _contact())

    response = await _request(
        client,
        S2,
        "POST",
        "/api/contacts/c1/workbench-link",
        params={"user_id": "s1", "sub": "s1"},
        json={"user_id": "s1", "sub": "s1"},
    )

    assert response.status_code == 200
    assert _claims(response)["sub"] == "s2"


async def test_admin_may_sign_with_own_sub(client, async_session_maker, configured):
    """Guards AC1 (an admin passes may_access_contact and the token's sub is the admin)."""
    await _seed(async_session_maker, _contact())

    response = await _link(client, ADMIN)

    assert response.status_code == 200
    assert _claims(response)["sub"] == "admin"


async def test_refusals_are_403_not_assigned_and_identical(client, async_session_maker, configured):
    """Guards AC1 (a sales rep without access, a missing and a deleted contact all get
    the same 403 NOT_ASSIGNED, so existence is not revealed) -- example 12, S1 on C1."""
    await _seed(
        async_session_maker,
        _contact(),
        _contact("gone", deleted_at=datetime.utcnow()),
    )

    responses = [
        await _link(client, S1, "c1"),
        await _link(client, S2, "missing"),
        await _link(client, S2, "gone"),
        await _link(client, ADMIN, "missing"),
        await _link(client, ADMIN, "gone"),
    ]

    for response in responses:
        assert response.status_code == 403
        assert response.json()["error"]["code"] == "NOT_ASSIGNED"
        assert response.headers["cache-control"] == "no-store"
    assert len({r.content for r in responses}) == 1


async def test_not_configured_is_503(client, async_session_maker, unconfigured):
    """Guards AC1 (is_configured false answers 503 NOT_CONFIGURED, even for the owner)."""
    await _seed(async_session_maker, _contact())

    response = await _link(client, S2)

    assert response.status_code == 503
    assert response.json()["error"]["code"] == "NOT_CONFIGURED"


@pytest.mark.parametrize("case", ["ok", "forbidden", "not_configured"])
async def test_own_responses_are_no_store(client, async_session_maker, monkeypatch, case):
    """Guards AC1 (the endpoint's own 200, 403 and 503 all carry Cache-Control: no-store)."""
    monkeypatch.setattr(settings, "workbench_url", "" if case == "not_configured" else URL)
    monkeypatch.setattr(settings, "workbench_tenant", TENANT)
    monkeypatch.setattr(settings, "chatbot_login_secret", SECRET)
    await _seed(async_session_maker, _contact())

    response = await _link(client, S1 if case == "forbidden" else S2)

    assert response.status_code == {"ok": 200, "forbidden": 403, "not_configured": 503}[case]
    assert response.headers["cache-control"] == "no-store"


async def test_token_and_url_are_not_logged(client, async_session_maker, configured, caplog):
    """Guards AC2 (neither the token nor the URL is written to the log)."""
    await _seed(async_session_maker, _contact())
    caplog.set_level(logging.DEBUG)

    response = await _link(client, S2)

    url = response.json()["data"]["url"]
    token = url.split("#crm=", 1)[1]
    for record in caplog.records:
        message = record.getMessage()
        assert token not in message
        assert url not in message


# --- workbench_reply_available on GET /api/contacts/{id} ---


async def _detail(client, contact_id="c1"):
    response = await _request(client, S2, "GET", f"/api/contacts/{contact_id}")
    assert response.status_code == 200
    return response.json()["data"]


async def test_detail_false_when_not_configured(client, async_session_maker, unconfigured):
    """Guards AC3 (not configured: false even with a WhatsApp message)."""
    await _seed(async_session_maker, _contact(), _message("m1", "whatsapp"))

    assert (await _detail(client))["workbench_reply_available"] is False


async def test_detail_false_without_messages(client, async_session_maker, configured):
    """Guards AC3 (configured but no WhatsApp message: false)."""
    await _seed(async_session_maker, _contact())

    assert (await _detail(client))["workbench_reply_available"] is False


async def test_detail_false_with_only_email(client, async_session_maker, configured):
    """Guards AC3 (configured, only email messages: false)."""
    await _seed(async_session_maker, _contact(), _message("m1", "email"))

    assert (await _detail(client))["workbench_reply_available"] is False


async def test_detail_true_when_configured_with_whatsapp(client, async_session_maker, configured):
    """Guards AC3 (configured and at least one WhatsApp message: true; another
    contact's WhatsApp message does not count for this one)."""
    await _seed(
        async_session_maker,
        _contact(),
        _contact("c2", wa_conversation_ref=None),
        _message("m1", "email"),
        _message("m2", "whatsapp"),
        _message("m3", "whatsapp", contact_id="c2"),
        _contact("c3", wa_conversation_ref=None),
    )

    assert (await _detail(client))["workbench_reply_available"] is True
    assert (await _detail(client, "c3"))["workbench_reply_available"] is False


async def test_list_does_not_carry_the_field(client, async_session_maker, configured):
    """Guards AC3 (the list endpoint does not return workbench_reply_available)."""
    await _seed(async_session_maker, _contact(), _message("m1", "whatsapp"))

    response = await _request(client, S2, "GET", "/api/contacts")

    assert response.status_code == 200
    rows = response.json()["data"]["data"]
    assert [row["id"] for row in rows] == ["c1"]
    assert "workbench_reply_available" not in rows[0]
