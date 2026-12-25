"""CRM-TASK-014 rules for agent_reply callbacks.

CRM-TASK-119 removed returning a visitor to AI, and with it the handback cases here.
"""

import logging
from datetime import datetime

import pytest
from sqlalchemy import select

from app.models.message import Message
from app.services import chatbot_event_service

T0 = datetime(2026, 10, 14, 8, 0)
PHONE = "60123456789"


def _agent_message(**kwargs):
    values = {
        "id": "m1",
        "contact_id": "c1",
        "channel": "whatsapp",
        "direction": "outbound",
        "sender_id": "ai_chatbot_demo",
        "recipient_id": PHONE,
        "body": "original reply",
        "is_read": True,
        "author_kind": "agent",
        "sent_by": "deleted-user",
        "created_at": T0,
    }
    values.update(kwargs)
    return Message(**values)


async def _seed(maker, *rows):
    async with maker() as session:
        session.add_all(rows)
        await session.commit()


@pytest.mark.parametrize(
    "message, wa_id, expected",
    [
        (None, "wamid.1", "ignored"),
        (_agent_message(author_kind="ai"), "wamid.1", "ignored"),
        (_agent_message(external_id="wamid.1"), "wamid.1", "duplicate"),
    ],
)
async def test_agent_reply_ignores_non_agent_and_deduplicates(
    async_session_maker, message, wa_id, expected
):
    """Guards agent_reply acceptance rules (9)--(10); design section 11 examples 9 and 4.

    A missing message is ignored (example 9); a callback after the retry already
    confirmed the same id is a duplicate (example 4).
    """
    await _seed(async_session_maker, *([message] if message else []))
    async with async_session_maker() as session:
        assert (
            await chatbot_event_service.store_agent_reply(
                session, crm_message_id="m1", wa_message_id=wa_id, body="event"
            )
            == expected
        )


@pytest.mark.parametrize(
    ("delivery_status", "expected_status"),
    [(None, "sent"), ("delivered", "delivered")],
)
async def test_agent_reply_stores_without_overwriting_status(
    async_session_maker, delivery_status, expected_status
):
    """Guards agent_reply acceptance rule (11); design section 11 example 3 (event part).

    Confirmation fills only empty fields and never rewrites the body.
    """
    await _seed(async_session_maker, _agent_message(delivery_status=delivery_status))
    async with async_session_maker() as session:
        assert (
            await chatbot_event_service.store_agent_reply(
                session, crm_message_id="m1", wa_message_id="wamid.1", body="changed"
            )
            == "stored"
        )
        message = (await session.execute(select(Message).where(Message.id == "m1"))).scalar_one()
        assert message.external_id == "wamid.1"
        assert message.delivery_status == expected_status
        assert message.body == "original reply"


async def test_agent_reply_duplicate_external_id_belongs_to_another_message(async_session_maker):
    """Guards agent_reply acceptance rule (10): another message owning the id wins."""
    await _seed(
        async_session_maker,
        _agent_message(),
        _agent_message(id="m2", external_id="wamid.1"),
    )
    async with async_session_maker() as session:
        assert (
            await chatbot_event_service.store_agent_reply(
                session, crm_message_id="m1", wa_message_id="wamid.1", body="event"
            )
            == "duplicate"
        )
        assert (await session.get(Message, "m1")).external_id is None


async def test_agent_reply_conflict_warns_and_changes_nothing(async_session_maker, caplog):
    """Guards agent_reply acceptance rule (12): conflicting callback ids are warnings."""
    await _seed(async_session_maker, _agent_message(external_id="wamid.old"))
    async with async_session_maker() as session:
        assert (
            await chatbot_event_service.store_agent_reply(
                session, crm_message_id="m1", wa_message_id="wamid.new", body="event"
            )
            == "ignored"
        )
    assert any(record.levelno == logging.WARNING for record in caplog.records)
    async with async_session_maker() as session:
        assert (await session.get(Message, "m1")).external_id == "wamid.old"
