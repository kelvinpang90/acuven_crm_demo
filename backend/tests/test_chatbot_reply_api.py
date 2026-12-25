"""CRM-TASK-015 API mappings for chatbot agent replies.

CRM-TASK-117 removed the WhatsApp text send and retry endpoints, and with them the
send and retry cases here, including those CRM-TASK-115 brought over from
tests/test_template_api.py. CRM-TASK-119 removed the handback endpoint and its cases.
CRM-TASK-120 removed the contact reply window and its case. CRM-TASK-124 removed
the agent_reply event and its cases.
"""

from datetime import datetime
from unittest.mock import AsyncMock

import pytest

from app.dependencies import get_current_user
from app.main import app
from app.models.contact import Contact
from app.models.message import Message
from app.models.user import User
from app.services import chatbot_event_service

ADMIN = User(id="admin", name="Admin", email="admin@example.com", password_hash="x", role="admin")
REP = User(id="rep", name="Rep", email="rep@example.com", password_hash="x", role="sales")


PHONE = "60123456789"


async def _seed(maker, *rows, deleted=False, phone=PHONE):
    async with maker() as session:
        session.add_all(
            [
                User(
                    id="rep", name="Rep", email="rep@example.com", password_hash="x", role="sales"
                ),
                User(
                    id="other",
                    name="Other",
                    email="other@example.com",
                    password_hash="x",
                    role="sales",
                ),
                Contact(
                    id="contact",
                    name="Contact",
                    phone=phone,
                    assigned_to="rep",
                    deleted_at=datetime.utcnow() if deleted else None,
                ),
                *rows,
            ]
        )
        await session.commit()


async def _request(client, user, method, path, **kwargs):
    app.dependency_overrides[get_current_user] = lambda: user
    try:
        return await getattr(client, method)(path, **kwargs)
    finally:
        app.dependency_overrides.pop(get_current_user, None)


def _agent_message(message_id="agent", *, sent_by="rep"):
    return Message(
        id=message_id,
        contact_id="contact",
        channel="whatsapp",
        direction="outbound",
        sender_id="crm",
        recipient_id="visitor",
        body="reply",
        is_read=True,
        assigned_to="rep",
        sent_by=sent_by,
        author_kind="agent",
    )


def _event_payload(event_type, **extra):
    payload = {
        "type": event_type,
        "occurred_at": "2026-01-01T00:00:00Z",
        "visitor": {"phone": "60123456789"},
    }
    payload.update(extra)
    return payload


@pytest.mark.parametrize(
    "event_type,extra",
    [
        ("customer_message", {"message": {"wa_message_id": "wa", "body": "body"}}),
        ("ai_reply", {"message": {"wa_message_id": "wa", "body": "body"}, "bot_id": "bot"}),
        ("console_reply", {"message": {"wa_message_id": "wa", "body": "body"}}),
        ("handover_changed", {"handover": {"active": False, "expires_at": None}}),
        ("delivery_status", {"status": {"wa_message_id": "wa", "status": "sent"}}),
    ],
)
async def test_existing_event_types_still_delegate_unchanged(
    client, monkeypatch, event_type, extra
):
    """Guards agent_reply acceptance criterion: the five existing event kinds keep their original delegation path."""
    monkeypatch.setattr("app.routers.internal_chatbot._configured_secrets", lambda: ["secret"])
    monkeypatch.setattr("app.routers.internal_chatbot.signature_ok", lambda *args: True)
    mocked = AsyncMock(return_value="stored")
    monkeypatch.setattr(chatbot_event_service, "process_event", mocked)
    response = await client.post(
        "/internal/chatbot/events", json=_event_payload(event_type, **extra)
    )
    assert response.json() == {"result": "stored"}
    mocked.assert_awaited_once()


async def test_message_endpoints_include_sender_and_missing_name(client, async_session_maker):
    """Guards message field acceptance criterion: list, contact list and mark-read expose sender fields, absent users as null."""
    await _seed(async_session_maker)
    async with async_session_maker() as session:
        session.add_all(
            [_agent_message("agent", sent_by="rep"), _agent_message("gone", sent_by="gone")]
        )
        await session.commit()
    listing = await _request(client, ADMIN, "get", "/api/messages")
    listed = {item["id"]: item for item in listing.json()["data"]["data"]}
    assert listed["agent"]["sent_by"] == "rep"
    assert listed["agent"]["sent_by_name"] == "Rep"
    assert listed["gone"]["sent_by_name"] is None
    contact_messages = await _request(client, ADMIN, "get", "/api/messages/contact/contact")
    contact_agent = next(item for item in contact_messages.json()["data"] if item["id"] == "agent")
    assert contact_agent["sent_by"] == "rep"
    assert contact_agent["sent_by_name"] == "Rep"
    marked = await _request(client, ADMIN, "patch", "/api/messages/agent/read")
    assert marked.json()["data"]["sent_by"] == "rep"
    assert marked.json()["data"]["sent_by_name"] == "Rep"
