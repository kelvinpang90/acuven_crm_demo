"""The contact owner and its set time (docs/chatbot-workbench.md 4.2, 4.3 rule 1, 4.4;
section 12 examples 7, 8 and the first half of 9).

`owner_service.set_owner` is the only writer of assigned_to and owner_set_at.
Creating a contact records the time without notifying; a real change of owner in
the contact edit writes one outbox row per identity that lands on the contact.
"""

import email
import uuid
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
    email_service,
    inbox_events,
    owner_service,
    routing_service,
)

PHONE = "60123456789"
T0 = datetime(2026, 12, 10, 10, 0, 0)
NOW = datetime(2026, 12, 10, 10, 5, 12, 345000)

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


@pytest.fixture
def no_routing(monkeypatch):
    async def assign(db, contact):
        return None

    monkeypatch.setattr(routing_service, "assign_contact", assign)


@pytest.fixture
def published(monkeypatch) -> list[None]:
    calls: list[None] = []
    monkeypatch.setattr(inbox_events, "publish", lambda: calls.append(None))
    return calls


async def _seed(session_maker, *objects) -> None:
    async with session_maker() as session:
        session.add_all([_user("u-s1"), _user("u-s2"), _user("u-s3"), _user("u-s4")])
        session.add_all(objects)
        await session.commit()


async def _outbox(session_maker) -> list[ChatbotOwnerOutbox]:
    async with session_maker() as session:
        rows = await session.execute(select(ChatbotOwnerOutbox).order_by(ChatbotOwnerOutbox.id))
        return list(rows.scalars().all())


async def _contact(session_maker, contact_id: str) -> Contact:
    async with session_maker() as session:
        return (await session.execute(select(Contact).where(Contact.id == contact_id))).scalar_one()


async def _all_contacts(session_maker) -> list[Contact]:
    async with session_maker() as session:
        return list((await session.execute(select(Contact))).scalars().all())


async def _reassign(session_maker, contact_id: str, owner_id: str, **fields) -> None:
    async with session_maker() as session:
        await contact_service.update_contact(
            session, contact_id, {"assigned_to": owner_id, **fields}, _ADMIN
        )
        await session.commit()


# ---------------------------------------------------------------------------
# The five places that create contacts: time recorded, nothing notified
# ---------------------------------------------------------------------------


async def test_create_contact_records_time_without_notifying(
    async_session_maker, send_configured, no_routing
):
    """Guards AC4 (create_contact calls set_owner before the first flush, notify=False)
    and AC1 (a new contact gets UTC now cut to the millisecond)."""
    await _seed(async_session_maker)
    async with async_session_maker() as session:
        created = await contact_service.create_contact(
            session, {"name": "Acme", "phone": PHONE, "assigned_to": "u-s1"}, _ADMIN
        )
        await session.commit()

    contact = await _contact(async_session_maker, created["id"])
    assert contact.assigned_to == "u-s1"
    assert contact.owner_set_at is not None
    assert contact.owner_set_at.microsecond % 1000 == 0
    assert await _outbox(async_session_maker) == []


async def test_create_contact_routing_assignment_goes_through_set_owner(
    async_session_maker, send_configured, monkeypatch, frozen_now
):
    """Guards AC4 (the routing assignment after the flush is written by set_owner,
    notify=False): the owner is the routed one, the time moved past the first one
    by 1 ms, and no notification."""

    async def assign(db, contact):
        return "u-s2"

    monkeypatch.setattr(routing_service, "assign_contact", assign)
    await _seed(async_session_maker)
    async with async_session_maker() as session:
        created = await contact_service.create_contact(session, {"name": "Acme"}, _ADMIN)
        await session.commit()

    contact = await _contact(async_session_maker, created["id"])
    assert contact.assigned_to == "u-s2"
    assert contact.owner_set_at == NOW + timedelta(milliseconds=1)
    assert await _outbox(async_session_maker) == []


async def test_import_records_time_without_notifying(async_session_maker, send_configured):
    """Guards AC4 (import_contacts records the time on each new contact, notify=False)."""
    await _seed(async_session_maker)
    async with async_session_maker() as session:
        result = await contact_service.import_contacts(
            session,
            [{"name": "A", "phone": PHONE}, {"name": "B", "phone": "60198765432"}],
            _ADMIN,
            auto_assign=True,
            assign_strategy="me",
        )
        await session.commit()

    assert result["inserted"] == 2
    contacts = await _all_contacts(async_session_maker)
    assert len(contacts) == 2
    assert all(c.assigned_to == "u-admin" for c in contacts)
    assert all(c.owner_set_at is not None for c in contacts)
    assert await _outbox(async_session_maker) == []


async def test_chatbot_event_records_time_without_notifying(
    async_session_maker, send_configured, no_routing
):
    """Guards AC4 (the event-created contact records the time, notify=False) and AC2
    (the event service finds contacts through owner_service's landing lookups)."""
    async with async_session_maker() as session:
        result = await chatbot_event_service.process_event(
            session,
            event_type="customer_message",
            occurred_at=T0,
            phone=PHONE,
            bsuid="MY.bsuid.1",
            wa_message_id="wamid.1",
            body="hello",
        )
        await session.commit()

    assert result == chatbot_event_service.STORED
    contacts = await _all_contacts(async_session_maker)
    assert len(contacts) == 1
    assert contacts[0].assigned_to is None
    assert contacts[0].owner_set_at is not None
    assert await _outbox(async_session_maker) == []


async def test_inbound_email_creates_contact_with_time(
    async_session_maker, send_configured, no_routing, monkeypatch
):
    """Guards AC4: the inbound email creates its contact (the model has no `status`,
    which made this raise) and records the time, notify=False."""
    monkeypatch.setattr(settings, "imap_user", "crm@example.com")
    msg = email.message_from_bytes(
        b"Message-ID: <m1@x>\r\nFrom: Customer <customer@example.com>\r\n"
        b"Subject: Hi\r\n\r\nHello\r\n"
    )
    async with async_session_maker() as session:
        assert await email_service._process_email(session, msg) is True

    contacts = await _all_contacts(async_session_maker)
    assert len(contacts) == 1
    assert contacts[0].email == "customer@example.com"
    assert contacts[0].owner_set_at is not None
    assert await _outbox(async_session_maker) == []


async def test_autocount_new_contact_records_time_without_owner(
    async_session_maker, send_configured, monkeypatch
):
    """Guards AC4: an AutoCount-created contact has no owner but records the time,
    notify=False; a known customer is left with its time."""

    async def debtors(active_only):
        return [
            {"AccNo": "300-A001", "CompanyName": "Acme", "Phone1": PHONE},
            {"AccNo": "300-B001", "CompanyName": "Known", "Phone1": "60198765432"},
        ]

    monkeypatch.setattr(autocount_client, "get_all_debtors", debtors)
    await _seed(
        async_session_maker,
        Contact(
            id="c-known",
            name="Known",
            phone="60198765432",
            autocount_customer_code="300-B001",
            owner_set_at=T0,
        ),
    )
    async with async_session_maker() as session:
        await autocount_service._sync_customers(session)
        await session.commit()

    contacts = {c.autocount_customer_code: c for c in await _all_contacts(async_session_maker)}
    assert contacts["300-A001"].assigned_to is None
    assert contacts["300-A001"].owner_set_at is not None
    assert contacts["300-B001"].owner_set_at == T0
    assert await _outbox(async_session_maker) == []


# ---------------------------------------------------------------------------
# Reassigning in the contact edit (examples 7, 8, 9)
# ---------------------------------------------------------------------------


async def test_reassign_writes_one_notification(async_session_maker, send_configured, frozen_now):
    """Guards AC3 and example 7: the landing contact moved to S2 writes one outbox
    row with the number only, S2, the new time, attempts 0."""
    await _seed(
        async_session_maker,
        Contact(id="c1", name="C1", phone=PHONE, assigned_to="u-s1", owner_set_at=T0),
    )
    await _reassign(async_session_maker, "c1", "u-s2")

    contact = await _contact(async_session_maker, "c1")
    assert contact.assigned_to == "u-s2"
    assert contact.owner_set_at == NOW
    [row] = await _outbox(async_session_maker)
    assert row.contact_id == "c1"
    assert row.phone == PHONE
    assert row.bsuid is None
    assert row.owner_ref == "u-s2"
    assert row.owner_set_at == NOW
    assert row.attempts == 0
    assert row.next_attempt_at is not None
    assert row.created_at is not None


async def test_reassign_notifies_number_and_bsuid_separately(
    async_session_maker, send_configured, frozen_now
):
    """Guards AC3: one row per identity, each holding only that identity."""
    await _seed(
        async_session_maker,
        Contact(id="c1", name="C1", phone=PHONE, whatsapp_bsuid="MY.b1", assigned_to="u-s1"),
    )
    await _reassign(async_session_maker, "c1", "u-s2")

    rows = await _outbox(async_session_maker)
    assert len(rows) == 2
    assert {(r.phone, r.bsuid) for r in rows} == {(PHONE, None), (None, "MY.b1")}
    assert all(r.owner_ref == "u-s2" and r.owner_set_at == NOW for r in rows)


async def test_same_millisecond_twice_moves_time_by_one_ms(
    async_session_maker, send_configured, frozen_now
):
    """Guards AC1 (new time = max(now, old + 1 ms)) and example 8: two changes in the
    same millisecond are 1 ms apart and leave two rows, the later one S3."""
    await _seed(
        async_session_maker,
        Contact(id="c1", name="C1", phone=PHONE, assigned_to="u-s1", owner_set_at=T0),
    )
    await _reassign(async_session_maker, "c1", "u-s2")
    await _reassign(async_session_maker, "c1", "u-s3")

    contact = await _contact(async_session_maker, "c1")
    assert contact.assigned_to == "u-s3"
    assert contact.owner_set_at == NOW + timedelta(milliseconds=1)
    rows = await _outbox(async_session_maker)
    assert [(r.owner_ref, r.owner_set_at) for r in rows] == [
        ("u-s2", NOW),
        ("u-s3", NOW + timedelta(milliseconds=1)),
    ]


async def test_later_contact_with_same_number_is_not_notified(
    async_session_maker, send_configured, frozen_now
):
    """Guards AC2 (the number lands on the earliest created contact) and AC3, example 9
    first half: reassigning the later C2 changes only C2 and writes nothing."""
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
            assigned_to="u-s4",
            owner_set_at=T0,
            created_at=datetime(2026, 2, 1),
        ),
    )
    await _reassign(async_session_maker, "c2", "u-s3")

    c1 = await _contact(async_session_maker, "c1")
    c2 = await _contact(async_session_maker, "c2")
    assert (c1.assigned_to, c1.owner_set_at) == ("u-s2", T0)
    assert (c2.assigned_to, c2.owner_set_at) == ("u-s3", NOW)
    assert await _outbox(async_session_maker) == []


async def test_unnormalizable_number_notifies_by_bsuid(
    async_session_maker, send_configured, frozen_now
):
    """Guards AC2 (a number normalize_phone rejects is no identity) and AC3: only the
    BSUID row is written."""
    await _seed(
        async_session_maker,
        Contact(id="c1", name="C1", phone="12345", whatsapp_bsuid="MY.b1", assigned_to="u-s1"),
    )
    await _reassign(async_session_maker, "c1", "u-s2")

    [row] = await _outbox(async_session_maker)
    assert (row.phone, row.bsuid, row.owner_ref) == (None, "MY.b1", "u-s2")


async def test_no_identity_writes_nothing(async_session_maker, send_configured, frozen_now):
    """Guards AC3: no normalizable number and no BSUID, no row; the owner still changes."""
    await _seed(
        async_session_maker,
        Contact(id="c1", name="C1", phone="abc", assigned_to="u-s1"),
        Contact(id="c2", name="C2", assigned_to="u-s1"),
    )
    await _reassign(async_session_maker, "c1", "u-s2")
    await _reassign(async_session_maker, "c2", "u-s2")

    assert (await _contact(async_session_maker, "c1")).assigned_to == "u-s2"
    assert (await _contact(async_session_maker, "c2")).owner_set_at == NOW
    assert await _outbox(async_session_maker) == []


@pytest.mark.parametrize(
    ("url", "secret"), [("", "send-secret"), ("http://chatbot:8000", ""), ("", "")]
)
async def test_send_not_configured_writes_nothing(
    async_session_maker, monkeypatch, frozen_now, url, secret
):
    """Guards AC3: with CHATBOT_SEND_URL or CHATBOT_SEND_SECRET empty, no row; the
    owner and time are still written."""
    monkeypatch.setattr(settings, "chatbot_send_url", url)
    monkeypatch.setattr(settings, "chatbot_send_secret", secret)
    await _seed(
        async_session_maker,
        Contact(id="c1", name="C1", phone=PHONE, assigned_to="u-s1", owner_set_at=T0),
    )
    await _reassign(async_session_maker, "c1", "u-s2")

    contact = await _contact(async_session_maker, "c1")
    assert (contact.assigned_to, contact.owner_set_at) == ("u-s2", NOW)
    assert await _outbox(async_session_maker) == []


async def test_same_owner_does_not_call_set_owner(
    async_session_maker, send_configured, monkeypatch
):
    """Guards AC4: submitting the current owner again does not call set_owner, so the
    time stays and nothing is notified."""
    calls = []

    async def spy(*args, **kwargs):
        calls.append((args, kwargs))

    await _seed(
        async_session_maker,
        Contact(id="c1", name="C1", phone=PHONE, assigned_to="u-s1", owner_set_at=T0),
    )
    monkeypatch.setattr(owner_service, "set_owner", spy)
    await _reassign(async_session_maker, "c1", "u-s1", company="Acme Holdings")

    assert calls == []
    contact = await _contact(async_session_maker, "c1")
    assert (contact.company, contact.owner_set_at) == ("Acme Holdings", T0)
    assert await _outbox(async_session_maker) == []


async def test_reassign_with_new_number_notifies_new_number(
    async_session_maker, send_configured, frozen_now
):
    """Guards AC4: set_owner runs after the other fields, so the landing is worked out
    for the number as edited. Then, per CRM-TASK-108, the change of number moves the
    landings: the old number lands nowhere (null owner, 1 ms later) and the new one
    is notified again 1 ms after that."""
    await _seed(
        async_session_maker,
        Contact(id="c1", name="C1", phone=PHONE, assigned_to="u-s1"),
    )
    await _reassign(async_session_maker, "c1", "u-s2", phone="+60 19-876 5432")

    rows = await _outbox(async_session_maker)
    assert [(r.phone, r.owner_ref, r.owner_set_at) for r in rows] == [
        ("60198765432", "u-s2", NOW),
        (PHONE, None, NOW + timedelta(milliseconds=1)),
        ("60198765432", "u-s2", NOW + timedelta(milliseconds=2)),
    ]


async def test_time_set_by_another_session_is_overtaken(
    async_session_maker, send_configured, frozen_now
):
    """Guards AC1: the row is read again under the lock, so a time another session
    pushed past now after this one loaded the contact is still overtaken by 1 ms."""
    pushed = NOW + timedelta(hours=1)
    await _seed(
        async_session_maker,
        Contact(id="c1", name="C1", phone=PHONE, assigned_to="u-s1", owner_set_at=T0),
    )
    async with async_session_maker() as session:
        loaded = (await session.execute(select(Contact).where(Contact.id == "c1"))).scalar_one()
        assert loaded.owner_set_at == T0
        # Written behind this session's back: the loaded object still says T0.
        await session.execute(
            update(Contact)
            .where(Contact.id == "c1")
            .values(owner_set_at=pushed)
            .execution_options(synchronize_session=False)
        )
        assert loaded.owner_set_at == T0
        await contact_service.update_contact(session, "c1", {"assigned_to": "u-s2"}, _ADMIN)
        await session.commit()

    contact = await _contact(async_session_maker, "c1")
    assert contact.owner_set_at == pushed + timedelta(milliseconds=1)
    [row] = await _outbox(async_session_maker)
    assert row.owner_set_at == pushed + timedelta(milliseconds=1)


async def test_set_owner_on_new_contact_only_assigns(async_session_maker, frozen_now):
    """Guards AC1: before the first flush set_owner only assigns the two values and
    returns the time; nothing is written to the database."""
    async with async_session_maker() as session:
        contact = Contact(id=str(uuid.uuid4()), name="New")
        session.add(contact)
        set_at = await owner_service.set_owner(session, contact, "u-s1", notify=True)
        assert set_at == NOW
        assert (contact.assigned_to, contact.owner_set_at) == ("u-s1", NOW)
        assert contact in session.new
        await session.rollback()

    assert await _all_contacts(async_session_maker) == []


# ---------------------------------------------------------------------------
# Inbox refresh
# ---------------------------------------------------------------------------


async def test_new_contact_without_routing_does_not_refresh_inbox(
    async_session_maker, no_routing, published
):
    """Guards AC5: recording the time on a new contact is part of its insert, not an
    update, so the inbox is not refreshed."""
    await _seed(async_session_maker)
    published.clear()
    async with async_session_maker() as session:
        await contact_service.create_contact(
            session, {"name": "Acme", "assigned_to": "u-s1"}, _ADMIN
        )
        await session.commit()

    assert published == []


async def test_routing_assignment_and_reassign_still_refresh_inbox(
    async_session_maker, monkeypatch, published
):
    """Guards AC5: the routing assignment and the edit's change of owner still refresh
    the inbox, as before."""

    async def assign(db, contact):
        return "u-s2"

    monkeypatch.setattr(routing_service, "assign_contact", assign)
    await _seed(async_session_maker)
    published.clear()
    async with async_session_maker() as session:
        created = await contact_service.create_contact(session, {"name": "Acme"}, _ADMIN)
        await session.commit()
    assert len(published) == 1

    await _reassign(async_session_maker, created["id"], "u-s3")
    assert len(published) == 2
