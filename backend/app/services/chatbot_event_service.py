"""Handling of ai_chatbot_demo conversation events (docs/chatbot-events.md
sections 5 and 9.1, 9.4; docs/chatbot-workbench.md 3.2 and 3.3).

Business rules only: the entry point takes plain, already validated values,
never the API layer's request models, and makes no outbound requests. Changes
are flushed, not committed; the caller's session commits them.

Each handler returns one of the results the endpoint answers with:
`stored`, `duplicate` or `ignored`.
"""

import logging
import uuid
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.contact import Contact
from app.models.deal import Deal
from app.models.message import Message
from app.services import owner_service, routing_service
from app.utils.phone import normalize_phone

STORED = "stored"
DUPLICATE = "duplicate"
IGNORED = "ignored"

logger = logging.getLogger(__name__)

MESSAGE_EVENTS = (
    "customer_message",
    "ai_reply",
    "console_reply",
    "workbench_reply",
    "phone_reply",
)
_AUTHOR_KIND = {
    "customer_message": "customer",
    "ai_reply": "ai",
    "console_reply": "console",
    "workbench_reply": "workbench",
    "phone_reply": "phone",
}
# Replies sent from the chatbot workbench or the WhatsApp phone app: they carry the
# CRM user who replied and, optionally, the template used (docs/chatbot-workbench.md 3.3).
_REPLY_EVENTS = ("workbench_reply", "phone_reply")

# The chatbot side of a message's sender / recipient fields.
CHATBOT_PARTY = "ai_chatbot_demo"

CONTACT_NAME_MAX = 100
DELIVERY_ERROR_MAX = 300

# Delivery statuses only move up this order. `failed` sits outside it: it may
# replace no status, `sent` or `delivered`, and nothing replaces it (9.4).
_DELIVERY_RANK = {None: 0, "sent": 1, "delivered": 2, "read": 3}
_FAILED_REPLACES = (None, "sent", "delivered")


def _whole_seconds(value: datetime) -> datetime:
    """Messages store created_at to the second; drop the fraction instead of letting
    MySQL round it up, so a purge `before` never misses a copy the chatbot has
    already deleted (docs/chatbot-workbench.md 3.4)."""
    return value.replace(microsecond=0)


def to_naive_utc(value: Optional[datetime]) -> Optional[datetime]:
    """Naive UTC, the shape every datetime column here stores. A naive input
    is taken to be UTC already."""
    if value is None or value.tzinfo is None:
        return value
    return value.astimezone(timezone.utc).replace(tzinfo=None)


async def process_event(
    db: AsyncSession,
    *,
    event_type: str,
    occurred_at: datetime,
    phone: Optional[str] = None,
    bsuid: Optional[str] = None,
    profile_name: Optional[str] = None,
    wa_message_id: Optional[str] = None,
    body: Optional[str] = None,
    bot_id: Optional[str] = None,
    handover_active: Optional[bool] = None,
    handover_expires_at: Optional[datetime] = None,
    status: Optional[str] = None,
    error_code: Optional[str] = None,
    error_title: Optional[str] = None,
    conversation_ref: Optional[str] = None,
    crm_user_ref: Optional[str] = None,
    template_name: Optional[str] = None,
    template_language: Optional[str] = None,
) -> str:
    """Apply one event. Fields a type doesn't use are ignored.

    `conversation_ref`, `crm_user_ref` and the template are already validated by
    the API layer: a valid value or None (docs/chatbot-workbench.md M-11)."""
    if event_type in MESSAGE_EVENTS:
        return await store_message(
            db,
            event_type=event_type,
            occurred_at=occurred_at,
            phone=phone,
            bsuid=bsuid,
            profile_name=profile_name,
            wa_message_id=wa_message_id,
            body=body,
            bot_id=bot_id,
            conversation_ref=conversation_ref,
            crm_user_ref=crm_user_ref,
            template_name=template_name,
            template_language=template_language,
        )
    if event_type == "handover_changed":
        return await update_handover(
            db,
            occurred_at=occurred_at,
            phone=phone,
            bsuid=bsuid,
            active=bool(handover_active),
            expires_at=handover_expires_at,
            conversation_ref=conversation_ref,
        )
    if event_type == "delivery_status":
        return await update_delivery_status(
            db,
            wa_message_id=wa_message_id,
            status=status,
            error_code=error_code,
            error_title=error_title,
        )
    raise ValueError(f"unknown chatbot event type: {event_type!r}")


# ---------------------------------------------------------------------------
# Finding the contact
# ---------------------------------------------------------------------------


async def _find_contact(
    db: AsyncSession, phone: Optional[str], bsuid: Optional[str]
) -> Optional[Contact]:
    """Section 5 steps 1 and 2 without changing anything. `phone` is already
    normalized (or None). Where a number or BSUID lands is owner_service's, as
    owner notifications follow the same landing (docs/chatbot-workbench.md 4.3)."""
    contact = await owner_service.contact_by_phone(db, phone) if phone else None
    if contact is None and bsuid:
        contact = await owner_service.contact_by_bsuid(db, bsuid)
    return contact


async def response_owner(
    db: AsyncSession, phone: Optional[str], bsuid: Optional[str]
) -> Optional[tuple[Optional[str], datetime]]:
    """The owner and owner_set_at an event's answer carries (docs/chatbot-workbench.md
    4.5): the visitor's contact found the way events find it, only finding, never
    creating or filling in. A contact without a time (the deployment gap of 4.1)
    gets one now, its owner unchanged and nobody notified. None when no live
    contact is found."""
    contact = await _find_contact(db, normalize_phone(phone), bsuid or None)
    if contact is None:
        return None
    if contact.owner_set_at is None:
        await owner_service.set_owner(db, contact, contact.assigned_to, notify=False)
    return contact.assigned_to, contact.owner_set_at


async def _release_bsuid_from_deleted(db: AsyncSession, bsuid: str) -> None:
    """The unique index on whatsapp_bsuid also covers soft-deleted contacts;
    take the BSUID off them before a live contact uses it (9.1)."""
    await db.execute(
        update(Contact)
        .where(Contact.whatsapp_bsuid == bsuid, Contact.deleted_at.is_not(None))
        .values(whatsapp_bsuid=None)
        .execution_options(synchronize_session="fetch")
    )


async def _find_or_create_contact(
    db: AsyncSession,
    phone: Optional[str],
    bsuid: Optional[str],
    profile_name: Optional[str],
) -> Contact:
    """Section 5 "找联系人" for message events. `phone` is already normalized
    (or None); at least one of `phone` and `bsuid` is set."""
    contact = await owner_service.contact_by_phone(db, phone) if phone else None
    if contact is not None:
        # Fill in the BSUID unless another live contact already holds it.
        if (
            bsuid
            and not contact.whatsapp_bsuid
            and await owner_service.contact_by_bsuid(db, bsuid) is None
        ):
            await _release_bsuid_from_deleted(db, bsuid)
            contact.whatsapp_bsuid = bsuid
            await db.flush()
            # The BSUID now lands here (docs/chatbot-workbench.md 4.3 rule 2).
            await owner_service.reland(db, contact, [(None, bsuid)])
        return contact

    if bsuid:
        contact = await owner_service.contact_by_bsuid(db, bsuid)
        if contact is not None:
            # The visitor has shared their number since.
            if phone and not contact.phone:
                contact.phone = phone
                await db.flush()
                await owner_service.reland(db, contact, [(phone, None)])
            return contact
        await _release_bsuid_from_deleted(db, bsuid)

    contact = Contact(
        id=str(uuid.uuid4()),
        name=(profile_name or phone or bsuid)[:CONTACT_NAME_MAX],
        phone=phone,
        whatsapp_bsuid=bsuid,
    )
    await owner_service.set_owner(db, contact, None, notify=False)
    db.add(contact)
    await db.flush()
    assigned = await routing_service.assign_contact(db, contact)
    if assigned:
        await owner_service.set_owner(db, contact, assigned, notify=False)
    db.add(
        Deal(
            id=str(uuid.uuid4()),
            contact_id=contact.id,
            status="lead",
            priority="mid",
            amount=0.0,
            assigned_to=contact.assigned_to,
        )
    )
    await db.flush()
    return contact


async def _record_conversation_ref(
    db: AsyncSession, contact: Contact, conversation_ref: Optional[str]
) -> None:
    """Keep the contact's latest conversation ref (docs/chatbot-workbench.md 3.2).

    The first time a contact gets one, its earlier chatbot copies -- WhatsApp
    messages with an author_kind and no ref -- get it too, so the chatbot can later
    delete them by it. Messages without an author_kind predate the chatbot and are
    not copies; they are left alone. A later, different ref backfills nothing."""
    if not conversation_ref:
        return
    if contact.wa_conversation_ref is None:
        await db.execute(
            update(Message)
            .where(
                Message.contact_id == contact.id,
                Message.channel == "whatsapp",
                Message.author_kind.is_not(None),
                Message.conversation_ref.is_(None),
            )
            .values(conversation_ref=conversation_ref)
            .execution_options(synchronize_session="fetch")
        )
    contact.wa_conversation_ref = conversation_ref
    await db.flush()


# ---------------------------------------------------------------------------
# Event handlers
# ---------------------------------------------------------------------------


async def store_message(
    db: AsyncSession,
    *,
    event_type: str,
    occurred_at: datetime,
    phone: Optional[str],
    bsuid: Optional[str],
    profile_name: Optional[str],
    wa_message_id: str,
    body: str,
    bot_id: Optional[str] = None,
    conversation_ref: Optional[str] = None,
    crm_user_ref: Optional[str] = None,
    template_name: Optional[str] = None,
    template_language: Optional[str] = None,
) -> str:
    """customer_message / ai_reply / console_reply / workbench_reply / phone_reply."""
    if event_type not in MESSAGE_EVENTS:
        raise ValueError(f"not a message event: {event_type!r}")

    existing = await db.execute(select(Message.id).where(Message.external_id == wa_message_id))
    if existing.scalar_one_or_none() is not None:
        return DUPLICATE

    # A number that cannot be normalized counts as no number.
    phone = normalize_phone(phone)
    bsuid = bsuid or None
    if phone is None and bsuid is None:
        return IGNORED

    contact = await _find_or_create_contact(db, phone, bsuid, profile_name)
    visitor = phone or bsuid

    inbound = event_type == "customer_message"
    reply = event_type in _REPLY_EVENTS
    # The template is stored only when both parts are there (3.3).
    has_template = reply and bool(template_name) and bool(template_language)
    db.add(
        Message(
            id=str(uuid.uuid4()),
            contact_id=contact.id,
            channel="whatsapp",
            direction="inbound" if inbound else "outbound",
            sender_id=visitor if inbound else CHATBOT_PARTY,
            recipient_id=CHATBOT_PARTY if inbound else visitor,
            body=body,
            external_id=wa_message_id,
            is_read=not inbound,
            assigned_to=contact.assigned_to,
            sent_by=crm_user_ref if reply else None,
            author_kind=_AUTHOR_KIND[event_type],
            bot_id=bot_id if event_type == "ai_reply" else None,
            template_name=template_name if has_template else None,
            template_language=template_language if has_template else None,
            conversation_ref=conversation_ref,
            created_at=_whole_seconds(to_naive_utc(occurred_at)),
        )
    )
    await db.flush()
    await _record_conversation_ref(db, contact, conversation_ref)
    return STORED


async def store_agent_reply(
    db: AsyncSession,
    *,
    crm_message_id: str,
    wa_message_id: str,
    body: str,
    conversation_ref: Optional[str] = None,
) -> str:
    """Confirm a CRM-originated agent message from its chatbot callback.

    The event router has already validated the event shape.  ``body`` is
    deliberately unused: this callback confirms the durable CRM message and
    must never overwrite the text the agent originally sent. A conversation ref
    fills in the message's own ref when it has none (docs/chatbot-workbench.md 3.2).
    """
    del body
    result = await db.execute(select(Message).where(Message.id == crm_message_id))
    message = result.scalar_one_or_none()
    if message is None or message.author_kind != "agent":
        return IGNORED
    if message.external_id == wa_message_id:
        return DUPLICATE
    if message.external_id is not None:
        logger.warning(
            "agent_reply external id conflicts with CRM message",
            extra={"crm_message_id": crm_message_id, "wa_message_id": wa_message_id},
        )
        return IGNORED

    occupied = await db.execute(
        select(Message.id).where(
            Message.external_id == wa_message_id,
            Message.id != crm_message_id,
        )
    )
    if occupied.scalar_one_or_none() is not None:
        return DUPLICATE

    message.external_id = wa_message_id
    if conversation_ref and message.conversation_ref is None:
        message.conversation_ref = conversation_ref
    if message.delivery_status is None:
        message.delivery_status = "sent"
    await db.flush()
    return STORED


async def update_handover(
    db: AsyncSession,
    *,
    occurred_at: datetime,
    phone: Optional[str],
    bsuid: Optional[str],
    active: bool,
    expires_at: Optional[datetime],
    conversation_ref: Optional[str] = None,
) -> str:
    """handover_changed: only finds the contact, never creates or fills it in. The
    conversation ref is recorded even when the event is too old to apply: it is
    about the conversation, not the takeover state."""
    contact = await _find_contact(db, normalize_phone(phone), bsuid or None)
    if contact is None:
        return IGNORED
    await _record_conversation_ref(db, contact, conversation_ref)

    occurred_at = to_naive_utc(occurred_at)
    # A replayed older event must not overwrite a newer state.
    last = contact.wa_handover_updated_at
    if last is not None and occurred_at < last:
        return IGNORED

    contact.wa_handover_active = active
    contact.wa_handover_expires_at = to_naive_utc(expires_at) if active else None
    contact.wa_handover_updated_at = occurred_at
    await db.flush()
    return STORED


async def write_response_handover(
    db: AsyncSession,
    *,
    contact_id: str,
    occurred_at: datetime,
    active: bool,
    expires_at: Optional[datetime],
) -> str:
    """Write a synchronous chatbot response's handover state.

    Response writes do not share the event queue's arrival ordering. They only
    win when their timestamp is strictly newer; ``update_handover`` deliberately
    retains its existing equal-timestamp behaviour for queued events.
    """
    occurred_at = to_naive_utc(occurred_at)
    result = await db.execute(
        update(Contact)
        .where(
            Contact.id == contact_id,
            or_(
                Contact.wa_handover_updated_at.is_(None),
                Contact.wa_handover_updated_at < occurred_at,
            ),
        )
        .values(
            wa_handover_active=active,
            wa_handover_expires_at=to_naive_utc(expires_at) if active else None,
            wa_handover_updated_at=occurred_at,
        )
        .execution_options(synchronize_session="fetch")
    )
    if result.rowcount != 1:
        return IGNORED
    await db.flush()
    return STORED


def _status_may_replace(current: Optional[str], new: str) -> bool:
    if new != "failed" and (new is None or new not in _DELIVERY_RANK):
        raise ValueError(f"unknown delivery status: {new!r}")
    if current == "failed":
        return False
    if new == "failed":
        return current in _FAILED_REPLACES
    return _DELIVERY_RANK[new] > _DELIVERY_RANK[current]


def _delivery_error(error_code, error_title) -> Optional[str]:
    parts = [str(p) for p in (error_code, error_title) if p is not None and str(p) != ""]
    return " ".join(parts)[:DELIVERY_ERROR_MAX] or None


async def update_delivery_status(
    db: AsyncSession,
    *,
    wa_message_id: str,
    status: str,
    error_code=None,
    error_title: Optional[str] = None,
) -> str:
    """delivery_status: statuses only move up; `failed` is final."""
    result = await db.execute(select(Message).where(Message.external_id == wa_message_id))
    message = result.scalar_one_or_none()
    if message is None:
        return IGNORED

    if not _status_may_replace(message.delivery_status, status):
        return IGNORED

    message.delivery_status = status
    if status == "failed":
        message.delivery_error = _delivery_error(error_code, error_title)
    await db.flush()
    return STORED
