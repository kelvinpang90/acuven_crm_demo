"""CRM-TASK-115 and CRM-TASK-117: the WhatsApp write endpoints are gone.

CRM-TASK-115 AC1 = routers/messages.py no longer has GET /api/messages/whatsapp/templates
or POST /api/messages/whatsapp/send-template.
CRM-TASK-117 AC1 = routers/messages.py no longer has POST /api/messages/whatsapp/send or
POST /api/messages/{message_id}/whatsapp/retry (docs/chatbot-workbench.md section 12,
example 13).
CRM-TASK-119 AC6 = routers/contacts.py no longer has
POST /api/contacts/{contact_id}/whatsapp/handback; a request for a contact under an
active takeover is 404 and leaves the three takeover columns unchanged.
CRM-TASK-120 AC1 = routers/contacts.py no longer has POST or DELETE
/api/contacts/{contact_id}/claim.
CRM-TASK-120 AC2 = the contact list and detail and the conversation list no longer
return wa_reply_window_until or the three reply_claimed fields.
"""

from datetime import datetime, timedelta

import httpx
import pytest
from sqlalchemy import func, select

from app.config import settings
from app.models.contact import Contact
from app.models.message import Message
from tests._people import ADMIN, REP, logged_in_as, seed_people

TEMPLATES = "/api/messages/whatsapp/templates"
SEND_TEMPLATE = "/api/messages/whatsapp/send-template"
SEND = "/api/messages/whatsapp/send"
RETRY = "/api/messages/unconfirmed/whatsapp/retry"
HANDBACK = "/api/contacts/c-mine/whatsapp/handback"
CLAIM = "/api/contacts/c-mine/claim"
REMOVED_KEYS = {
    "wa_reply_window_until",
    "reply_claimed_by",
    "reply_claimed_by_name",
    "reply_claimed_until",
}


class _RecordingClient:
    """Stands in for httpx.AsyncClient: records every client made and every request."""

    made: list = []

    def __init__(self, *args, **kwargs):
        _RecordingClient.made.append(kwargs)

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def request(self, *args, **kwargs):
        _RecordingClient.made.append(("request", args, kwargs))
        raise AssertionError("no outbound request expected")

    post = get = request


async def _seed(maker):
    """A live contact of the rep with a phone that wrote on WhatsApp a minute ago, and
    an agent reply to it from 30 minutes ago that was never confirmed, so a send, a
    template send or a retry would have passed every check had the endpoint still
    existed."""
    await seed_people(maker)
    now = datetime.utcnow()
    async with maker() as session:
        session.add_all(
            [
                Message(
                    id="inbound",
                    contact_id="c-mine",
                    channel="whatsapp",
                    direction="inbound",
                    sender_id="60111111111",
                    recipient_id="ai_chatbot_demo",
                    body="hello",
                    is_read=False,
                    assigned_to="u-rep",
                    created_at=now - timedelta(minutes=1),
                ),
                Message(
                    id="unconfirmed",
                    contact_id="c-mine",
                    channel="whatsapp",
                    direction="outbound",
                    sender_id="ai_chatbot_demo",
                    recipient_id="60111111111",
                    body="reply",
                    is_read=True,
                    assigned_to="u-rep",
                    sent_by="u-rep",
                    author_kind="agent",
                    created_at=now - timedelta(minutes=30),
                ),
            ]
        )
        await session.commit()


async def _message_count(maker) -> int:
    async with maker() as session:
        return (await session.execute(select(func.count()).select_from(Message))).scalar_one()


async def _messages(maker) -> list[tuple]:
    async with maker() as session:
        rows = (await session.execute(select(Message).order_by(Message.id))).scalars().all()
        return [
            (m.id, m.body, m.external_id, m.delivery_status, m.delivery_error, m.created_at)
            for m in rows
        ]


@pytest.fixture
def outbound(monkeypatch):
    monkeypatch.setattr(settings, "chatbot_send_url", "http://chatbot.internal:8000")
    monkeypatch.setattr(settings, "chatbot_send_secret", "secret")
    monkeypatch.setattr(_RecordingClient, "made", [])
    monkeypatch.setattr(httpx, "AsyncClient", _RecordingClient)
    return _RecordingClient


@pytest.mark.parametrize(
    "method,path,kwargs",
    [
        ("get", TEMPLATES, {}),
        (
            "post",
            SEND_TEMPLATE,
            {
                "json": {
                    "contact_id": "c-mine",
                    "template_name": "crm_followup",
                    "language": "en",
                    "params": ["Mei", "Acuven"],
                }
            },
        ),
    ],
    ids=["templates", "send-template"],
)
async def test_template_routes_are_404_and_write_nothing(
    client, async_session_maker, outbound, method, path, kwargs
):
    """Guards CRM-TASK-115 AC1 (both template routes are removed: a logged-in admin gets
    404, no message is added and no request goes out through httpx)."""
    await _seed(async_session_maker)
    before = await _message_count(async_session_maker)

    with logged_in_as(ADMIN):
        response = await getattr(client, method)(path, **kwargs)

    assert response.status_code == 404
    assert await _message_count(async_session_maker) == before
    assert outbound.made == []


@pytest.mark.parametrize(
    "path,kwargs",
    [
        (SEND, {"json": {"contact_id": "c-mine", "message": "hi"}}),
        (RETRY, {}),
    ],
    ids=["send", "retry"],
)
async def test_send_and_retry_routes_are_404_and_write_nothing(
    client, async_session_maker, outbound, path, kwargs
):
    """Guards CRM-TASK-117 AC1 (the text send and retry routes are removed: a send to a
    contact with a phone that wrote within 24 hours, and a retry of an unconfirmed agent
    reply, are both 404; no message is added or changed and no request goes out through
    httpx)."""
    await _seed(async_session_maker)
    before = await _messages(async_session_maker)

    with logged_in_as(ADMIN):
        response = await client.post(path, **kwargs)

    assert response.status_code == 404
    assert await _messages(async_session_maker) == before
    assert outbound.made == []


async def _handover(maker) -> tuple:
    async with maker() as session:
        contact = await session.get(Contact, "c-mine")
        return (
            contact.wa_handover_active,
            contact.wa_handover_expires_at,
            contact.wa_handover_updated_at,
        )


async def test_handback_route_is_404_and_keeps_takeover(client, async_session_maker, outbound):
    """Guards CRM-TASK-119 AC6 (the handback route is removed: the owner asking to hand a
    contact under an active takeover back to AI gets 404, the three takeover columns are
    unchanged and no request goes out through httpx)."""
    await _seed(async_session_maker)
    now = datetime.utcnow().replace(microsecond=0)
    async with async_session_maker() as session:
        contact = await session.get(Contact, "c-mine")
        contact.wa_handover_active = True
        contact.wa_handover_expires_at = now + timedelta(hours=1)
        contact.wa_handover_updated_at = now - timedelta(minutes=5)
        await session.commit()
    before = await _handover(async_session_maker)

    with logged_in_as(REP):
        response = await client.post(HANDBACK)

    assert response.status_code == 404
    assert await _handover(async_session_maker) == before
    assert before[0] is True
    assert outbound.made == []


@pytest.mark.parametrize(
    "method,kwargs",
    [("post", {"json": {"takeover": False}}), ("delete", {})],
    ids=["claim", "release"],
)
async def test_claim_and_release_routes_are_404(client, async_session_maker, method, kwargs):
    """Guards CRM-TASK-120 AC1 (POST and DELETE /api/contacts/{contact_id}/claim are
    removed: the owner of a live contact gets 404 for both)."""
    await _seed(async_session_maker)

    with logged_in_as(REP):
        response = await getattr(client, method)(CLAIM, **kwargs)

    assert response.status_code == 404


async def test_contacts_and_conversations_omit_reply_window_and_claim(client, async_session_maker):
    """Guards CRM-TASK-120 AC2 (the contact list, the contact detail and every item of
    the conversation list carry none of wa_reply_window_until, reply_claimed_by,
    reply_claimed_by_name and reply_claimed_until, here for a contact whose customer
    wrote on WhatsApp a minute ago)."""
    await _seed(async_session_maker)

    with logged_in_as(ADMIN):
        listing = await client.get("/api/contacts")
        detail = await client.get("/api/contacts/c-mine")
        conversations = await client.get("/api/messages/conversations")

    contacts = listing.json()["data"]["data"]
    items = conversations.json()["data"]["data"]
    assert {c["id"] for c in contacts} == {"c-mine", "c-theirs", "c-orphan"}
    assert detail.json()["data"]["id"] == "c-mine"
    assert [item["contact_id"] for item in items] == ["c-mine"]
    for item in [*contacts, detail.json()["data"], *items]:
        assert not REMOVED_KEYS & item.keys()
