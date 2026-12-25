"""CRM-TASK-013 business-rule tests for CRM -> chatbot agent replies."""

import asyncio
import hashlib
import hmac
import json
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest
from sqlalchemy import select, update

from app.config import settings
from app.models.contact import Contact
from app.models.message import Message
from app.models.user import User
from app.services import chatbot_send_service
from app.services.chatbot_send_service import (
    CLAIMED,
    IN_PROGRESS,
    NO_PHONE,
    NOT_CONFIGURED,
    NOT_FOUND,
    RETRY_EXPIRED,
    SEND_FAILED,
    SENT,
    UNCONFIRMED,
    WINDOW_CLOSED,
    retry_agent_reply,
    send_agent_reply,
)

T0 = datetime(2026, 10, 13, 8, 0, 0)
PHONE = "60123456789"


def _contact(**kwargs):
    kwargs.setdefault("phone", PHONE)
    kwargs.setdefault("assigned_to", "owner")
    return Contact(id="c1", name="Visitor", **kwargs)


def _inbound(created_at=T0, *, channel="whatsapp"):
    return Message(
        id="inbound-1",
        contact_id="c1",
        channel=channel,
        direction="inbound",
        sender_id=PHONE,
        recipient_id="ai_chatbot_demo",
        body="hello",
        is_read=True,
        created_at=created_at,
    )


async def _seed(maker, *rows):
    async with maker() as session:
        session.add_all(rows)
        await session.commit()


async def _outbound(maker):
    async with maker() as session:
        result = await session.execute(
            select(Message).where(Message.direction == "outbound").order_by(Message.id)
        )
        return result.scalars().all()


def _response(status, payload=None):
    response = MagicMock(status_code=status)
    response.json.return_value = payload if payload is not None else {}
    return response


def _stub_http(monkeypatch, post):
    client = MagicMock()
    client.return_value.__aenter__.return_value.post = post
    monkeypatch.setattr(
        chatbot_send_service,
        "httpx",
        SimpleNamespace(
            AsyncClient=client,
            Timeout=httpx.Timeout,
            HTTPError=httpx.HTTPError,
            ConnectError=httpx.ConnectError,
            ConnectTimeout=httpx.ConnectTimeout,
            PoolTimeout=httpx.PoolTimeout,
        ),
    )
    return client


def _configured(monkeypatch):
    monkeypatch.setattr(settings, "chatbot_send_url", "http://chatbot.internal:8000")
    monkeypatch.setattr(settings, "chatbot_send_secret", "shared-send-secret")


def _post_for(outcome):
    """Return a stub that preserves response objects rather than calling them."""
    if isinstance(outcome, BaseException):
        return AsyncMock(side_effect=outcome)
    return AsyncMock(return_value=outcome)


async def _send(maker, **kwargs):
    async with maker() as session:
        result = await send_agent_reply(
            session,
            contact_id=kwargs.pop("contact_id", "c1"),
            text="reply",
            agent_id="u1",
            agent_name="Agent One",
            now=kwargs.pop("now", T0 + timedelta(hours=1)),
            **kwargs,
        )
    return result


@pytest.mark.parametrize(
    ("rows", "contact_id", "now", "url", "secret", "expected", "window"),
    [
        ([], "missing", T0, "url", "secret", NOT_FOUND, None),
        ([_contact(deleted_at=T0)], "c1", T0, "url", "secret", NOT_FOUND, None),
        ([_contact(phone="bad")], "c1", T0, "url", "secret", NO_PHONE, None),
        ([_contact()], "c1", T0, "url", "secret", WINDOW_CLOSED, None),
        (
            [_contact(), _inbound(T0)],
            "c1",
            T0 + timedelta(hours=24),
            "url",
            "secret",
            WINDOW_CLOSED,
            T0 + timedelta(hours=24),
        ),
        (
            [_contact(), _inbound()],
            "c1",
            T0 + timedelta(hours=1),
            "",
            "secret",
            NOT_CONFIGURED,
            None,
        ),
        ([_contact(), _inbound()], "c1", T0 + timedelta(hours=1), "url", "", NOT_CONFIGURED, None),
    ],
)
async def test_pre_send_validation_does_not_persist_or_call(
    async_session_maker, monkeypatch, rows, contact_id, now, url, secret, expected, window
):
    """Guards AC2: validation failures stop before storage and HTTP (design §11 example 5 for the closed window)."""
    await _seed(async_session_maker, *rows)
    monkeypatch.setattr(settings, "chatbot_send_url", url)
    monkeypatch.setattr(settings, "chatbot_send_secret", secret)
    post = AsyncMock()
    client = _stub_http(monkeypatch, post)

    result = await _send(async_session_maker, contact_id=contact_id, now=now)

    assert result.category == expected
    assert result.window_until == window
    assert await _outbound(async_session_maker) == []
    client.assert_not_called()
    post.assert_not_awaited()


async def test_non_whatsapp_inbound_does_not_open_reply_window(async_session_maker, monkeypatch):
    """Guards AC2: only WhatsApp inbound messages can open the reply window."""
    await _seed(async_session_maker, _contact(), _inbound(channel="email"))
    _configured(monkeypatch)
    post = AsyncMock()
    client = _stub_http(monkeypatch, post)

    result = await _send(async_session_maker)

    assert result.category == WINDOW_CLOSED
    assert result.window_until is None
    assert await _outbound(async_session_maker) == []
    client.assert_not_called()


async def test_sent_commits_before_call_signs_raw_body_and_writes_message(
    async_session_maker, monkeypatch
):
    """Guards AC1, AC3 and AC5: design §11 example 1 signs, persists, confirms, and writes newer handover data."""
    await _seed(async_session_maker, _contact(whatsapp_bsuid="MY.visitor"), _inbound())
    _configured(monkeypatch)

    async def post(url, *, content, headers):
        assert len(await _outbound(async_session_maker)) == 1
        body = json.loads(content)
        assert url == "http://chatbot.internal:8000/internal/crm/send"
        assert body["visitor"] == {"phone": PHONE, "bsuid": "MY.visitor"}
        assert body["agent"] == {"id": "u1", "name": "Agent One"}
        assert body["text"] == "reply"
        expected = hmac.new(
            b"shared-send-secret",
            headers["X-Acuven-Timestamp"].encode() + b"." + content,
            hashlib.sha256,
        ).hexdigest()
        assert headers["X-Acuven-Signature"] == "sha256=" + expected
        return _response(
            200,
            {
                "result": "sent",
                "wa_message_id": "wamid.1",
                "handover": {
                    "active": True,
                    "expires_at": (T0 + timedelta(hours=25))
                    .replace(tzinfo=timezone.utc)
                    .isoformat(),
                    "occurred_at": (T0 + timedelta(minutes=2))
                    .replace(tzinfo=timezone.utc)
                    .isoformat(),
                },
            },
        )

    _stub_http(monkeypatch, AsyncMock(side_effect=post))
    result = await _send(async_session_maker)

    assert result.category == SENT
    assert result.message.external_id == "wamid.1"
    assert result.message.delivery_status == "sent"
    assert result.message.sender_id == "ai_chatbot_demo"
    assert result.message.recipient_id == PHONE
    assert result.message.author_kind == "agent"
    assert result.message.sent_by == "u1"
    assert result.message.assigned_to == "owner"
    assert result.message.is_read is True
    async with async_session_maker() as session:
        contact = (await session.execute(select(Contact).where(Contact.id == "c1"))).scalar_one()
    assert contact.wa_handover_active is True
    assert contact.wa_handover_expires_at == T0 + timedelta(hours=25)
    assert contact.wa_handover_updated_at == T0 + timedelta(minutes=2)


@pytest.mark.parametrize(
    "failure",
    [
        _response(502, {"result": "rejected", "error_code": "131026", "error_title": "Rejected"}),
        _response(401),
        _response(422),
        _response(503),
        httpx.ConnectError("no route"),
        httpx.ConnectTimeout("not connected"),
        httpx.PoolTimeout("no connection"),
    ],
)
async def test_explicit_failure_deletes_unconfirmed_row(async_session_maker, monkeypatch, failure):
    """Guards AC4 and design §11 example 2: explicit failures delete the persisted unconfirmed row."""
    await _seed(async_session_maker, _contact(), _inbound())
    _configured(monkeypatch)
    _stub_http(monkeypatch, _post_for(failure))

    result = await _send(async_session_maker)

    assert result.category == SEND_FAILED
    assert await _outbound(async_session_maker) == []
    if getattr(failure, "status_code", None) == 502:
        assert result.error_code == "131026"
        assert result.error_title == "Rejected"


@pytest.mark.parametrize(
    "response_or_error",
    [
        _response(409, {"result": "in_progress"}),
        _response(504, {"result": "unknown"}),
        _response(500),
        _response(200, {"result": "sent"}),
        _response(200, {"result": "failed", "wa_message_id": "wamid.wrong-result"}),
        httpx.ReadTimeout("reply unknown"),
        httpx.WriteTimeout("write unknown"),
        httpx.ReadError("connection dropped"),
    ],
)
async def test_unknown_result_keeps_unconfirmed_row(
    async_session_maker, monkeypatch, response_or_error
):
    """Guards AC4 and design §11 example 3 immediate state: unknown outcomes retain an unconfirmed row."""
    await _seed(async_session_maker, _contact(), _inbound())
    _configured(monkeypatch)
    _stub_http(monkeypatch, _post_for(response_or_error))

    result = await _send(async_session_maker)

    assert result.category == UNCONFIRMED
    assert result.message.external_id is None
    assert result.message.delivery_status is None
    assert len(await _outbound(async_session_maker)) == 1


async def test_total_deadline_keeps_unconfirmed_row(async_session_maker, monkeypatch):
    """Guards AC1 and AC4: the design §11 example 3 thirty-second deadline leaves the row unconfirmed."""
    await _seed(async_session_maker, _contact(), _inbound())
    _configured(monkeypatch)

    class TotalDeadline:
        async def __aenter__(self):
            raise asyncio.TimeoutError

        async def __aexit__(self, exc_type, exc, traceback):
            return False

    monkeypatch.setattr(chatbot_send_service.asyncio, "timeout", lambda seconds: TotalDeadline())
    client = _stub_http(monkeypatch, AsyncMock())

    result = await _send(async_session_maker)

    assert result.category == UNCONFIRMED
    assert len(await _outbound(async_session_maker)) == 1
    client.assert_not_called()


async def test_conditional_updates_do_not_downgrade_delivery_and_response_handover_is_strict(
    async_session_maker, monkeypatch
):
    """Guards AC5 and design §11 example 7: callback delivery wins and same-second response handover loses."""
    await _seed(
        async_session_maker,
        _contact(
            wa_handover_active=False,
            wa_handover_updated_at=T0 + timedelta(minutes=2),
        ),
        _inbound(),
    )
    _configured(monkeypatch)

    async def post(*args, **kwargs):
        request_id = json.loads(kwargs["content"])["request_id"]
        async with async_session_maker() as session:
            await session.execute(
                update(Message)
                .where(Message.id == request_id)
                .values(external_id="wamid.callback", delivery_status="delivered")
            )
            await session.commit()
        return _response(
            200,
            {
                "result": "sent",
                "wa_message_id": "wamid.response",
                "handover": {
                    "active": True,
                    "expires_at": (T0 + timedelta(hours=25))
                    .replace(tzinfo=timezone.utc)
                    .isoformat(),
                    "occurred_at": (T0 + timedelta(minutes=2))
                    .replace(tzinfo=timezone.utc)
                    .isoformat(),
                },
            },
        )

    _stub_http(monkeypatch, AsyncMock(side_effect=post))
    result = await _send(async_session_maker)

    assert result.category == SENT
    assert result.message.external_id == "wamid.callback"
    assert result.message.delivery_status == "delivered"
    async with async_session_maker() as session:
        contact = (await session.execute(select(Contact).where(Contact.id == "c1"))).scalar_one()
    assert contact.wa_handover_active is False
    assert contact.wa_handover_updated_at == T0 + timedelta(minutes=2)


# --- Retrying template messages (CRM-TASK-097 AC5) ------------------------------
# Moved from tests/test_chatbot_template_service.py by CRM-TASK-116, which deletes the
# template service; the retry branch stays in chatbot_send_service until CRM-TASK-118.
# Names follow docs/chatbot-phase3.md section 12: contact C1 (owner sales S1 "Mei",
# manager M1), now 10:00. chatbot is stubbed at the HTTP client; every request's
# signature is recomputed here. These fixtures do not reference the template service.

NOW = datetime(2026, 11, 1, 10, 0)
BSUID = "MY.visitor"
BASE_URL = "http://chatbot.internal:8000"
SECRET = "shared-send-secret"
S1 = "s1"
M1 = "m1"
SEND_TEMPLATE_PATH = "/internal/crm/send-template"


def _retry_contact(**kwargs):
    values = {
        "id": "c1",
        "name": "Mei",
        "phone": PHONE,
        "whatsapp_bsuid": BSUID,
        "assigned_to": S1,
    }
    values.update(kwargs)
    return Contact(**values)


def _retry_inbound(
    created_at=NOW - timedelta(days=2), *, message_id="inbound-1", channel="whatsapp"
):
    return Message(
        id=message_id,
        contact_id="c1",
        channel=channel,
        direction="inbound",
        sender_id=PHONE,
        recipient_id="ai_chatbot_demo",
        body="hello",
        is_read=True,
        created_at=created_at,
    )


def _template_message(**kwargs):
    values = {
        "id": "msg1",
        "contact_id": "c1",
        "channel": "whatsapp",
        "direction": "outbound",
        "sender_id": "ai_chatbot_demo",
        "recipient_id": PHONE,
        "body": "Hi Mei, Acuven would like to follow up. Mei, reply any time.",
        "is_read": True,
        "author_kind": "agent",
        "sent_by": S1,
        "template_name": "crm_followup",
        "template_language": "en",
        "template_params": ["Mei", "Acuven"],
        "created_at": NOW - timedelta(minutes=30),
    }
    values.update(kwargs)
    return Message(**values)


def _user(user_id, name):
    return User(
        id=user_id, name=name, email=f"{user_id}@example.com", password_hash="x", role="sales"
    )


async def _stored_claim(maker):
    async with maker() as session:
        contact = await session.get(Contact, "c1")
        return contact.reply_claimed_by, contact.reply_claimed_until


def _retry_configured(monkeypatch):
    monkeypatch.setattr(settings, "chatbot_send_url", BASE_URL + "/")
    monkeypatch.setattr(settings, "chatbot_send_secret", SECRET)


def _sent(wa_message_id="wamid.T1", **extra):
    return _response(200, {"result": "sent", "wa_message_id": wa_message_id, **extra})


def _chatbot(monkeypatch, *, send=None):
    """Stub chatbot's send paths. ``send`` is a response or an exception to raise.
    Returns the recorded calls as (path, parsed body, raw body).

    The service swallows any Exception from the client, so problems found here
    use pytest.fail, whose exception is not an Exception subclass."""
    calls = []

    async def post(url, *, content, headers):
        expected = hmac.new(
            SECRET.encode(),
            headers["X-Acuven-Timestamp"].encode() + b"." + content,
            hashlib.sha256,
        ).hexdigest()
        if headers["X-Acuven-Signature"] != "sha256=" + expected:
            pytest.fail("chatbot request signature does not match")
        if not url.startswith(BASE_URL + "/internal/"):
            pytest.fail(f"unexpected chatbot url {url}")
        path = url[len(BASE_URL) :]
        calls.append((path, json.loads(content), content))
        if send is None:
            pytest.fail(f"unexpected chatbot call to {path}")
        if isinstance(send, BaseException):
            raise send
        return send

    _stub_http(monkeypatch, post)
    return calls


def _paths(calls):
    return [path for path, _, _ in calls]


async def _retry(maker, *, requester_id=S1, now=NOW):
    async with maker() as session:
        return await retry_agent_reply(
            session, message_id="msg1", requester_id=requester_id, now=now
        )


async def test_template_retry_with_the_window_closed_calls_send_template(
    async_session_maker, monkeypatch
):
    """Guards CRM-TASK-097 AC5 (a template message's retry skips the window, eligibility,
    rate and whitelist checks and calls send-template with the same request_id, the
    stored name, language and params, the stored recipient and the original sender)."""
    await _seed(
        async_session_maker,
        _user(S1, "Mei"),
        _retry_contact(),
        _retry_inbound(NOW - timedelta(days=2)),
        _template_message(recipient_id="60111111111", template_params=["Mei", "Acuven Sdn"]),
    )
    _retry_configured(monkeypatch)
    calls = _chatbot(monkeypatch, send=_sent(body="chatbot rendered text"))

    result = await _retry(async_session_maker, requester_id=M1)

    assert result.category == SENT
    assert _paths(calls) == [SEND_TEMPLATE_PATH]
    assert calls[0][1] == {
        "request_id": "msg1",
        "visitor": {"phone": "60111111111", "bsuid": BSUID},
        "template": {"name": "crm_followup", "language": "en", "params": ["Mei", "Acuven Sdn"]},
        "agent": {"id": S1, "name": "Mei"},
    }
    async with async_session_maker() as session:
        stored = await session.get(Message, "msg1")
    assert (stored.external_id, stored.delivery_status) == ("wamid.T1", "sent")
    assert stored.body == _template_message().body
    assert await _stored_claim(async_session_maker) == (M1, NOW + timedelta(minutes=15))


@pytest.mark.parametrize(
    ("outcome", "expected"),
    [(_response(502, {"result": "rejected"}), SEND_FAILED), (_response(500), UNCONFIRMED)],
    ids=["explicit-failure", "unknown"],
)
async def test_template_retry_keeps_the_row_whatever_the_outcome(
    async_session_maker, monkeypatch, outcome, expected
):
    """Guards CRM-TASK-097 AC5 (after the call a template retry is handled like a text
    retry: the row is kept)."""
    await _seed(async_session_maker, _retry_contact(), _retry_inbound(), _template_message())
    _retry_configured(monkeypatch)
    _chatbot(monkeypatch, send=outcome)

    result = await _retry(async_session_maker)

    assert result.category == expected
    assert [message.id for message in await _outbound(async_session_maker)] == ["msg1"]


@pytest.mark.parametrize(
    ("message_kwargs", "contact_kwargs", "configured", "expected"),
    [
        ({"external_id": "wamid.done"}, {}, True, SENT),
        ({"created_at": NOW - timedelta(seconds=10)}, {}, True, IN_PROGRESS),
        ({"created_at": NOW - timedelta(hours=24)}, {}, True, RETRY_EXPIRED),
        ({}, {"deleted_at": NOW}, True, NOT_FOUND),
        (
            {},
            {"reply_claimed_by": M1, "reply_claimed_until": NOW + timedelta(minutes=5)},
            True,
            CLAIMED,
        ),
        ({}, {}, False, NOT_CONFIGURED),
    ],
    ids=["confirmed", "in-progress", "expired", "deleted", "claimed", "not-configured"],
)
async def test_template_retry_keeps_the_other_retry_checks(
    async_session_maker, monkeypatch, message_kwargs, contact_kwargs, configured, expected
):
    """Guards CRM-TASK-097 AC5 (confirmed, IN_PROGRESS, RETRY_EXPIRED, NOT_FOUND, claim
    and settings checks still apply to a template retry and none of them calls chatbot)."""
    await _seed(
        async_session_maker,
        _retry_contact(**contact_kwargs),
        _retry_inbound(),
        _template_message(**message_kwargs),
    )
    if configured:
        _retry_configured(monkeypatch)
    else:
        monkeypatch.setattr(settings, "chatbot_send_url", "")
    calls = _chatbot(monkeypatch)

    assert (await _retry(async_session_maker)).category == expected
    assert calls == []


async def test_text_retry_still_calls_the_text_send(async_session_maker, monkeypatch):
    """Guards CRM-TASK-097 AC5 (a text message's retry is unchanged: it still goes to
    /internal/crm/send with its text)."""
    await _seed(
        async_session_maker,
        _user(S1, "Mei"),
        _retry_contact(),
        _retry_inbound(NOW - timedelta(hours=1)),
        _template_message(
            body="plain reply", template_name=None, template_language=None, template_params=None
        ),
    )
    _retry_configured(monkeypatch)
    calls = _chatbot(monkeypatch, send=_sent())

    assert (await _retry(async_session_maker)).category == SENT
    assert _paths(calls) == ["/internal/crm/send"]
    assert calls[0][1] == {
        "request_id": "msg1",
        "visitor": {"phone": PHONE, "bsuid": BSUID},
        "text": "plain reply",
        "agent": {"id": S1, "name": "Mei"},
    }
