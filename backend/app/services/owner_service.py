"""A contact's owner and when it was set (docs/chatbot-workbench.md 4.2 to 4.4).

`set_owner` is the only place that writes `contacts.assigned_to` and
`owner_set_at`. The chatbot keeps, per visitor, only the owner with the newest
time, so every call moves the time forward: call it only when the owner really
changes, or where the design says to.

A visitor identity (normalised number or BSUID) lands on one contact; only a
change on that contact is worth telling the chatbot about. Notifications go to
`chatbot_owner_outbox` in the caller's transaction; sending them is someone
else's job. Changes are flushed, not committed.

This module imports no other service, so the event service can use the landing
lookups from here without an import cycle.
"""

from datetime import datetime, timedelta
from typing import Optional

from sqlalchemy import inspect, select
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


async def _notify_landings(db: AsyncSession, contact: Contact, owner_set_at: datetime) -> None:
    """One outbox row for each identity of `contact` that lands on it (4.3 rule 1,
    4.4). A number that cannot be normalized is no identity."""
    if not _send_configured():
        return
    phone = normalize_phone(contact.phone)
    bsuid = contact.whatsapp_bsuid or None
    now = datetime.utcnow()
    for identity_phone, identity_bsuid in ((phone, None), (None, bsuid)):
        if identity_phone is not None:
            landing = await contact_by_phone(db, identity_phone)
        elif identity_bsuid is not None:
            landing = await contact_by_bsuid(db, identity_bsuid)
        else:
            continue
        if landing is None or landing.id != contact.id:
            continue
        db.add(
            ChatbotOwnerOutbox(
                contact_id=landing.id,
                phone=identity_phone,
                bsuid=identity_bsuid,
                owner_ref=contact.assigned_to,
                owner_set_at=owner_set_at,
                attempts=0,
                next_attempt_at=now,
                created_at=now,
            )
        )


# ---------------------------------------------------------------------------
# Setting the owner (4.2)
# ---------------------------------------------------------------------------


async def set_owner(
    db: AsyncSession, contact: Contact, owner_id: Optional[str], *, notify: bool
) -> datetime:
    """Write `owner_id` and a new owner_set_at on `contact`; return the new time.

    A contact not yet in the database (before its first flush) only gets the
    two values: nothing to lock, no earlier time, and no flush, so creating it
    is still a single insert. Otherwise the row is locked and read again
    (SELECT ... FOR UPDATE; SQLite ignores the lock) and the new time is the
    later of now and the locked value plus 1 ms (M-7), so it never goes back
    even when another session moved it meanwhile.

    With `notify`, writes the outbox rows of 4.3 rule 1 in the same transaction.
    """
    if not inspect(contact).has_identity:
        set_at = _now_ms()
        contact.assigned_to = owner_id
        contact.owner_set_at = set_at
        return set_at

    # Pending changes first: populate_existing would otherwise drop them.
    await db.flush()
    await db.execute(
        select(Contact)
        .where(Contact.id == contact.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    set_at = _now_ms()
    previous = contact.owner_set_at
    if previous is not None and previous + _ONE_MS > set_at:
        set_at = previous + _ONE_MS
    contact.assigned_to = owner_id
    contact.owner_set_at = set_at
    if notify:
        await _notify_landings(db, contact, set_at)
    await db.flush()
    return set_at
