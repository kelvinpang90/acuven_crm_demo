"""Workbench and phone replies read as the agent in every AI feature
(docs/chatbot-workbench.md M-12 and section 16 item 9).

Each test names the acceptance criterion of CRM-TASK-105 it guards: AC1 the
five places map workbench and phone to agent and keep every other value, AC2
they share one function, AC3 nothing else in the snapshots changes.
"""

from datetime import datetime, timedelta, timezone

import pytest

from app.models.contact import Contact
from app.models.deal import Deal
from app.models.message import Message
from app.models.user import User
from app.services import (
    ai_assist_service,
    contact_extract_service,
    contact_summary_service,
    deal_next_step_service,
    message_triage_service,
)
from app.services.ai_assist_service import prompt_author_kind

NOW = datetime(2026, 12, 10, 12, 0)

# body -> (stored author_kind, direction, author the prompt must see)
CASES = {
    "workbench": ("workbench", "outbound", "agent"),
    "phone": ("phone", "outbound", "agent"),
    "customer": ("customer", "inbound", "customer"),
    "ai": ("ai", "outbound", "ai"),
    "console": ("console", "outbound", "console"),
    "agent": ("agent", "outbound", "agent"),
    "none-inbound": (None, "inbound", "customer"),
    "none-outbound": (None, "outbound", "agent"),
}
EXPECTED = {body: seen for body, (_, _, seen) in CASES.items()}


def _message(index: int, body: str) -> Message:
    kind, direction, _ = CASES[body]
    return Message(
        id=f"m{index}",
        contact_id="contact",
        channel="whatsapp",
        direction=direction,
        sender_id="crm",
        recipient_id="visitor",
        body=body,
        is_read=True,
        author_kind=kind,
        external_id=f"wamid.{index}",
        created_at=NOW - timedelta(minutes=len(CASES) - index),
    )


MESSAGES = [_message(i, body) for i, body in enumerate(CASES)]


@pytest.mark.parametrize("body", sorted(CASES))
def test_prompt_author_kind(body):
    """AC1 + AC2: the shared function maps workbench and phone to agent; customer, ai,
    console, agent and the inference for an empty author are unchanged."""
    assert prompt_author_kind(_message(0, body)) == EXPECTED[body]


def test_conversation_brief_snapshot():
    """AC1 (ai_assist_service, also used by the follow-up draft): the brief's messages."""
    authors = {}
    for message in MESSAGES:
        item, _ = ai_assist_service._snapshot_message(message, NOW)
        authors[item["body"]] = item["author_kind"]
    assert authors == EXPECTED


def test_conversation_brief_keeps_unconfirmed_only_for_agent():
    """AC3: the unconfirmed-delivery check still reads the stored author: an agent reply
    without a WhatsApp id is sending, a workbench one with no id is not."""
    agent = _message(0, "agent")
    workbench = _message(1, "workbench")
    agent.external_id = workbench.external_id = None
    agent.created_at = workbench.created_at = NOW
    assert ai_assist_service._snapshot_message(agent, NOW)[0]["delivery"] == "sending"
    assert "delivery" not in ai_assist_service._snapshot_message(workbench, NOW)[0]


def test_extract_and_triage_items():
    """AC1 (contact_extract_service, message_triage_service): each message item."""
    extract = {}
    triage = {}
    for message in MESSAGES:
        item, _ = contact_extract_service._message_item(message)
        extract[item["body"]] = item["author_kind"]
        triage_item = message_triage_service._message_item(message)
        triage[triage_item["body"]] = triage_item["author_kind"]
    assert extract == EXPECTED
    assert triage == EXPECTED


async def _seed(maker) -> User:
    admin = User(id="admin", name="Admin", email="a@example.test", password_hash="x", role="admin")
    async with maker() as session:
        session.add_all(
            [
                admin,
                Contact(id="contact", name="Contact", created_at=NOW),
                Deal(id="deal", contact_id="contact", title="Deal", status="lead", updated_at=NOW),
                *[_message(i, body) for i, body in enumerate(CASES)],
            ]
        )
        await session.commit()
    return admin


async def test_contact_summary_snapshot(async_session_maker):
    """AC1 (contact_summary_service): the summary's messages."""
    admin = await _seed(async_session_maker)
    async with async_session_maker() as session:
        snapshot = await contact_summary_service.build_contact_snapshot(
            session, user=admin, contact_id="contact"
        )
    authors = {item["body"]: item["author_kind"] for item in snapshot["messages"]}
    assert authors == EXPECTED


async def test_deal_next_step_snapshot(async_session_maker):
    """AC1 (deal_next_step_service): the deal snapshot's messages."""
    admin = await _seed(async_session_maker)
    async with async_session_maker() as session:
        deal = await session.get(Deal, "deal")
        contact = await session.get(Contact, "contact")
        snapshot = await deal_next_step_service.build_deal_snapshot(
            session,
            user=admin,
            deal=deal,
            contact=contact,
            now=NOW.replace(tzinfo=timezone.utc),
        )
    authors = {item["body"]: item["author_kind"] for item in snapshot["messages"]}
    assert authors == EXPECTED


def test_one_shared_function():
    """AC2: the four other services use the function from ai_assist_service, not a copy."""
    for module in (
        contact_extract_service,
        contact_summary_service,
        deal_next_step_service,
        message_triage_service,
    ):
        assert module.prompt_author_kind is prompt_author_kind
