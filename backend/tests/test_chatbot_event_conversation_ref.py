"""CRM-TASK-102: conversation refs, the workbench and phone replies, and whole-second
created_at in the chatbot event service (docs/chatbot-workbench.md 3.2 and 3.3).

Each test names the acceptance criterion it guards: AC1 storing the ref, AC2 the
backfill, AC3 workbench_reply / phone_reply, AC4 created_at to the second.
"""

from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from app.models.contact import Contact
from app.models.message import Message
from app.models.user import User
from app.services import chatbot_event_service
from app.services.chatbot_event_service import process_event

T0 = datetime(2026, 12, 10, 8, 0, 0)
PHONE = "60123456789"
BSUID = "MY.visitor-1"


def at(minutes: int, microsecond: int = 0) -> datetime:
    """An aware UTC occurred_at, `minutes` after T0."""
    return (T0 + timedelta(minutes=minutes)).replace(tzinfo=timezone.utc, microsecond=microsecond)


async def _seed(maker, *rows) -> None:
    async with maker() as session:
        session.add_all(rows)
        await session.commit()


async def _event(maker, event_type: str, **kwargs) -> str:
    kwargs.setdefault("occurred_at", at(0))
    async with maker() as session:
        result = await process_event(session, event_type=event_type, **kwargs)
        await session.commit()
    return result


async def _message_event(maker, wa_message_id: str, **kwargs) -> str:
    kwargs.setdefault("event_type", "customer_message")
    kwargs.setdefault("body", "hello")
    kwargs.setdefault("phone", PHONE)
    return await _event(maker, wa_message_id=wa_message_id, **kwargs)


async def _contact(maker, contact_id: str) -> Contact:
    async with maker() as session:
        return await session.get(Contact, contact_id)


async def _message(maker, **where) -> Message:
    async with maker() as session:
        stmt = select(Message).filter_by(**where)
        return (await session.execute(stmt)).scalar_one()


async def _refs(maker) -> dict[str, str | None]:
    async with maker() as session:
        rows = (await session.execute(select(Message.id, Message.conversation_ref))).all()
    return dict(rows)


def _old(message_id: str, **kwargs) -> Message:
    """A message already in CRM before the contact got a ref."""
    kwargs.setdefault("channel", "whatsapp")
    kwargs.setdefault("direction", "inbound")
    kwargs.setdefault("sender_id", PHONE)
    kwargs.setdefault("recipient_id", "ai_chatbot_demo")
    kwargs.setdefault("author_kind", "customer")
    return Message(
        id=message_id,
        contact_id=kwargs.pop("contact_id", "c1"),
        body="old",
        created_at=T0 - timedelta(days=30),
        **kwargs,
    )


# --- AC1: storing the ref ---


async def test_message_events_store_the_ref_on_message_and_contact(async_session_maker):
    """AC1: each message event type stores its ref on the new message, and the contact keeps
    the latest one."""
    await _seed(async_session_maker, Contact(id="c1", name="C1", phone=PHONE))
    types = ["customer_message", "ai_reply", "console_reply", "workbench_reply", "phone_reply"]
    for i, event_type in enumerate(types):
        result = await _message_event(
            async_session_maker, f"wamid.{i}", event_type=event_type, conversation_ref=f"r{i}"
        )
        assert result == "stored"
        message = await _message(async_session_maker, external_id=f"wamid.{i}")
        assert message.conversation_ref == f"r{i}"
        assert (await _contact(async_session_maker, "c1")).wa_conversation_ref == f"r{i}"


async def test_event_without_ref_stores_none_and_keeps_the_contact_ref(async_session_maker):
    """AC1: an event without a ref (older chatbot) stores no ref and leaves the contact's."""
    await _seed(
        async_session_maker, Contact(id="c1", name="C1", phone=PHONE, wa_conversation_ref="501")
    )
    assert await _message_event(async_session_maker, "wamid.1") == "stored"
    assert (await _message(async_session_maker, external_id="wamid.1")).conversation_ref is None
    assert (await _contact(async_session_maker, "c1")).wa_conversation_ref == "501"


async def test_new_contact_from_event_gets_the_ref(async_session_maker):
    """AC1: a contact created by a message event gets the event's ref."""
    assert await _message_event(async_session_maker, "wamid.1", conversation_ref="501") == "stored"
    message = await _message(async_session_maker, external_id="wamid.1")
    assert (await _contact(async_session_maker, message.contact_id)).wa_conversation_ref == "501"


async def test_duplicate_does_not_write_the_ref(async_session_maker):
    """AC1: a duplicate message event changes neither the message nor the contact ref."""
    await _seed(async_session_maker, Contact(id="c1", name="C1", phone=PHONE))
    await _message_event(async_session_maker, "wamid.1", conversation_ref="501")
    assert (
        await _message_event(async_session_maker, "wamid.1", conversation_ref="777") == "duplicate"
    )
    assert (await _message(async_session_maker, external_id="wamid.1")).conversation_ref == "501"
    assert (await _contact(async_session_maker, "c1")).wa_conversation_ref == "501"


async def test_handover_writes_the_ref(async_session_maker):
    """AC1: handover_changed for a known contact records the ref."""
    await _seed(async_session_maker, Contact(id="c1", name="C1", phone=PHONE))
    result = await _event(
        async_session_maker,
        "handover_changed",
        phone=PHONE,
        handover_active=False,
        conversation_ref="501",
    )
    assert result == "stored"
    assert (await _contact(async_session_maker, "c1")).wa_conversation_ref == "501"


async def test_ignored_older_handover_still_writes_the_ref(async_session_maker):
    """AC1: a handover_changed ignored as older than the current state still records the
    ref; the takeover state is unchanged."""
    await _seed(
        async_session_maker,
        Contact(
            id="c1",
            name="C1",
            phone=PHONE,
            wa_handover_active=True,
            wa_handover_expires_at=T0 + timedelta(hours=1),
            wa_handover_updated_at=T0 + timedelta(minutes=10),
        ),
    )
    result = await _event(
        async_session_maker,
        "handover_changed",
        occurred_at=at(5),
        phone=PHONE,
        handover_active=False,
        conversation_ref="501",
    )
    assert result == "ignored"
    contact = await _contact(async_session_maker, "c1")
    assert contact.wa_conversation_ref == "501"
    assert contact.wa_handover_active is True


async def test_handover_for_unknown_visitor_writes_nothing(async_session_maker):
    """AC1: handover_changed that finds no contact writes no ref and creates nothing."""
    result = await _event(
        async_session_maker,
        "handover_changed",
        phone=PHONE,
        handover_active=False,
        conversation_ref="501",
    )
    assert result == "ignored"
    async with async_session_maker() as session:
        assert (await session.execute(select(Contact))).scalars().all() == []


async def test_agent_reply_fills_its_message_ref_when_stored(async_session_maker):
    """AC1: store_agent_reply with a ref fills the confirmed agent message's empty ref."""
    await _seed(
        async_session_maker,
        _old("m-agent", direction="outbound", author_kind="agent", sender_id="ai_chatbot_demo"),
    )
    async with async_session_maker() as session:
        result = await chatbot_event_service.store_agent_reply(
            session,
            crm_message_id="m-agent",
            wa_message_id="wamid.a",
            body="x",
            conversation_ref="501",
        )
        await session.commit()
    assert result == "stored"
    message = await _message(async_session_maker, id="m-agent")
    assert message.external_id == "wamid.a"
    assert message.conversation_ref == "501"


async def test_agent_reply_keeps_an_existing_ref_and_ignores_duplicates(async_session_maker):
    """AC1: an agent message that already has a ref keeps it; a duplicate confirmation
    changes nothing."""
    await _seed(
        async_session_maker,
        _old(
            "m-agent",
            direction="outbound",
            author_kind="agent",
            sender_id="ai_chatbot_demo",
            conversation_ref="400",
        ),
    )
    for expected in ("stored", "duplicate"):
        async with async_session_maker() as session:
            result = await chatbot_event_service.store_agent_reply(
                session,
                crm_message_id="m-agent",
                wa_message_id="wamid.a",
                body="x",
                conversation_ref="501",
            )
            await session.commit()
        assert result == expected
    assert (await _message(async_session_maker, id="m-agent")).conversation_ref == "400"


# --- AC2: backfill ---


async def test_first_ref_backfills_chatbot_copies_only(async_session_maker):
    """AC2 / design section 12 example 2: the first ref fills the contact's WhatsApp
    messages that have an author_kind and no ref; a pre-chatbot message (author_kind
    NULL), an email and another contact's message are left alone."""
    await _seed(
        async_session_maker,
        Contact(id="c1", name="C1", phone=PHONE),
        Contact(id="c2", name="C2", phone="60198765432"),
        _old("m-1"),
        _old("m-2", direction="outbound", author_kind="ai", sender_id="ai_chatbot_demo"),
        _old("m-3", author_kind="console", direction="outbound"),
        _old("m-pre", author_kind=None),
        _old("m-mail", channel="email", author_kind="agent"),
        _old("m-other", contact_id="c2", sender_id="60198765432"),
    )
    assert await _message_event(async_session_maker, "wamid.new", conversation_ref="501") == (
        "stored"
    )
    refs = await _refs(async_session_maker)
    new_id = (await _message(async_session_maker, external_id="wamid.new")).id
    assert refs == {
        "m-1": "501",
        "m-2": "501",
        "m-3": "501",
        "m-pre": None,
        "m-mail": None,
        "m-other": None,
        new_id: "501",
    }
    assert (await _contact(async_session_maker, "c1")).wa_conversation_ref == "501"


async def test_changed_ref_does_not_backfill_again(async_session_maker):
    """AC2: a contact that already has a ref takes the new one but backfills nothing."""
    await _seed(
        async_session_maker,
        Contact(id="c1", name="C1", phone=PHONE, wa_conversation_ref="400"),
        _old("m-1"),
    )
    await _message_event(async_session_maker, "wamid.new", conversation_ref="501")
    assert (await _refs(async_session_maker))["m-1"] is None
    assert (await _contact(async_session_maker, "c1")).wa_conversation_ref == "501"


async def test_first_ref_from_handover_backfills(async_session_maker):
    """AC2: the backfill also runs when the first ref comes from handover_changed."""
    await _seed(async_session_maker, Contact(id="c1", name="C1", phone=PHONE), _old("m-1"))
    await _event(
        async_session_maker,
        "handover_changed",
        phone=PHONE,
        handover_active=False,
        conversation_ref="501",
    )
    assert (await _refs(async_session_maker))["m-1"] == "501"


# --- AC3: workbench_reply and phone_reply ---


async def test_workbench_reply_is_stored_as_outbound_copy(async_session_maker):
    """AC3 / design section 12 example 4: a workbench reply is an outbound, read copy from
    the chatbot to the visitor, author workbench, sent_by the CRM user, with the template
    name and language; params stay empty; a second delivery is a duplicate."""
    await _seed(
        async_session_maker,
        User(id="u-s1", name="Mei", email="s1@example.com", password_hash="x", role="sales"),
        Contact(id="c1", name="C1", phone=PHONE, assigned_to="u-s1"),
    )
    kwargs = dict(
        event_type="workbench_reply",
        body="Hi, following up",
        crm_user_ref="u-s1",
        template_name="crm_followup",
        template_language="en",
        conversation_ref="501",
    )
    assert await _message_event(async_session_maker, "wamid.W", **kwargs) == "stored"

    message = await _message(async_session_maker, external_id="wamid.W")
    assert message.contact_id == "c1"
    assert message.channel == "whatsapp"
    assert message.direction == "outbound"
    assert message.is_read is True
    assert message.sender_id == "ai_chatbot_demo"
    assert message.recipient_id == PHONE
    assert message.author_kind == "workbench"
    assert message.sent_by == "u-s1"
    assert message.assigned_to == "u-s1"
    assert message.body == "Hi, following up"
    assert (message.template_name, message.template_language) == ("crm_followup", "en")
    assert message.template_params is None
    assert message.bot_id is None

    assert await _message_event(async_session_maker, "wamid.W", **kwargs) == "duplicate"


async def test_phone_reply_without_user_and_bsuid_only_visitor(async_session_maker):
    """AC3: a phone reply usually has no CRM user (sent_by NULL); for a BSUID-only visitor
    the recipient is the BSUID; the contact is created like for other message events."""
    result = await _message_event(
        async_session_maker, "wamid.P", event_type="phone_reply", phone=None, bsuid=BSUID
    )
    assert result == "stored"
    message = await _message(async_session_maker, external_id="wamid.P")
    assert message.author_kind == "phone"
    assert message.sent_by is None
    assert message.recipient_id == BSUID
    assert message.sender_id == "ai_chatbot_demo"
    assert message.direction == "outbound"
    assert message.is_read is True
    assert (await _contact(async_session_maker, message.contact_id)).whatsapp_bsuid == BSUID


async def test_phone_reply_stores_a_complete_template(async_session_maker):
    """AC3: phone_reply stores a template too when both parts are given."""
    await _message_event(
        async_session_maker,
        "wamid.P",
        event_type="phone_reply",
        template_name="crm_followup",
        template_language="ms",
    )
    message = await _message(async_session_maker, external_id="wamid.P")
    assert (message.template_name, message.template_language) == ("crm_followup", "ms")


async def test_half_a_template_is_not_stored(async_session_maker):
    """AC3: a template with only the name, or only the language, stores neither."""
    await _message_event(
        async_session_maker, "wamid.1", event_type="workbench_reply", template_name="crm_followup"
    )
    await _message_event(
        async_session_maker, "wamid.2", event_type="phone_reply", template_language="en"
    )
    for wa_id in ("wamid.1", "wamid.2"):
        message = await _message(async_session_maker, external_id=wa_id)
        assert (message.template_name, message.template_language) == (None, None)


async def test_other_message_events_ignore_reply_fields(async_session_maker):
    """AC3: crm_user_ref and the template are only used by the two reply events."""
    await _message_event(
        async_session_maker,
        "wamid.1",
        event_type="console_reply",
        crm_user_ref="u-s1",
        template_name="crm_followup",
        template_language="en",
    )
    message = await _message(async_session_maker, external_id="wamid.1")
    assert message.sent_by is None
    assert (message.template_name, message.template_language) == (None, None)


# --- AC4: created_at to the second ---


async def test_created_at_drops_the_fraction_of_a_second(async_session_maker):
    """AC4: a message event at 08:00:59.700 is stored at 08:00:59, not rounded up; an
    offset time is turned into UTC first."""
    await _message_event(
        async_session_maker, "wamid.1", occurred_at=at(0, 700000) + timedelta(seconds=59)
    )
    eight_plus = timezone(timedelta(hours=8))
    await _message_event(
        async_session_maker,
        "wamid.2",
        event_type="workbench_reply",
        occurred_at=datetime(2026, 12, 10, 16, 1, 2, 999999, tzinfo=eight_plus),
    )
    first = await _message(async_session_maker, external_id="wamid.1")
    second = await _message(async_session_maker, external_id="wamid.2")
    assert first.created_at == datetime(2026, 12, 10, 8, 0, 59)
    assert second.created_at == datetime(2026, 12, 10, 8, 1, 2)


async def test_handover_time_keeps_its_fraction(async_session_maker):
    """AC4: only new messages are cut to the second; the takeover time is stored as before."""
    await _seed(async_session_maker, Contact(id="c1", name="C1", phone=PHONE))
    await _event(
        async_session_maker,
        "handover_changed",
        occurred_at=at(1, 250000),
        phone=PHONE,
        handover_active=False,
    )
    contact = await _contact(async_session_maker, "c1")
    assert contact.wa_handover_updated_at == (T0 + timedelta(minutes=1)).replace(microsecond=250000)
