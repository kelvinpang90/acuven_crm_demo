"""CRM-TASK-115: the WhatsApp template list and send-template endpoints are gone.

AC1 = routers/messages.py no longer has GET /api/messages/whatsapp/templates or
POST /api/messages/whatsapp/send-template.
"""

from datetime import datetime

import httpx
import pytest
from sqlalchemy import func, select

from app.config import settings
from app.models.message import Message
from tests._people import ADMIN, logged_in_as, seed_people

TEMPLATES = "/api/messages/whatsapp/templates"
SEND_TEMPLATE = "/api/messages/whatsapp/send-template"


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
    """A live contact of the rep that wrote on WhatsApp a minute ago, so a template
    send would have passed every check had the endpoint still existed."""
    await seed_people(maker)
    async with maker() as session:
        session.add(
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
                created_at=datetime.utcnow(),
            )
        )
        await session.commit()


async def _message_count(maker) -> int:
    async with maker() as session:
        return (await session.execute(select(func.count()).select_from(Message))).scalar_one()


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
