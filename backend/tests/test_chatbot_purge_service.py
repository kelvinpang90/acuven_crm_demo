"""CRM-TASK-102: deleting CRM's copies when the chatbot purges a conversation
(docs/chatbot-workbench.md 3.4).

Every test guards AC5 (the purge rules); the ones tied to design section 12 say which
example they follow.
"""

from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import func, select

from app.models.activity import Activity
from app.models.ai_request import AiRequest
from app.models.contact import Contact
from app.models.conversation_triage import ConversationTriage
from app.models.deal import Deal
from app.models.message import Message
from app.models.task import Task
from app.services import chatbot_purge_service

PHONE = "60123456789"
OTHER_PHONE = "60198765432"
BSUID = "MY.visitor-1"
CHATBOT = "ai_chatbot_demo"


def _msg(message_id: str, created_at: datetime, **kwargs) -> Message:
    """A chatbot copy from the visitor PHONE to contact c1 unless overridden."""
    direction = kwargs.pop("direction", "inbound")
    visitor = kwargs.pop("visitor", PHONE)
    kwargs.setdefault("contact_id", "c1")
    kwargs.setdefault("channel", "whatsapp")
    kwargs.setdefault("author_kind", "customer" if direction == "inbound" else "ai")
    return Message(
        id=message_id,
        direction=direction,
        sender_id=visitor if direction == "inbound" else CHATBOT,
        recipient_id=CHATBOT if direction == "inbound" else visitor,
        body="text",
        created_at=created_at,
        **kwargs,
    )


def _triage(contact_id: str) -> ConversationTriage:
    return ConversationTriage(
        contact_id=contact_id, intent="inquiry", urgency="normal", message_id="m-x"
    )


async def _seed(maker, *rows) -> None:
    async with maker() as session:
        session.add_all(rows)
        await session.commit()


async def _purge(maker, **kwargs) -> str:
    kwargs.setdefault("conversation_ref", None)
    kwargs.setdefault("before", None)
    async with maker() as session:
        result = await chatbot_purge_service.purge_messages(session, **kwargs)
        await session.commit()
    return result


async def _message_ids(maker) -> set[str]:
    async with maker() as session:
        return set((await session.execute(select(Message.id))).scalars().all())


async def _triaged(maker) -> set[str]:
    async with maker() as session:
        return set((await session.execute(select(ConversationTriage.contact_id))).scalars())


async def _count(maker, model) -> int:
    async with maker() as session:
        return (await session.execute(select(func.count()).select_from(model))).scalar_one()


async def test_purge_by_ref_before_a_time_keeps_crm_records(async_session_maker):
    """AC5 / design section 12 example 5: messages with ref 501 older than `before` go, newer
    ones stay; the contact's triage goes; the contact, deal, task, activity and ai_request
    stay. A replay deletes nothing and is ignored."""
    day = datetime(2026, 11, 1)
    await _seed(
        async_session_maker,
        Contact(id="c1", name="C1", phone=PHONE, wa_conversation_ref="501"),
        Deal(id="d1", contact_id="c1"),
        Task(id="t1", title="Call back", contact_id="c1"),
        Activity(id="a1", contact_id="c1", user_id="u1", type="WhatsApp", deal_id="d1"),
        AiRequest(id="r1", contact_id="c1", feature="triage", outcome="ok"),
        _triage("c1"),
        _msg("m-nov", day, conversation_ref="501"),
        _msg("m-late-nov", datetime(2026, 11, 30, 23, 59, 59), conversation_ref="501"),
        _msg("m-dec", datetime(2026, 12, 9, 15, 0, 0), conversation_ref="501"),
    )
    before = datetime(2026, 12, 1, tzinfo=timezone.utc)

    result = await _purge(async_session_maker, conversation_ref="501", before=before)

    assert result == "stored"
    assert await _message_ids(async_session_maker) == {"m-dec"}
    assert await _triaged(async_session_maker) == set()
    for model in (Contact, Deal, Task, Activity, AiRequest):
        assert await _count(async_session_maker, model) == 1, model.__name__

    assert await _purge(async_session_maker, conversation_ref="501", before=before) == "ignored"
    assert await _message_ids(async_session_maker) == {"m-dec"}


async def test_purge_copies_without_ref_by_visitor(async_session_maker):
    """AC5 / design section 12 example 6: with before null, all messages with ref 777 go,
    and so do ref-less copies under a soft-deleted contact on the same number, matched on
    sender_id (inbound) and recipient_id (outbound) after normalizing the number."""
    t = datetime(2026, 10, 20, 9, 0, 0)
    await _seed(
        async_session_maker,
        Contact(id="c0", name="C0", phone=PHONE, deleted_at=t),
        Contact(id="c1", name="C1", phone=PHONE, wa_conversation_ref="777"),
        _msg("m-in", t, contact_id="c0"),
        _msg("m-out", t, contact_id="c0", direction="outbound"),
        _msg("m-777", t + timedelta(days=40), conversation_ref="777"),
    )

    result = await _purge(
        async_session_maker, conversation_ref="777", before=None, phone="+60 12-345 6789"
    )

    assert result == "stored"
    assert await _message_ids(async_session_maker) == set()
    assert await _count(async_session_maker, Contact) == 2


async def test_unnormalizable_phone_falls_back_to_bsuid(async_session_maker):
    """AC5: a number that can't be normalized counts as none; the BSUID still finds the
    visitor's ref-less copies, and a copy stored under the raw text is not matched."""
    t = datetime(2026, 10, 20, 9, 0, 0)
    await _seed(
        async_session_maker,
        _msg("m-bsuid", t, visitor=BSUID),
        _msg("m-raw", t, visitor="not a number"),
    )
    result = await _purge(
        async_session_maker, conversation_ref=None, phone="not a number", bsuid=BSUID
    )
    assert result == "stored"
    assert await _message_ids(async_session_maker) == {"m-raw"}


async def test_ref_step_reaches_soft_deleted_contacts(async_session_maker):
    """AC5: step 1 ignores whether the contact is deleted; its triage goes too."""
    t = datetime(2026, 10, 20, 9, 0, 0)
    await _seed(
        async_session_maker,
        Contact(id="c0", name="C0", phone=PHONE, deleted_at=t),
        _msg("m-deleted-contact", t, contact_id="c0", conversation_ref="501"),
        _triage("c0"),
    )
    assert await _purge(async_session_maker, conversation_ref="501") == "stored"
    assert await _message_ids(async_session_maker) == set()
    assert await _triaged(async_session_maker) == set()
    assert await _count(async_session_maker, Contact) == 1


async def test_purge_by_bsuid(async_session_maker):
    """AC5: a BSUID-only visitor's ref-less copies are found by the BSUID."""
    t = datetime(2026, 10, 20, 9, 0, 0)
    await _seed(
        async_session_maker,
        _msg("m-in", t, visitor=BSUID),
        _msg("m-out", t, visitor=BSUID, direction="outbound"),
        _msg("m-phone", t),
    )
    assert await _purge(async_session_maker, conversation_ref=None, bsuid=BSUID) == "stored"
    assert await _message_ids(async_session_maker) == {"m-phone"}


async def test_purge_leaves_non_copies_and_other_visitors(async_session_maker):
    """AC5: by visitor, only ref-less WhatsApp copies with an author_kind go. Messages from
    before the chatbot (author_kind NULL), email, messages that already carry another
    ref, the visitor's number as the chatbot side, and another visitor's messages stay."""
    t = datetime(2026, 10, 20, 9, 0, 0)
    await _seed(
        async_session_maker,
        _msg("m-copy", t),
        _msg("m-pre", t, author_kind=None),
        _msg("m-mail", t, channel="email"),
        _msg("m-other-ref", t, conversation_ref="400"),
        _msg("m-other-visitor", t, visitor=OTHER_PHONE, contact_id="c2"),
        # The visitor's number on the chatbot side of an inbound message: not a match.
        Message(
            id="m-wrong-side",
            contact_id="c1",
            channel="whatsapp",
            direction="inbound",
            sender_id=OTHER_PHONE,
            recipient_id=PHONE,
            body="x",
            author_kind="customer",
            created_at=t,
        ),
    )
    assert await _purge(async_session_maker, conversation_ref="501", phone=PHONE) == "stored"
    assert await _message_ids(async_session_maker) == {
        "m-pre",
        "m-mail",
        "m-other-ref",
        "m-other-visitor",
        "m-wrong-side",
    }


async def test_ref_step_ignores_channel_and_author(async_session_maker):
    """AC5: step 1 deletes every message with the ref, whatever its author or contact."""
    t = datetime(2026, 10, 20, 9, 0, 0)
    await _seed(
        async_session_maker,
        _msg("m-a", t, conversation_ref="501", author_kind="workbench", direction="outbound"),
        _msg("m-b", t, conversation_ref="501", contact_id=None),
        _msg("m-c", t, conversation_ref="502"),
    )
    assert await _purge(async_session_maker, conversation_ref="501") == "stored"
    assert await _message_ids(async_session_maker) == {"m-c"}


@pytest.mark.parametrize(
    ("before", "kept"),
    [
        # Cut to 12:00:00; the message at 12:00:00 is not strictly older and stays.
        (datetime(2026, 12, 1, 12, 0, 0, 900000), {"m-same-second", "m-after"}),
        (datetime(2026, 12, 1, 12, 0, 0), {"m-same-second", "m-after"}),
        # An aware time is turned into naive UTC first: 20:00:01+08:00 is 12:00:01 UTC.
        (
            datetime(2026, 12, 1, 20, 0, 1, tzinfo=timezone(timedelta(hours=8))),
            {"m-after"},
        ),
        (None, set()),
    ],
)
async def test_before_is_whole_seconds_and_strict(async_session_maker, before, kept):
    """AC5: `before` is cut to whole seconds and compared strictly; None has no limit."""
    await _seed(
        async_session_maker,
        _msg("m-before", datetime(2026, 12, 1, 11, 59, 59), conversation_ref="501"),
        _msg("m-same-second", datetime(2026, 12, 1, 12, 0, 0), conversation_ref="501"),
        _msg("m-after", datetime(2026, 12, 1, 12, 0, 1), conversation_ref="501"),
    )
    assert await _purge(async_session_maker, conversation_ref="501", before=before) == "stored"
    assert await _message_ids(async_session_maker) == kept


@pytest.mark.parametrize(
    "kwargs",
    [
        {"conversation_ref": None},
        {"conversation_ref": None, "phone": "not a number", "bsuid": ""},
        {"conversation_ref": "", "phone": None, "bsuid": None},
        {"conversation_ref": "999", "phone": OTHER_PHONE},
    ],
    ids=["nothing", "unnormalizable-phone", "empty-values", "no-match"],
)
async def test_nothing_to_delete_is_ignored(async_session_maker, kwargs):
    """AC5: no ref and no usable visitor skips both steps; a number that can't be normalized
    counts as none; nothing matched is ignored and nothing changes."""
    t = datetime(2026, 10, 20, 9, 0, 0)
    await _seed(async_session_maker, _msg("m-1", t), _triage("c1"))
    assert await _purge(async_session_maker, **kwargs) == "ignored"
    assert await _message_ids(async_session_maker) == {"m-1"}
    assert await _triaged(async_session_maker) == {"c1"}


async def test_triage_only_dropped_for_contacts_that_lost_messages(async_session_maker):
    """AC5: step 3 removes the triage of contacts whose messages were deleted, not others."""
    t = datetime(2026, 10, 20, 9, 0, 0)
    await _seed(
        async_session_maker,
        _msg("m-1", t, conversation_ref="501"),
        _msg("m-2", t, conversation_ref="999", contact_id="c2"),
        _triage("c1"),
        _triage("c2"),
    )
    assert await _purge(async_session_maker, conversation_ref="501") == "stored"
    assert await _triaged(async_session_maker) == {"c2"}


async def test_purge_flushes_without_committing(async_session_maker):
    """AC5: the service only flushes; the caller's session decides whether it sticks."""
    t = datetime(2026, 10, 20, 9, 0, 0)
    await _seed(async_session_maker, _msg("m-1", t, conversation_ref="501"))
    async with async_session_maker() as session:
        result = await chatbot_purge_service.purge_messages(
            session, conversation_ref="501", before=None
        )
        assert result == "stored"
        await session.rollback()
    assert await _message_ids(async_session_maker) == {"m-1"}
