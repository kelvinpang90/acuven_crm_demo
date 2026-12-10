"""The chatbot deletes a conversation's messages: delete CRM's copies too
(docs/chatbot-workbench.md 3.4, LINK 6.5 and L-11).

Business rules only: the entry point takes plain, already parsed values and
makes no outbound requests. Changes are flushed, not committed; the caller's
session commits them.

Only copies go: messages pushed by the chatbot, found by conversation ref or,
for copies stored before refs existed, by the visitor. Contacts, deals, tasks,
activities, ai_requests and everything else CRM made itself stay.
"""

from datetime import datetime
from typing import Optional

from sqlalchemy import and_, delete, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.conversation_triage import ConversationTriage
from app.models.message import Message
from app.services.chatbot_event_service import IGNORED, STORED, to_naive_utc
from app.utils.phone import normalize_phone


async def purge_messages(
    db: AsyncSession,
    *,
    conversation_ref: Optional[str],
    before: Optional[datetime],
    phone: Optional[str] = None,
    bsuid: Optional[str] = None,
) -> str:
    """messages_purged. Returns `stored` when something was deleted, else `ignored`.

    - `conversation_ref`: a valid ref or None (step 1 is skipped when None).
    - `before`: delete only messages strictly older than it, cut to whole seconds;
      None means no time limit.
    - `phone` / `bsuid`: the visitor as received; a number that cannot be
      normalized counts as none, and with neither step 2 is skipped.
    """
    copies = []

    # Step 1: by conversation ref, whatever the contact's state.
    if conversation_ref:
        copies.append(Message.conversation_ref == conversation_ref)

    # Step 2: copies from before refs, by the visitor side of the message. Events
    # store the normalized number there (the BSUID when there is no number).
    visitors = [v for v in (normalize_phone(phone), bsuid or None) if v]
    if visitors:
        copies.append(
            and_(
                Message.conversation_ref.is_(None),
                Message.channel == "whatsapp",
                Message.author_kind.is_not(None),
                or_(
                    and_(Message.direction == "inbound", Message.sender_id.in_(visitors)),
                    and_(Message.direction == "outbound", Message.recipient_id.in_(visitors)),
                ),
            )
        )

    if not copies:
        return IGNORED

    where = or_(*copies)
    if before is not None:
        cutoff = to_naive_utc(before).replace(microsecond=0)
        where = and_(where, Message.created_at < cutoff)

    rows = (await db.execute(select(Message.id, Message.contact_id).where(where))).all()
    if not rows:
        return IGNORED

    # The ids are already known, so the session needs no extra lookup to sync; the
    # caller's request session holds no loaded messages or triage rows.
    await db.execute(
        delete(Message)
        .where(Message.id.in_([row.id for row in rows]))
        .execution_options(synchronize_session=False)
    )

    # Step 3: intent and urgency come from the latest messages; with some of them
    # gone the tags can't be trusted. The customer's next message recomputes them.
    contact_ids = {row.contact_id for row in rows if row.contact_id}
    if contact_ids:
        await db.execute(
            delete(ConversationTriage)
            .where(ConversationTriage.contact_id.in_(contact_ids))
            .execution_options(synchronize_session=False)
        )

    await db.flush()
    return STORED
