"""When a write moves where a visitor identity lands (docs/chatbot-workbench.md 4.3
rule 2, section 17 item 6; section 12 the second half of example 9 and example 11).

`owner_service.reland` pushes the changed contact's own time first, then gives each
identity's new landing a time newer than any time the chatbot may hold for it and
notifies it; an identity landing nowhere gets a null owner at the changed contact's
new time.
"""

from datetime import datetime, timedelta

import pytest
from sqlalchemy import select, update

from app.config import settings
from app.models.chatbot_owner_outbox import ChatbotOwnerOutbox
from app.models.contact import Contact
from app.models.user import User
from app.services import (
    autocount_client,
    autocount_service,
    chatbot_event_service,
    contact_service,
    owner_service,
)

PHONE = "60123456789"
OTHER = "60198765432"
T0 = datetime(2026, 12, 10, 10, 0, 0)
NOW = datetime(2026, 12, 10, 10, 5, 12, 345000)
LATER = NOW + timedelta(hours=1)
MS = timedelta(milliseconds=1)

_ADMIN = User(
    id="u-admin", name="Admin", email="admin@example.com", password_hash="x", role="admin"
)


def _user(user_id: str) -> User:
    return User(
        id=user_id, name=user_id, email=f"{user_id}@example.com", password_hash="x", role="sales"
    )


@pytest.fixture
def send_configured(monkeypatch):
    monkeypatch.setattr(settings, "chatbot_send_url", "http://chatbot:8000")
    monkeypatch.setattr(settings, "chatbot_send_secret", "send-secret")


@pytest.fixture
def frozen_now(monkeypatch):
    monkeypatch.setattr(owner_service, "_now_ms", lambda: NOW)
    return NOW


async def _seed(session_maker, *objects) -> None:
    async with session_maker() as session:
        session.add_all([_user(f"u-s{i}") for i in range(1, 6)])
        session.add_all(objects)
        await session.commit()


async def _outbox(session_maker) -> list[ChatbotOwnerOutbox]:
    async with session_maker() as session:
        rows = await session.execute(select(ChatbotOwnerOutbox).order_by(ChatbotOwnerOutbox.id))
        return list(rows.scalars().all())


async def _contact(session_maker, contact_id: str) -> Contact:
    async with session_maker() as session:
        return (await session.execute(select(Contact).where(Contact.id == contact_id))).scalar_one()


async def _delete(session_maker, contact_id: str) -> None:
    async with session_maker() as session:
        assert await contact_service.soft_delete_contact(session, contact_id)
        await session.commit()


async def _edit(session_maker, contact_id: str, data: dict) -> None:
    async with session_maker() as session:
        await contact_service.update_contact(session, contact_id, data, _ADMIN)
        await session.commit()


def _rows(rows: list[ChatbotOwnerOutbox]) -> list[tuple]:
    return [(r.contact_id, r.phone, r.bsuid, r.owner_ref, r.owner_set_at) for r in rows]


# ---------------------------------------------------------------------------
# set_owner's not_before
# ---------------------------------------------------------------------------


async def test_set_owner_not_before_wins_when_latest(async_session_maker, frozen_now):
    """Guards AC1 (set_owner's not_before: the new time is the latest of now, old
    plus 1 ms and not_before)."""
    await _seed(
        async_session_maker,
        Contact(id="c1", name="C1", phone=PHONE, assigned_to="u-s1", owner_set_at=T0),
    )
    async with async_session_maker() as session:
        contact = await session.get(Contact, "c1")
        assert (
            await owner_service.set_owner(session, contact, "u-s1", notify=False, not_before=LATER)
            == LATER
        )
        assert (
            await owner_service.set_owner(session, contact, "u-s1", notify=False, not_before=T0)
            == LATER + MS
        )
        await session.commit()


# ---------------------------------------------------------------------------
# Deleting a contact (examples 11 and 9)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(("before", "after"), [(T0, NOW), (LATER, LATER + MS)])
async def test_delete_only_contact_writes_null_owner(
    async_session_maker, send_configured, frozen_now, before, after
):
    """Guards AC2 and example 11: deleting the only contact with the number keeps its
    owner, moves its time to max(now, old + 1 ms) and writes one row with a null owner
    at that time; its own owner is not notified."""
    await _seed(
        async_session_maker,
        Contact(id="c1", name="C1", phone=PHONE, assigned_to="u-s1", owner_set_at=before),
    )
    await _delete(async_session_maker, "c1")

    contact = await _contact(async_session_maker, "c1")
    assert contact.deleted_at is not None
    assert contact.assigned_to == "u-s1"
    assert contact.owner_set_at == after
    assert contact.owner_set_at > before
    assert _rows(await _outbox(async_session_maker)) == [("c1", PHONE, None, None, after)]


async def test_delete_notifies_number_and_bsuid_separately(
    async_session_maker, send_configured, frozen_now
):
    """Guards AC2 (the identities are the deleted contact's normalized number and
    BSUID): one null row for each."""
    await _seed(
        async_session_maker,
        Contact(
            id="c1",
            name="C1",
            phone=PHONE,
            whatsapp_bsuid="MY.b1",
            assigned_to="u-s1",
            owner_set_at=T0,
        ),
    )
    await _delete(async_session_maker, "c1")

    assert _rows(await _outbox(async_session_maker)) == [
        ("c1", PHONE, None, None, NOW),
        ("c1", None, "MY.b1", None, NOW),
    ]


@pytest.mark.parametrize(("c2_before", "c2_after"), [(T0, NOW + MS), (LATER, LATER + MS)])
async def test_delete_earliest_moves_landing_to_next(
    async_session_maker, send_configured, frozen_now, c2_before, c2_after
):
    """Guards AC1 (M is the latest of t and every live holder's time) and AC2, example 9
    second half: deleting C1 moves the number to C2, whose time ends up strictly after
    the time just pushed on C1, even when C2's old time is later than now; the row
    carries C2's owner, and no null row is written."""
    await _seed(
        async_session_maker,
        Contact(
            id="c1",
            name="C1",
            phone=PHONE,
            assigned_to="u-s2",
            owner_set_at=T0,
            created_at=datetime(2026, 1, 1),
        ),
        Contact(
            id="c2",
            name="C2",
            phone=PHONE,
            assigned_to="u-s5",
            owner_set_at=c2_before,
            created_at=datetime(2026, 2, 1),
        ),
    )
    await _delete(async_session_maker, "c1")

    c1 = await _contact(async_session_maker, "c1")
    c2 = await _contact(async_session_maker, "c2")
    assert c1.owner_set_at == NOW
    assert (c2.assigned_to, c2.owner_set_at) == ("u-s5", c2_after)
    assert c2.owner_set_at > c1.owner_set_at
    assert _rows(await _outbox(async_session_maker)) == [("c2", PHONE, None, "u-s5", c2_after)]


async def test_delete_with_unnormalizable_number_writes_nothing(
    async_session_maker, send_configured, frozen_now
):
    """Guards AC1 (an empty identity writes nothing, as in CRM-TASK-107) and AC2: only
    a number that cannot be normalized, no BSUID, no row; the time still moves."""
    await _seed(
        async_session_maker,
        Contact(id="c1", name="C1", phone="12345", assigned_to="u-s1", owner_set_at=T0),
    )
    await _delete(async_session_maker, "c1")

    assert (await _contact(async_session_maker, "c1")).owner_set_at == NOW
    assert await _outbox(async_session_maker) == []


async def test_delete_without_send_config_writes_nothing(
    async_session_maker, monkeypatch, frozen_now
):
    """Guards AC1 (with CHATBOT_SEND_URL unset nothing is written, as in CRM-TASK-107):
    the times still move."""
    monkeypatch.setattr(settings, "chatbot_send_url", "")
    await _seed(
        async_session_maker,
        Contact(id="c1", name="C1", phone=PHONE, assigned_to="u-s1", owner_set_at=T0),
    )
    await _delete(async_session_maker, "c1")

    assert (await _contact(async_session_maker, "c1")).owner_set_at == NOW
    assert await _outbox(async_session_maker) == []


# ---------------------------------------------------------------------------
# Editing the number
# ---------------------------------------------------------------------------


async def test_edit_number_notifies_old_and_new_by_landing(
    async_session_maker, send_configured, frozen_now
):
    """Guards AC3: a real change of number relands the old number (now on C2) and the
    new one (on C3, created before C1), each with its landing's owner; C1 itself keeps
    its owner and is not notified."""
    await _seed(
        async_session_maker,
        Contact(
            id="c3",
            name="C3",
            phone=OTHER,
            assigned_to="u-s3",
            owner_set_at=T0,
            created_at=datetime(2025, 12, 1),
        ),
        Contact(
            id="c1",
            name="C1",
            phone=PHONE,
            assigned_to="u-s1",
            owner_set_at=T0,
            created_at=datetime(2026, 1, 1),
        ),
        Contact(
            id="c2",
            name="C2",
            phone=PHONE,
            assigned_to="u-s2",
            owner_set_at=T0,
            created_at=datetime(2026, 2, 1),
        ),
    )
    await _edit(async_session_maker, "c1", {"phone": "+60 19-876 5432"})

    c1 = await _contact(async_session_maker, "c1")
    assert (c1.phone, c1.assigned_to, c1.owner_set_at) == (OTHER, "u-s1", NOW)
    assert _rows(await _outbox(async_session_maker)) == [
        ("c2", PHONE, None, "u-s2", NOW + MS),
        ("c3", OTHER, None, "u-s3", NOW + MS),
    ]


async def test_edit_number_landing_on_itself_overtakes_later_holder(
    async_session_maker, send_configured, frozen_now
):
    """Guards AC1 (M includes every live holder's time) and AC3: after the edit C1 is
    the new number's landing while C2, the number's landing until now, holds a time
    later than now; C1's new time is still after C2's. The old number lands nowhere:
    a null row at C1's first pushed time."""
    await _seed(
        async_session_maker,
        Contact(
            id="c1",
            name="C1",
            phone=PHONE,
            assigned_to="u-s1",
            owner_set_at=T0,
            created_at=datetime(2026, 1, 1),
        ),
        Contact(
            id="c2",
            name="C2",
            phone=OTHER,
            assigned_to="u-s2",
            owner_set_at=LATER,
            created_at=datetime(2026, 2, 1),
        ),
    )
    await _edit(async_session_maker, "c1", {"phone": OTHER})

    c1 = await _contact(async_session_maker, "c1")
    c2 = await _contact(async_session_maker, "c2")
    assert c1.owner_set_at == LATER + MS
    assert c1.owner_set_at > c2.owner_set_at
    assert c2.owner_set_at == LATER
    assert _rows(await _outbox(async_session_maker)) == [
        ("c1", PHONE, None, None, NOW),
        ("c1", OTHER, None, "u-s1", LATER + MS),
    ]


async def test_edit_with_same_normalized_number_writes_nothing(
    async_session_maker, send_configured, frozen_now
):
    """Guards AC3 (only a change of the normalized number counts): the same number in
    another form leaves the time and the outbox alone."""
    await _seed(
        async_session_maker,
        Contact(id="c1", name="C1", phone=PHONE, assigned_to="u-s1", owner_set_at=T0),
    )
    await _edit(async_session_maker, "c1", {"phone": "012-345 6789"})

    assert (await _contact(async_session_maker, "c1")).owner_set_at == T0
    assert await _outbox(async_session_maker) == []


async def test_edit_to_unnormalizable_number_relands_only_the_old_one(
    async_session_maker, send_configured, frozen_now
):
    """Guards AC3 (a number that cannot be normalized is not an identity): only the
    old number gets a row."""
    await _seed(
        async_session_maker,
        Contact(id="c1", name="C1", phone=PHONE, assigned_to="u-s1", owner_set_at=T0),
    )
    await _edit(async_session_maker, "c1", {"phone": "ext. 12"})

    assert _rows(await _outbox(async_session_maker)) == [("c1", PHONE, None, None, NOW)]


# ---------------------------------------------------------------------------
# AutoCount sync
# ---------------------------------------------------------------------------


@pytest.fixture
def debtors(monkeypatch):
    pulled: list[dict] = []

    async def _get_all_debtors(active_only: bool = True) -> list[dict]:
        return pulled

    monkeypatch.setattr(autocount_client, "get_all_debtors", _get_all_debtors)
    return pulled


async def _sync(session_maker) -> None:
    async with session_maker() as session:
        await autocount_service._sync_customers(session)
        await session.commit()


async def test_autocount_same_number_leaves_row_and_outbox(
    async_session_maker, send_configured, frozen_now, debtors
):
    """Guards AC4: the sync pulling the number the contact already has does not push
    the time or write anything; the row is not rewritten (updated_at stays pinned)."""
    pinned = datetime(2020, 1, 1)
    await _seed(
        async_session_maker,
        Contact(
            id="c1",
            name="Known",
            company="Known",
            phone=PHONE,
            autocount_customer_code="300-A001",
            owner_set_at=T0,
        ),
    )
    async with async_session_maker() as session:
        await session.execute(update(Contact).where(Contact.id == "c1").values(updated_at=pinned))
        await session.commit()
    debtors[:] = [{"AccNo": "300-A001", "CompanyName": "Known", "Phone1": "+60 12-345 6789"}]
    await _sync(async_session_maker)

    contact = await _contact(async_session_maker, "c1")
    assert (contact.owner_set_at, contact.updated_at) == (T0, pinned)
    assert await _outbox(async_session_maker) == []


async def test_autocount_soft_deleted_contact_is_not_relanded(
    async_session_maker, send_configured, frozen_now, debtors
):
    """Guards AC4: a soft-deleted contact whose number the sync changes gets no new
    time and no row."""
    await _seed(
        async_session_maker,
        Contact(
            id="c1",
            name="Gone",
            phone=OTHER,
            autocount_customer_code="300-A001",
            owner_set_at=T0,
            deleted_at=T0,
        ),
    )
    debtors[:] = [{"AccNo": "300-A001", "CompanyName": "Gone", "Phone1": PHONE}]
    await _sync(async_session_maker)

    contact = await _contact(async_session_maker, "c1")
    assert (contact.phone, contact.owner_set_at) == (PHONE, T0)
    assert await _outbox(async_session_maker) == []


async def test_autocount_changed_number_relands_old_and_new(
    async_session_maker, send_configured, frozen_now, debtors
):
    """Guards AC4: a live contact whose number the sync really changes relands the old
    number (nowhere: null at t) and the new one (on itself, 1 ms later)."""
    await _seed(
        async_session_maker,
        Contact(
            id="c1",
            name="Known",
            phone=OTHER,
            assigned_to="u-s1",
            autocount_customer_code="300-A001",
            owner_set_at=T0,
        ),
    )
    debtors[:] = [{"AccNo": "300-A001", "CompanyName": "Known", "Phone1": PHONE}]
    await _sync(async_session_maker)

    contact = await _contact(async_session_maker, "c1")
    assert (contact.assigned_to, contact.owner_set_at) == ("u-s1", NOW + MS)
    assert _rows(await _outbox(async_session_maker)) == [
        ("c1", OTHER, None, None, NOW),
        ("c1", PHONE, None, "u-s1", NOW + MS),
    ]


# ---------------------------------------------------------------------------
# Chatbot events filling in an identity
# ---------------------------------------------------------------------------


async def _message(session_maker, **visitor) -> None:
    async with session_maker() as session:
        result = await chatbot_event_service.process_event(
            session,
            event_type="customer_message",
            occurred_at=T0,
            wa_message_id="wamid.1",
            body="hello",
            **visitor,
        )
        await session.commit()
    assert result == chatbot_event_service.STORED


async def test_event_filling_bsuid_writes_one_row(async_session_maker, send_configured, frozen_now):
    """Guards AC5: the event that gives a known contact its BSUID writes one row for the
    BSUID with the contact's owner and new time, in the same transaction."""
    await _seed(
        async_session_maker,
        Contact(id="c1", name="C1", phone=PHONE, assigned_to="u-s1", owner_set_at=T0),
    )
    await _message(async_session_maker, phone=PHONE, bsuid="MY.b1")

    contact = await _contact(async_session_maker, "c1")
    assert (contact.whatsapp_bsuid, contact.owner_set_at) == ("MY.b1", NOW + MS)
    assert _rows(await _outbox(async_session_maker)) == [("c1", None, "MY.b1", "u-s1", NOW + MS)]


async def test_event_filling_number_writes_one_row(
    async_session_maker, send_configured, frozen_now
):
    """Guards AC5: the event that gives a contact found by BSUID its number writes one
    row for the number."""
    await _seed(
        async_session_maker,
        Contact(id="c1", name="C1", whatsapp_bsuid="MY.b1", assigned_to="u-s1", owner_set_at=T0),
    )
    await _message(async_session_maker, phone=PHONE, bsuid="MY.b1")

    contact = await _contact(async_session_maker, "c1")
    assert contact.phone == PHONE
    assert _rows(await _outbox(async_session_maker)) == [("c1", PHONE, None, "u-s1", NOW + MS)]
