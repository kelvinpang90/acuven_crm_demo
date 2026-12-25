"""CRM-TASK-093: reassignment clearing a contact's reply claim.

Names follow docs/chatbot-phase3.md section 12: contact C1 (owner sales S1),
now 10:00.
"""

from datetime import datetime, timedelta

import pytest

from app.models.contact import Contact
from app.models.user import User
from app.services import contact_service

NOW = datetime(2026, 10, 30, 10, 0)
PHONE = "60123456789"
S1 = "s1"
S2 = "s2"


def _contact(**kwargs):
    values = {"id": "c1", "name": "Visitor", "phone": PHONE, "assigned_to": S1}
    values.update(kwargs)
    return Contact(**values)


async def _seed(maker, *rows):
    async with maker() as session:
        session.add_all(rows)
        await session.commit()


async def _stored_claim(maker):
    async with maker() as session:
        contact = await session.get(Contact, "c1")
        return contact.reply_claimed_by, contact.reply_claimed_until


def _user(user_id):
    return User(
        id=user_id,
        name=user_id.upper(),
        email=f"{user_id}@example.com",
        password_hash="x",
        role="sales",
    )


_ADMIN = User(id="admin", name="Admin", email="admin@example.com", password_hash="x", role="admin")


@pytest.mark.parametrize(
    ("data", "expected"),
    [
        ({"assigned_to": S2}, (None, None)),
        ({"assigned_to": S1}, (S1, NOW + timedelta(minutes=10))),
        ({"company": "Acme"}, (S1, NOW + timedelta(minutes=10))),
    ],
    ids=["reassigned", "same-owner", "other-field"],
)
async def test_reassignment_clears_the_claim_only_when_the_owner_changes(
    async_session_maker, data, expected
):
    """Guards AC5 (a real owner change clears both claim columns in the same write; no
    owner change leaves them); design section 12 example 6."""
    await _seed(
        async_session_maker,
        _user(S1),
        _user(S2),
        _contact(reply_claimed_by=S1, reply_claimed_until=NOW + timedelta(minutes=10)),
    )
    async with async_session_maker() as session:
        await contact_service.update_contact(session, "c1", data, _ADMIN)
        await session.commit()
    assert await _stored_claim(async_session_maker) == expected
