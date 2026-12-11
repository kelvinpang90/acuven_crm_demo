"""A contact's owner and when it was set (docs/chatbot-workbench.md 4.2 to 4.4).

`set_owner` is the only place that writes `contacts.assigned_to` and
`owner_set_at`. The chatbot keeps, per visitor, only the owner with the newest
time, so every call moves the time forward: call it only when the owner really
changes, or where the design says to.

A visitor identity (normalised number or BSUID) lands on one contact; only a
change on that contact is worth telling the chatbot about. A write that moves
where an identity lands calls `reland`. Notifications go to
`chatbot_owner_outbox` in the caller's transaction; sending them is someone
else's job. Changes are flushed, not committed.

This module imports no other service, so the event service can use the landing
lookups from here without an import cycle.
"""

from collections.abc import Iterable
from datetime import datetime, timedelta
from typing import Optional

from sqlalchemy import func, inspect, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models.chatbot_owner_outbox import ChatbotOwnerOutbox
from app.models.contact import Contact
from app.utils.phone import normalize_phone

_ONE_MS = timedelta(milliseconds=1)


def _now_ms() -> datetime:
    """Naive UTC now, cut to the millisecond like the owner_set_at column."""
    now = datetime.utcnow()
    return now.replace(microsecond=now.microsecond // 1000 * 1000)


# ---------------------------------------------------------------------------
# Where an identity lands (4.3)
# ---------------------------------------------------------------------------


async def contact_by_phone(db: AsyncSession, phone: str) -> Optional[Contact]:
    """Earliest created live contact with this number (P2); ties go to the
    smallest id."""
    result = await db.execute(
        select(Contact)
        .where(Contact.phone == phone, Contact.deleted_at.is_(None))
        .order_by(Contact.created_at.asc(), Contact.id.asc())
        .limit(1)
    )
    return result.scalars().first()


async def contact_by_bsuid(db: AsyncSession, bsuid: str) -> Optional[Contact]:
    result = await db.execute(
        select(Contact)
        .where(Contact.whatsapp_bsuid == bsuid, Contact.deleted_at.is_(None))
        .limit(1)
    )
    return result.scalars().first()


def _send_configured() -> bool:
    return bool(settings.chatbot_send_url) and bool(settings.chatbot_send_secret)


async def _landing(
    db: AsyncSession, phone: Optional[str], bsuid: Optional[str]
) -> Optional[Contact]:
    if phone is not None:
        return await contact_by_phone(db, phone)
    return await contact_by_bsuid(db, bsuid)


def _add_notification(
    db: AsyncSession,
    contact_id: str,
    phone: Optional[str],
    bsuid: Optional[str],
    owner_ref: Optional[str],
    owner_set_at: datetime,
) -> None:
    now = datetime.utcnow()
    db.add(
        ChatbotOwnerOutbox(
            contact_id=contact_id,
            phone=phone,
            bsuid=bsuid,
            owner_ref=owner_ref,
            owner_set_at=owner_set_at,
            attempts=0,
            next_attempt_at=now,
            created_at=now,
        )
    )


async def _notify_landings(db: AsyncSession, contact: Contact, owner_set_at: datetime) -> None:
    """One outbox row for each identity of `contact` that lands on it (4.3 rule 1,
    4.4). A number that cannot be normalized is no identity."""
    if not _send_configured():
        return
    phone = normalize_phone(contact.phone)
    bsuid = contact.whatsapp_bsuid or None
    for identity_phone, identity_bsuid in ((phone, None), (None, bsuid)):
        if identity_phone is None and identity_bsuid is None:
            continue
        landing = await _landing(db, identity_phone, identity_bsuid)
        if landing is None or landing.id != contact.id:
            continue
        _add_notification(
            db, landing.id, identity_phone, identity_bsuid, contact.assigned_to, owner_set_at
        )


# ---------------------------------------------------------------------------
# Setting the owner (4.2)
# ---------------------------------------------------------------------------


async def _lock(db: AsyncSession, contact: Contact) -> None:
    """SELECT ... FOR UPDATE and read the row again (SQLite ignores the lock)."""
    # Pending changes first: populate_existing would otherwise drop them.
    await db.flush()
    await db.execute(
        select(Contact)
        .where(Contact.id == contact.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )


async def set_owner(
    db: AsyncSession,
    contact: Contact,
    owner_id: Optional[str],
    *,
    notify: bool,
    not_before: Optional[datetime] = None,
) -> datetime:
    """Write `owner_id` and a new owner_set_at on `contact`; return the new time.

    A contact not yet in the database (before its first flush) only gets the
    two values: nothing to lock, no earlier time, and no flush, so creating it
    is still a single insert. Otherwise the row is locked and read again and
    the new time is the latest of now, the locked value plus 1 ms (M-7) and
    `not_before`, so it never goes back even when another session moved it
    meanwhile.

    With `notify`, writes the outbox rows of 4.3 rule 1 in the same transaction.
    """
    if not inspect(contact).has_identity:
        set_at = _now_ms()
        contact.assigned_to = owner_id
        contact.owner_set_at = set_at
        return set_at

    await _lock(db, contact)
    set_at = _now_ms()
    previous = contact.owner_set_at
    if previous is not None and previous + _ONE_MS > set_at:
        set_at = previous + _ONE_MS
    if not_before is not None and not_before > set_at:
        set_at = not_before
    contact.assigned_to = owner_id
    contact.owner_set_at = set_at
    if notify:
        await _notify_landings(db, contact, set_at)
    await db.flush()
    return set_at


# ---------------------------------------------------------------------------
# When a landing moves (4.3 rule 2; section 17 item 6)
# ---------------------------------------------------------------------------

_LANDING_TRIES = 3


async def _settled_landing(
    db: AsyncSession, phone: Optional[str], bsuid: Optional[str]
) -> Optional[Contact]:
    """The identity's landing, locked and checked again: if it was deleted or
    another contact took over meanwhile, look again, at most three times; still
    moving after that, the last answer stands."""
    landing = await _landing(db, phone, bsuid)
    for _ in range(_LANDING_TRIES):
        if landing is None:
            return None
        await _lock(db, landing)
        # The lookup skips deleted contacts, so this also checks it is still live.
        again = await _landing(db, phone, bsuid)
        if again is not None and again.id == landing.id:
            return landing
        landing = again
    return landing


async def _latest_holder_time(
    db: AsyncSession, phone: Optional[str], bsuid: Optional[str]
) -> Optional[datetime]:
    """The newest owner_set_at among the live contacts holding the identity."""
    holds = Contact.phone == phone if phone is not None else Contact.whatsapp_bsuid == bsuid
    result = await db.execute(
        select(func.max(Contact.owner_set_at)).where(holds, Contact.deleted_at.is_(None))
    )
    return result.scalar()


async def reland(
    db: AsyncSession,
    changed: Contact,
    identities: Iterable[tuple[Optional[str], Optional[str]]],
) -> None:
    """After a write that may move where identities land, give each new landing
    a newer time and notify it.

    `changed` is the contact the write touched (X); its own time t is pushed
    first and its owner is left alone. `identities` are (normalized number,
    None) or (None, BSUID) pairs; a pair with neither is skipped. An identity
    landing on Y (possibly X) pushes Y past t and past every live holder of the
    identity, so the new time is newer than whatever the chatbot holds for it,
    and writes Y's owner with that time. An identity landing nowhere writes a
    null owner at t.
    """
    changed_at = await set_owner(db, changed, changed.assigned_to, notify=False)
    for phone, bsuid in identities:
        if phone is None and bsuid is None:
            continue
        landing = await _settled_landing(db, phone, bsuid)
        if landing is None:
            if _send_configured():
                _add_notification(db, changed.id, phone, bsuid, None, changed_at)
            continue
        latest = changed_at
        held = await _latest_holder_time(db, phone, bsuid)
        if held is not None and held > latest:
            latest = held
        set_at = await set_owner(
            db, landing, landing.assigned_to, notify=False, not_before=latest + _ONE_MS
        )
        if _send_configured():
            _add_notification(db, landing.id, phone, bsuid, landing.assigned_to, set_at)
    await db.flush()
