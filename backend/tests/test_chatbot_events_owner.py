"""POST /internal/chatbot/events answers with the visitor's owner
(docs/chatbot-workbench.md 4.5, section 17 item 8).

Each test names the acceptance criterion of CRM-TASK-110 it guards:
AC1 chatbot_event_service.response_owner finds the contact like the events do
(only finding) and fills in an empty owner_set_at without a notification, AC2
message events stored or duplicate and every handover_changed with a contact
carry owner_ref and owner_set_at (UTC, three millisecond digits, Z), AC3 every
other answer has only result. The request helpers are the phase 1 ones.
"""

import re
from datetime import datetime
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import func, select

from app.config import settings
from app.models.chatbot_owner_outbox import ChatbotOwnerOutbox
from app.models.contact import Contact
from app.models.message import Message
from app.models.user import User
from app.routers import internal_chatbot
from app.services import chatbot_event_service, owner_service
from tests.test_chatbot_events_api import (
    BSUID,
    OTHER_PHONE,
    PHONE,
    _configured,  # noqa: F401 (autouse fixture: signing key and clock)
    _encode,
    _post,
    _sign,
    _valid,
)

T0 = datetime(2026, 12, 10, 8, 0, 0, 123000)
T1 = datetime(2026, 12, 10, 9, 30, 0, 456000)
NOW = datetime(2026, 12, 11, 2, 3, 4, 567000)
MESSAGE_EVENTS = ["customer_message", "ai_reply", "console_reply", "workbench_reply", "phone_reply"]
_FORMAT = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}Z")


@pytest.fixture
def send_configured(monkeypatch):
    """Owner notifications would be written if anything asked for one."""
    monkeypatch.setattr(settings, "chatbot_send_url", "http://chatbot:8000")
    monkeypatch.setattr(settings, "chatbot_send_secret", "send-secret")


@pytest.fixture
def frozen_now(monkeypatch):
    monkeypatch.setattr(owner_service, "_now_ms", lambda: NOW)
    return NOW


def _user(user_id: str) -> User:
    return User(
        id=user_id, name=user_id, email=f"{user_id}@example.com", password_hash="x", role="sales"
    )


def _person(contact_id: str, **fields) -> Contact:
    values = dict(id=contact_id, name=contact_id, phone=PHONE, assigned_to="u-s1", owner_set_at=T0)
    values.update(fields)
    return Contact(**values)


async def _seed(maker, *contacts: Contact) -> None:
    async with maker() as session:
        session.add_all([_user("u-s1"), _user("u-s2"), _user("u-s3")])
        session.add_all(contacts)
        await session.commit()


async def _contact(maker, contact_id: str) -> Contact:
    async with maker() as session:
        query = select(Contact).where(Contact.id == contact_id)
        return (await session.execute(query)).scalar_one()


async def _outbox_count(maker) -> int:
    async with maker() as session:
        return (await session.execute(select(func.count(ChatbotOwnerOutbox.id)))).scalar()


def _z(value: datetime) -> str:
    """The expected wire form, written independently of the endpoint's helper."""
    return value.strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


def _message_event(event_type: str, **changes) -> dict:
    if event_type in ("customer_message", "ai_reply", "console_reply"):
        return _valid(event_type, **changes)
    body = _valid("console_reply", type=event_type, **changes)
    body["message"] = {"wa_message_id": f"wamid.{event_type}", "body": "Hi from CRM"}
    return body


async def _assert_owner_of(maker, resp, contact_id: str) -> None:
    """The answer carries the contact's owner and time as they are in the database."""
    contact = await _contact(maker, contact_id)
    assert resp.json()["owner_ref"] == contact.assigned_to
    assert resp.json()["owner_set_at"] == _z(contact.owner_set_at)


# --- AC2: message events, stored and duplicate ---


@pytest.mark.parametrize("event_type", MESSAGE_EVENTS)
async def test_message_event_stored_and_duplicate_carry_the_owner(
    client, async_session_maker, event_type
):
    """AC2: each of the five message events answers stored, then duplicate on a repeat,
    both with the contact's owner_ref and owner_set_at as stored; a time that is set
    is not moved by answering."""
    await _seed(async_session_maker, _person("c1"))
    first = await _post(client, _message_event(event_type))
    assert first.status_code == 200
    assert set(first.json()) == {"result", "owner_ref", "owner_set_at"}
    assert first.json()["result"] == "stored"
    assert first.json()["owner_ref"] == "u-s1"
    assert first.json()["owner_set_at"] == _z(T0)
    await _assert_owner_of(async_session_maker, first, "c1")

    again = await _post(client, _message_event(event_type))
    assert again.status_code == 200
    assert again.json() == {"result": "duplicate", "owner_ref": "u-s1", "owner_set_at": _z(T0)}
    assert (await _contact(async_session_maker, "c1")).owner_set_at == T0


async def test_new_contact_answers_with_its_routed_owner(client, async_session_maker):
    """AC2: a message from a new visitor creates the contact; the answer carries the owner
    and time the new contact was given."""
    resp = await _post(client, _valid("customer_message", visitor={"phone": PHONE, "bsuid": None}))
    assert resp.json()["result"] == "stored"
    async with async_session_maker() as session:
        contact = (await session.execute(select(Contact))).scalar_one()
    await _assert_owner_of(async_session_maker, resp, contact.id)


async def test_bsuid_only_visitor_is_found_by_bsuid(client, async_session_maker):
    """AC1 + AC2: a visitor with only a BSUID is found by the BSUID."""
    await _seed(async_session_maker, _person("c1", phone=None, whatsapp_bsuid=BSUID))
    visitor = {"phone": None, "bsuid": BSUID}
    resp = await _post(client, _valid("handover_changed", visitor=visitor))
    assert resp.json() == {"result": "stored", "owner_ref": "u-s1", "owner_set_at": _z(T0)}


# --- AC2: handover_changed ---


async def test_handover_changed_stored_carries_the_owner(client, async_session_maker):
    """AC2: handover_changed applied -> stored with the owner."""
    await _seed(async_session_maker, _person("c1", assigned_to="u-s2", owner_set_at=T1))
    resp = await _post(client, _valid("handover_changed"))
    assert resp.json() == {"result": "stored", "owner_ref": "u-s2", "owner_set_at": _z(T1)}
    await _assert_owner_of(async_session_maker, resp, "c1")


async def test_older_handover_changed_is_ignored_but_carries_the_owner(client, async_session_maker):
    """AC2: handover_changed older than the stored state is ignored, and still carries
    the contact's owner (4.5 "含因为更旧被忽略的")."""
    newer = datetime(2026, 10, 12, 9, 0)
    await _seed(async_session_maker, _person("c1", wa_handover_updated_at=newer))
    resp = await _post(client, _valid("handover_changed"))
    assert resp.json() == {"result": "ignored", "owner_ref": "u-s1", "owner_set_at": _z(T0)}
    assert (await _contact(async_session_maker, "c1")).wa_handover_updated_at == newer


async def test_handover_changed_without_contact_has_only_result(client, async_session_maker):
    """AC3: handover_changed for a visitor with no live contact -> only result."""
    await _seed(
        async_session_maker,
        _person("c1"),
        _person("gone", phone=OTHER_PHONE, deleted_at=datetime(2026, 12, 1)),
    )
    visitor = {"phone": OTHER_PHONE, "bsuid": None}
    resp = await _post(client, _valid("handover_changed", visitor=visitor))
    assert resp.status_code == 200
    assert resp.json() == {"result": "ignored"}


# --- AC1: an empty time is filled in, without a notification ---


@pytest.mark.parametrize("event_type", ["customer_message", "handover_changed"])
async def test_empty_owner_set_at_is_filled_in_without_notification(
    client, async_session_maker, send_configured, frozen_now, event_type
):
    """AC1 + AC2: a contact whose owner_set_at is empty gets one in the same transaction
    (owner unchanged), the answer carries it, and no outbox row is written."""
    await _seed(async_session_maker, _person("c1", owner_set_at=None))
    resp = await _post(client, _valid(event_type))
    assert resp.json()["result"] == "stored"
    assert resp.json()["owner_ref"] == "u-s1"
    assert resp.json()["owner_set_at"] == _z(NOW)
    contact = await _contact(async_session_maker, "c1")
    assert contact.owner_set_at == NOW
    assert contact.assigned_to == "u-s1"
    assert await _outbox_count(async_session_maker) == 0


async def test_response_owner_finds_only_and_fills_in(async_session_maker, frozen_now):
    """AC1: the service function finds without creating, returns None for an unknown
    visitor, and returns the owner and the filled-in time otherwise."""
    await _seed(async_session_maker, _person("c1", assigned_to=None, owner_set_at=None))
    async with async_session_maker() as session:
        assert await chatbot_event_service.response_owner(session, OTHER_PHONE, None) is None
        assert await chatbot_event_service.response_owner(session, None, "MY.nobody") is None
        found = await chatbot_event_service.response_owner(session, "+60 12-345 6789", None)
        assert found == (None, NOW)
        await session.commit()
    async with async_session_maker() as session:
        assert (await session.execute(select(func.count(Contact.id)))).scalar() == 1


# --- AC2: the time format ---


@pytest.mark.parametrize(
    "stored,wire",
    [
        (datetime(2026, 12, 10, 8, 0, 0), "2026-12-10T08:00:00.000Z"),
        (datetime(2026, 12, 10, 8, 0, 0, 7000), "2026-12-10T08:00:00.007Z"),
        (datetime(2026, 12, 10, 23, 59, 59, 999000), "2026-12-10T23:59:59.999Z"),
    ],
    ids=["whole_second", "leading_zeros", "last_millisecond"],
)
async def test_owner_set_at_is_utc_with_three_digits_and_z(
    client, async_session_maker, stored, wire
):
    """AC2: owner_set_at is UTC with exactly three millisecond digits and a Z; a contact
    without an owner answers owner_ref null."""
    await _seed(async_session_maker, _person("c1", assigned_to=None, owner_set_at=stored))
    resp = await _post(client, _valid("customer_message"))
    assert resp.json()["owner_ref"] is None
    assert "owner_ref" in resp.json()
    assert resp.json()["owner_set_at"] == wire
    assert _FORMAT.fullmatch(resp.json()["owner_set_at"])


# --- AC1 + AC2: several contacts with one number ---


@pytest.mark.parametrize("event_type", ["customer_message", "handover_changed"])
async def test_same_number_answers_with_the_landing_contact(
    client, async_session_maker, event_type
):
    """AC1 + AC2: with several contacts on one number the answer is the landing one's,
    the earliest created live contact (a deleted earlier one is skipped)."""
    await _seed(
        async_session_maker,
        _person(
            "c0",
            assigned_to="u-s3",
            created_at=datetime(2026, 1, 1),
            deleted_at=datetime(2026, 12, 1),
        ),
        _person("c1", assigned_to="u-s1", owner_set_at=T0, created_at=datetime(2026, 2, 1)),
        _person("c2", assigned_to="u-s2", owner_set_at=T1, created_at=datetime(2026, 3, 1)),
    )
    resp = await _post(client, _valid(event_type))
    assert resp.json() == {"result": "stored", "owner_ref": "u-s1", "owner_set_at": _z(T0)}
    if event_type == "customer_message":
        async with async_session_maker() as session:
            query = select(Message.contact_id).where(Message.external_id == "wamid.in")
            assert (await session.execute(query)).scalar_one() == "c1"


# --- AC3: answers without the owner ---


async def test_delivery_status_has_only_result(client, async_session_maker):
    """AC3: delivery_status -> only result, even when the visitor has a contact."""
    await _seed(async_session_maker, _person("c1"))
    async with async_session_maker() as session:
        session.add(
            Message(
                id="m-out",
                contact_id="c1",
                channel="whatsapp",
                direction="outbound",
                sender_id="ai_chatbot_demo",
                recipient_id=PHONE,
                body="earlier reply",
                external_id="wamid.out",
                is_read=True,
            )
        )
        await session.commit()
    resp = await _post(client, _valid("delivery_status"))
    assert resp.json() == {"result": "stored"}


async def test_agent_reply_has_only_result(client, async_session_maker):
    """CRM-TASK-124 (agent_reply answered as an unknown type): a signed agent_reply ->
    only result, ignored, even when the visitor has a contact."""
    await _seed(async_session_maker, _person("c1"))
    async with async_session_maker() as session:
        session.add(
            Message(
                id="m-agent",
                contact_id="c1",
                channel="whatsapp",
                direction="outbound",
                sender_id="agent",
                recipient_id=PHONE,
                body="A person here",
                author_kind="agent",
                is_read=True,
            )
        )
        await session.commit()
    body = _valid("console_reply", type="agent_reply", crm_message_id="m-agent")
    body["message"] = {"wa_message_id": "wamid.agent", "body": "A person here"}
    resp = await _post(client, body)
    assert resp.status_code == 200
    assert resp.json() == {"result": "ignored"}


async def test_messages_purged_has_only_result(client, async_session_maker):
    """AC3: messages_purged -> only result, even when the visitor has a contact."""
    await _seed(async_session_maker, _person("c1"))
    body = {
        "event_id": "purge-1",
        "type": "messages_purged",
        "conversation_ref": "501",
        "before": "2026-12-10T12:00:00Z",
        "visitor": {"phone": PHONE, "bsuid": None},
    }
    resp = await _post(client, body)
    assert resp.status_code == 200
    assert list(resp.json()) == ["result"]


async def test_unknown_type_has_only_result(client, async_session_maker):
    """AC3: a type this version does not know -> only result."""
    await _seed(async_session_maker, _person("c1"))
    resp = await _post(client, _valid("customer_message", type="customer_typing"))
    assert resp.json() == {"result": "ignored"}


async def test_ignored_message_event_has_only_result(client, async_session_maker, monkeypatch):
    """AC3: a message event the service ignores is neither stored nor duplicate -> only
    result, even when the visitor has a contact."""
    await _seed(async_session_maker, _person("c1"))
    mocked = AsyncMock(return_value=chatbot_event_service.IGNORED)
    monkeypatch.setattr(chatbot_event_service, "process_event", mocked)
    resp = await _post(client, _valid("customer_message"))
    assert resp.json() == {"result": "ignored"}


async def test_error_answers_have_no_owner(client, async_session_maker, monkeypatch):
    """AC3: 422, 401 and 503 answers carry no owner, even when the visitor has a contact."""
    await _seed(async_session_maker, _person("c1"))
    invalid = await _post(client, _valid("customer_message", occurred_at="yesterday"))
    raw = _encode(_valid("customer_message"))
    unsigned = await _post(client, raw, _sign(raw, secret="some-other-key"))
    monkeypatch.setattr(internal_chatbot, "_configured_secrets", lambda: [])
    unconfigured = await _post(client, _valid("customer_message"))
    for resp, status in ((invalid, 422), (unsigned, 401), (unconfigured, 503)):
        assert resp.status_code == status
        assert "owner_ref" not in resp.json()
        assert "owner_set_at" not in resp.json()
