"""POST /internal/chatbot/events, phase 4 (docs/chatbot-workbench.md 3.1 to 3.4
and section 16 items 6 and 7).

Each test names the acceptance criterion of CRM-TASK-103 it guards:
AC1 unknown types are ignored, AC2 the optional conversation_ref, AC3
workbench_reply and phone_reply, AC4 messages_purged, AC5 the other types and
the triage queue unchanged. The request helpers are the phase 1 ones.
"""

import logging
from datetime import datetime
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import func, select

from app.models.contact import Contact
from app.models.message import Message
from app.models.user import User
from app.routers import internal_chatbot
from app.services import chatbot_event_service, chatbot_purge_service
from tests._people import ADMIN, logged_in_as
from tests.test_chatbot_events_api import (
    _DROP,
    BSUID,
    PHONE,
    _configured,  # noqa: F401 (autouse fixture: signing key and clock)
    _contact,
    _encode,
    _messages,
    _post,
    _seed,
    _sign,
    _unchanged,
    _valid,
)

LOGGER = "crm.chatbot_events"
LONG_REF = "r" * 65


def _reply(event_type: str = "workbench_reply", **changes) -> dict:
    body = _valid("console_reply", type=event_type, **changes)
    body["message"] = {"wa_message_id": f"wamid.{event_type}", "body": "Hi from CRM"}
    return body


def _purge(**changes) -> dict:
    body = {
        "event_id": "purge-1",
        "type": "messages_purged",
        "conversation_ref": "501",
        "before": "2026-12-10T12:00:00Z",
        "visitor": {"phone": PHONE, "bsuid": None},
        "reason": "retention",
        "occurred_at": "2026-12-10T12:00:05Z",
    }
    for key, value in changes.items():
        if value is _DROP:
            body.pop(key, None)
        else:
            body[key] = value
    return body


def _warnings(caplog) -> list[str]:
    return [r.getMessage() for r in caplog.records if r.name == LOGGER and r.levelname == "WARNING"]


@pytest.fixture
def no_service(monkeypatch):
    """Any call into the services fails the test."""
    broken = AsyncMock(side_effect=AssertionError("service must not be called"))
    monkeypatch.setattr(chatbot_event_service, "process_event", broken)
    monkeypatch.setattr(chatbot_purge_service, "purge_messages", broken)
    return broken


# --- AC1: unknown types ---


@pytest.mark.parametrize(
    "body",
    [
        {"type": "foo_bar"},
        {"type": "foo_bar", "event_id": "e-9", "visitor": "not checked", "occurred_at": 5},
        {"type": "Customer_Message"},
        {"type": ""},
    ],
    ids=["bare", "junk_fields", "wrong_case", "empty"],
)
async def test_unknown_type_is_ignored_without_checks(
    client, async_session_maker, no_service, caplog, body
):
    """AC1: a type outside the known ones -> 200 ignored, other fields unchecked,
    no service call, no data changed (design section 12 example 1)."""
    await _seed(async_session_maker)
    with caplog.at_level(logging.INFO, logger=LOGGER):
        resp = await _post(client, body)
    assert resp.status_code == 200
    assert resp.json() == {"result": "ignored"}
    await _unchanged(async_session_maker)
    no_service.assert_not_awaited()


@pytest.mark.parametrize("event_id,shown", [("e-1", "e-1"), (7, "None"), (None, "None")])
async def test_unknown_type_logs_info_with_string_event_id(
    client, async_session_maker, caplog, event_id, shown
):
    """AC1: one INFO line with the type, and the event_id only when it is a string."""
    with caplog.at_level(logging.INFO, logger=LOGGER):
        await _post(client, {"type": "foo_bar", "event_id": event_id})
    infos = [r for r in caplog.records if r.name == LOGGER and r.levelname == "INFO"]
    assert len(infos) == 1
    assert "'foo_bar'" in infos[0].getMessage()
    assert f"chatbot event {shown} " in infos[0].getMessage()


def _agent_message() -> Message:
    """A CRM agent message from before CRM-TASK-124, never confirmed by the chatbot."""
    return Message(
        id="m-agent",
        contact_id="c1",
        channel="whatsapp",
        direction="outbound",
        sender_id="agent",
        recipient_id=PHONE,
        body="A person here",
        author_kind="agent",
        sent_by="u-agent",
        is_read=True,
    )


def _agent_reply(**changes) -> dict:
    """An agent_reply body as the chatbot sent it before CRM-TASK-124."""
    body = _valid("console_reply", type="agent_reply", crm_message_id="m-agent")
    body["message"] = {"wa_message_id": "wamid.agent", "body": "changed text"}
    body["conversation_ref"] = "501"
    for key, value in changes.items():
        if value is _DROP:
            body.pop(key, None)
        else:
            body[key] = value
    return body


@pytest.mark.parametrize(
    "body",
    [_agent_reply(), _agent_reply(message=_DROP, crm_message_id=_DROP, occurred_at=5)],
    ids=["agent_reply_complete", "agent_reply_incomplete"],
)
async def test_agent_reply_is_ignored_as_an_unknown_type(
    client, async_session_maker, no_service, caplog, body
):
    """CRM-TASK-124 (agent_reply, complete or not, answered as an unknown type): signed
    -> 200 with only result ignored, one unknown-type INFO line, no service call, and the
    agent message in the database is unchanged."""
    await _seed(async_session_maker)
    async with async_session_maker() as session:
        session.add(_agent_message())
        await session.commit()
    with caplog.at_level(logging.INFO, logger=LOGGER):
        resp = await _post(client, body)
    assert resp.status_code == 200
    assert resp.json() == {"result": "ignored"}
    no_service.assert_not_awaited()
    infos = [r.getMessage() for r in caplog.records if r.name == LOGGER and r.levelname == "INFO"]
    assert len(infos) == 1
    assert "'agent_reply'" in infos[0] and "unknown type" in infos[0]
    async with async_session_maker() as session:
        message = await session.get(Message, "m-agent")
        assert message.external_id is None
        assert message.delivery_status is None
        assert message.conversation_ref is None
        assert message.body == "A person here"
        assert message.author_kind == "agent"
        assert message.sent_by == "u-agent"
        count = (await session.execute(select(func.count(Message.id)))).scalar()
        assert count == 2
    assert (await _contact(async_session_maker)).wa_conversation_ref is None


@pytest.mark.parametrize(
    "raw",
    [_encode({"type": "foo_bar"}), _encode(_purge()), _encode(_agent_reply())],
    ids=["unknown", "purge", "agent_reply"],
)
async def test_unsigned_unknown_type_and_purge_are_401(client, async_session_maker, raw):
    """AC1 and CRM-TASK-124 (a wrong signature is still 401 for agent_reply): the
    signature is still checked first: a wrong key is 401, not ignored."""
    await _seed(async_session_maker)
    resp = await _post(client, raw, _sign(raw, secret="some-other-key"))
    assert resp.status_code == 401
    await _unchanged(async_session_maker)


@pytest.mark.parametrize(
    "raw",
    [b"[]", b"5", b'"foo_bar"', _encode({"event_id": "e"}), _encode({"type": 1}), b"{"],
    ids=["list", "number", "string", "no_type", "type_number", "broken_json"],
)
async def test_non_object_or_no_string_type_is_still_422(client, async_session_maker, raw):
    """AC1: not a JSON object, or no string type -> 422 INVALID_EVENT, nothing stored."""
    await _seed(async_session_maker)
    resp = await _post(client, raw)
    assert resp.status_code == 422
    assert resp.json()["error"]["code"] == "INVALID_EVENT"
    await _unchanged(async_session_maker)


@pytest.mark.parametrize(
    "raw",
    [
        b'{"type": "foo_bar", "note": "\\ud800"}',
        b"\xef\xbb\xbf" + _encode({"type": "foo_bar"}),
        b'{"type": "foo_bar", "x": ' + b"[" * 3000 + b"]" * 3000 + b"}",
    ],
    ids=["lone_surrogate", "bom", "deep_nesting"],
)
async def test_bodies_the_json_parser_rejects_are_still_422(client, async_session_maker, raw):
    """AC1: bodies that were 422 before (pydantic's JSON parser) stay 422, not a 500."""
    await _seed(async_session_maker)
    resp = await _post(client, raw)
    assert resp.status_code == 422
    await _unchanged(async_session_maker)


# --- AC2: conversation_ref ---


@pytest.mark.parametrize(
    "ref,stored,warned",
    [
        (501, "501", False),
        ("c-501", "c-501", False),
        ("r" * 64, "r" * 64, False),
        (None, None, False),
        (_DROP, None, False),
        (LONG_REF, None, True),
        ("", None, True),
        (True, None, True),
        (False, None, True),
        (1.5, None, True),
        (["501"], None, True),
        (10**70, None, True),
    ],
    ids=[
        "integer",
        "string",
        "64_chars",
        "null",
        "absent",
        "65_chars",
        "empty",
        "true",
        "false",
        "float",
        "list",
        "long_integer",
    ],
)
async def test_conversation_ref_variants(client, async_session_maker, caplog, ref, stored, warned):
    """AC2: a valid ref is stored as a string on the message and the contact; anything
    else counts as none (WARNING only when a value was present) and is never a 422
    (design section 12 example 3)."""
    await _seed(async_session_maker)
    with caplog.at_level(logging.INFO, logger=LOGGER):
        resp = await _post(client, _valid("customer_message", conversation_ref=ref))
    assert resp.status_code == 200
    assert resp.json()["result"] == "stored"
    message = (await _messages(async_session_maker))["wamid.in"]
    assert message.conversation_ref == stored
    assert (await _contact(async_session_maker)).wa_conversation_ref == stored
    warnings = _warnings(caplog)
    if warned:
        assert len(warnings) == 1 and "conversation_ref ignored" in warnings[0]
        assert LONG_REF not in warnings[0]
    else:
        assert warnings == []


@pytest.mark.parametrize(
    "event_type,extra",
    [
        ("ai_reply", {}),
        ("console_reply", {}),
        ("handover_changed", {}),
        (
            "workbench_reply",
            {"message": {"wa_message_id": "wamid.w", "body": "b"}},
        ),
        ("phone_reply", {"message": {"wa_message_id": "wamid.p", "body": "b"}}),
    ],
)
async def test_conversation_ref_is_passed_to_the_service(client, monkeypatch, event_type, extra):
    """AC2: message events and handover_changed hand the checked ref to the service."""
    mocked = AsyncMock(return_value="stored")
    monkeypatch.setattr(chatbot_event_service, "process_event", mocked)
    base = "console_reply" if event_type.endswith("_reply") else event_type
    body = _valid(base, type=event_type, conversation_ref=501, **extra)
    resp = await _post(client, body)
    assert resp.json() == {"result": "stored"}
    assert mocked.await_args.kwargs["conversation_ref"] == "501"


async def test_delivery_status_ignores_the_ref(client, monkeypatch, caplog):
    """AC2: delivery_status ignores conversation_ref: not passed, not checked, not logged."""
    mocked = AsyncMock(return_value="stored")
    monkeypatch.setattr(chatbot_event_service, "process_event", mocked)
    with caplog.at_level(logging.INFO, logger=LOGGER):
        resp = await _post(client, _valid("delivery_status", conversation_ref=LONG_REF))
    assert resp.json() == {"result": "stored"}
    assert "conversation_ref" not in mocked.await_args.kwargs
    assert _warnings(caplog) == []


async def test_invalid_required_field_is_422_even_with_a_valid_ref(
    client, async_session_maker, caplog
):
    """AC2: known events still check their required fields; a ref does not rescue them,
    and a rejected event logs no ref warning."""
    await _seed(async_session_maker)
    with caplog.at_level(logging.INFO, logger=LOGGER):
        resp = await _post(
            client, _valid("customer_message", message=_DROP, conversation_ref=LONG_REF)
        )
    assert resp.status_code == 422
    assert not any("conversation_ref ignored" in w for w in _warnings(caplog))
    await _unchanged(async_session_maker)


# --- AC3: workbench_reply and phone_reply ---


async def _seed_agent(maker) -> None:
    async with maker() as session:
        session.add(User(id="u-agent", name="Agent Lee", email="a@example.com", password_hash="x"))
        await session.commit()


async def test_workbench_reply_with_template_is_stored_and_listed(client, async_session_maker):
    """AC3: workbench_reply with a template and crm_user_ref is stored as the workbench
    source, and the messages API returns author_kind and sent_by_name (example 4)."""
    await _seed(async_session_maker)
    await _seed_agent(async_session_maker)
    body = _reply(
        template={"name": "crm_followup", "language": "en"},
        crm_user_ref="u-agent",
        conversation_ref="501",
    )
    resp = await _post(client, body)
    assert resp.json()["result"] == "stored"
    message = (await _messages(async_session_maker))["wamid.workbench_reply"]
    assert message.direction == "outbound"
    assert message.author_kind == "workbench"
    assert message.sent_by == "u-agent"
    assert (message.template_name, message.template_language) == ("crm_followup", "en")
    assert message.bot_id is None
    with logged_in_as(ADMIN):
        listing = await client.get("/api/messages/contact/c1")
    item = next(m for m in listing.json()["data"] if m["external_id"] == "wamid.workbench_reply")
    assert item["author_kind"] == "workbench"
    assert item["sent_by_name"] == "Agent Lee"


async def test_phone_reply_is_stored_with_its_template(client, async_session_maker, caplog):
    """AC3: phone_reply takes the same shape; a valid template is kept, no crm_user_ref
    is normal and not logged."""
    await _seed(async_session_maker)
    body = _reply("phone_reply", template={"name": "hello", "language": "ms"})
    with caplog.at_level(logging.INFO, logger=LOGGER):
        resp = await _post(client, body)
    assert resp.json()["result"] == "stored"
    message = (await _messages(async_session_maker))["wamid.phone_reply"]
    assert message.author_kind == "phone"
    assert message.sent_by is None
    assert (message.template_name, message.template_language) == ("hello", "ms")
    assert _warnings(caplog) == []


@pytest.mark.parametrize(
    "template,warned",
    [
        (None, False),
        (_DROP, False),
        ({"name": "crm_followup"}, True),
        ({"language": "en"}, True),
        ({"name": "", "language": "en"}, True),
        ({"name": "n" * 101, "language": "en"}, True),
        ({"name": "crm_followup", "language": "l" * 21}, True),
        ({"name": 5, "language": "en"}, True),
        ("crm_followup", True),
        (["crm_followup", "en"], True),
    ],
    ids=[
        "null",
        "absent",
        "no_language",
        "no_name",
        "empty_name",
        "name_101",
        "language_21",
        "name_number",
        "string",
        "list",
    ],
)
async def test_invalid_template_counts_as_none(
    client, async_session_maker, caplog, template, warned
):
    """AC3: a template missing a part, of the wrong type or too long is none, with a
    WARNING when a value was present; the reply is still stored."""
    await _seed(async_session_maker)
    with caplog.at_level(logging.INFO, logger=LOGGER):
        resp = await _post(client, _reply(template=template))
    assert resp.json()["result"] == "stored"
    message = (await _messages(async_session_maker))["wamid.workbench_reply"]
    assert (message.template_name, message.template_language) == (None, None)
    assert (_warnings(caplog) != []) is warned


@pytest.mark.parametrize(
    "ref,stored,warned",
    [
        ("u" * 36, "u" * 36, False),
        (None, None, False),
        (_DROP, None, False),
        ("u" * 37, None, True),
        ("", None, True),
        (42, None, True),
    ],
    ids=["36_chars", "null", "absent", "37_chars", "empty", "number"],
)
async def test_crm_user_ref_variants(client, async_session_maker, caplog, ref, stored, warned):
    """AC3: crm_user_ref of 1 to 36 characters is kept as sent_by; anything else is none,
    with a WARNING when a value was present."""
    await _seed(async_session_maker)
    with caplog.at_level(logging.INFO, logger=LOGGER):
        resp = await _post(client, _reply(crm_user_ref=ref))
    assert resp.json()["result"] == "stored"
    message = (await _messages(async_session_maker))["wamid.workbench_reply"]
    assert message.sent_by == stored
    assert (_warnings(caplog) != []) is warned


@pytest.mark.parametrize(
    "changes",
    [
        {"message": _DROP},
        {"message": {"wa_message_id": "", "body": "b"}},
        {"message": {"wa_message_id": "wamid.x"}},
        {"bot_id": "b" * 51},
        {"visitor": {"phone": "12345", "bsuid": None}},
        {"occurred_at": "2026-12-10T12:00:00"},
    ],
    ids=["no_message", "empty_id", "no_body", "bot_id_51", "bad_phone", "naive_time"],
)
@pytest.mark.parametrize("event_type", ["workbench_reply", "phone_reply"])
async def test_reply_required_fields_are_checked(client, async_session_maker, event_type, changes):
    """AC3: the common fields, message and bot_id are checked like customer_message: 422."""
    await _seed(async_session_maker)
    body = _reply(event_type)
    for key, value in changes.items():
        if value is _DROP:
            body.pop(key)
        else:
            body[key] = value
    resp = await _post(client, body)
    assert resp.status_code == 422
    await _unchanged(async_session_maker)


@pytest.mark.parametrize("event_type", ["workbench_reply", "phone_reply"])
async def test_reply_duplicate_and_no_triage(client, async_session_maker, monkeypatch, event_type):
    """AC3 + AC5: a repeat is duplicate, and replies never queue triage."""
    await _seed(async_session_maker)
    queued = AsyncMock()
    monkeypatch.setattr(internal_chatbot, "_queue_triage", queued)
    first = await _post(client, _reply(event_type, bot_id="bot-1"))
    again = await _post(client, _reply(event_type, bot_id="bot-1"))
    assert first.json()["result"] == "stored"
    assert again.json()["result"] == "duplicate"
    queued.assert_not_awaited()


@pytest.mark.parametrize("event_type", ["workbench_reply", "phone_reply"])
async def test_reply_bot_id_is_not_passed(client, monkeypatch, event_type):
    """AC3: a valid bot_id on a reply is accepted but not handed to the service."""
    mocked = AsyncMock(return_value="stored")
    monkeypatch.setattr(chatbot_event_service, "process_event", mocked)
    resp = await _post(client, _reply(event_type, bot_id="bot-1"))
    assert resp.json() == {"result": "stored"}
    assert mocked.await_args.kwargs["bot_id"] is None


async def test_reply_keys_on_other_types_are_ignored(client, monkeypatch, caplog):
    """AC3: template and crm_user_ref on other types are extra keys: not passed, not logged."""
    mocked = AsyncMock(return_value="stored")
    monkeypatch.setattr(chatbot_event_service, "process_event", mocked)
    body = _valid("console_reply", template="bad", crm_user_ref="u" * 99)
    with caplog.at_level(logging.INFO, logger=LOGGER):
        await _post(client, body)
    kwargs = mocked.await_args.kwargs
    assert "crm_user_ref" not in kwargs and "template_name" not in kwargs
    assert _warnings(caplog) == []


# --- AC4: messages_purged ---


def _copy(message_id: str, ref, created_at, **fields) -> Message:
    values = dict(
        id=message_id,
        contact_id="c1",
        channel="whatsapp",
        direction="inbound",
        sender_id=PHONE,
        recipient_id="chatbot",
        body="hi",
        author_kind="customer",
        conversation_ref=ref,
        created_at=created_at,
    )
    values.update(fields)
    return Message(**values)


async def _seed_copies(maker) -> None:
    """c1 with a ref-501 copy, an older copy without a ref, and a CRM-only message."""
    await _seed(maker)
    async with maker() as session:
        session.add_all(
            [
                _copy("ref", "501", datetime(2026, 12, 10, 11, 0)),
                _copy("old", None, datetime(2026, 12, 9, 11, 0)),
                _copy("crm", None, datetime(2026, 12, 9, 11, 0), author_kind=None),
            ]
        )
        await session.commit()


async def _ids(maker) -> set[str]:
    async with maker() as session:
        return set((await session.execute(select(Message.id))).scalars())


async def test_purge_deletes_copies_commits_and_replays_as_ignored(client, async_session_maker):
    """AC4: handed to the purge service and committed; the answer has only result;
    a replay is ignored (design 3.4 steps 1 to 5)."""
    await _seed_copies(async_session_maker)
    first = await _post(client, _purge())
    assert first.status_code == 200
    assert first.json() == {"result": "stored"}
    assert await _ids(async_session_maker) == {"m-out", "crm"}
    again = await _post(client, _purge())
    assert again.json() == {"result": "ignored"}
    async with async_session_maker() as session:
        assert (await session.execute(select(func.count(Contact.id)))).scalar() == 1


async def test_purge_integer_ref_matches_the_string_ref(client, async_session_maker):
    """AC4: an integer conversation_ref is the same ref as its string form."""
    await _seed_copies(async_session_maker)
    resp = await _post(client, _purge(conversation_ref=501, visitor=None))
    assert resp.json() == {"result": "stored"}
    assert "ref" not in await _ids(async_session_maker)
    assert "old" in await _ids(async_session_maker)


@pytest.mark.parametrize(
    "before,kept",
    [
        ("2026-12-10T11:00:00", True),
        ("2026-12-10T11:00:01", False),
        ("2026-12-10T19:00:01+08:00", False),
        ("2026-12-10T19:00:00+08:00", True),
        (None, False),
    ],
    ids=["naive_same_second", "naive_later", "offset_later", "offset_same_second", "null"],
)
async def test_purge_before_is_utc_and_strict(client, async_session_maker, before, kept):
    """AC4: before without an offset is UTC, with one is converted; same second stays;
    null has no time limit."""
    await _seed_copies(async_session_maker)
    await _post(client, _purge(before=before, visitor=None))
    assert ("ref" in await _ids(async_session_maker)) is kept


def _purge_cases() -> dict:
    """Design 3.4 'tests': every field at its edge -> 200, with what the service gets."""
    no_visitor = {"phone": None, "bsuid": None}
    ref, utc = "501", datetime(2026, 12, 10, 12, 0)
    return {
        "integer_ref": (_purge(conversation_ref=501), {"conversation_ref": "501"}),
        "long_ref": (_purge(conversation_ref=LONG_REF), {"conversation_ref": None}),
        "null_ref": (_purge(conversation_ref=None), {"conversation_ref": None}),
        "empty_ref": (_purge(conversation_ref=""), {"conversation_ref": None}),
        "bool_ref": (_purge(conversation_ref=True), {"conversation_ref": None}),
        "object_ref": (_purge(conversation_ref={"id": 1}), {"conversation_ref": None}),
        "before_null": (_purge(before=None), {"before": None}),
        "before_naive": (_purge(before="2026-12-10T12:00:00"), {"before": utc}),
        "before_offset": (_purge(before="2026-12-10T20:00:00+08:00"), {"before": utc}),
        "visitor_absent": (_purge(visitor=_DROP), no_visitor),
        "visitor_null": (_purge(visitor=None), no_visitor),
        "visitor_empty": (_purge(visitor={}), no_visitor),
        "visitor_string": (_purge(visitor=PHONE), no_visitor),
        "visitor_number": (_purge(visitor=60123456789), no_visitor),
        "visitor_list": (_purge(visitor=[PHONE]), no_visitor),
        "phone_number_type": (_purge(visitor={"phone": 60123456789}), {"phone": None}),
        "bsuid_number_type": (_purge(visitor={"bsuid": 7}), {"bsuid": None}),
        "phone_unnormalizable": (_purge(visitor={"phone": "12345"}), {"phone": "12345"}),
        "bsuid_only": (_purge(visitor={"bsuid": BSUID}), {"phone": None, "bsuid": BSUID}),
        "unknown_reason": (_purge(reason="something_new"), {"conversation_ref": ref}),
        "no_reason_or_time": (_purge(reason=_DROP, occurred_at=_DROP), {"before": utc}),
        "bad_occurred_at": (_purge(occurred_at=5, event_id=9), {"conversation_ref": ref}),
        "extra_fields": (_purge(bot_id=[1], extra={"a": 1}), {"conversation_ref": ref}),
    }


PURGE_CASES = _purge_cases()


@pytest.mark.parametrize("name", sorted(PURGE_CASES))
async def test_purge_accepts_every_edge(client, monkeypatch, caplog, name):
    """AC4: every edge in the design 3.4 table is a 200 with only result; the service
    gets the parsed values (naive UTC before, non-string visitor parts as none)."""
    body, expected = PURGE_CASES[name]
    mocked = AsyncMock(return_value="ignored")
    monkeypatch.setattr(chatbot_purge_service, "purge_messages", mocked)
    with caplog.at_level(logging.INFO, logger=LOGGER):
        resp = await _post(client, body)
    assert resp.status_code == 200
    assert resp.json() == {"result": "ignored"}
    kwargs = mocked.await_args.kwargs
    assert set(kwargs) == {"conversation_ref", "before", "phone", "bsuid"}
    for key, value in expected.items():
        assert kwargs[key] == value, key
    if kwargs["before"] is not None:
        assert kwargs["before"].tzinfo is None
    ref_warned = any("conversation_ref ignored" in w for w in _warnings(caplog))
    assert ref_warned is (name in {"long_ref", "empty_ref", "bool_ref", "object_ref"})


@pytest.mark.parametrize(
    "changes",
    [
        {"before": _DROP},
        {"conversation_ref": _DROP},
        {"before": 1765368000},
        {"before": "yesterday"},
        {"before": ""},
        {"before": ["2026-12-10T12:00:00Z"]},
    ],
    ids=["no_before_key", "no_ref_key", "before_number", "before_text", "before_empty", "list"],
)
async def test_purge_missing_key_or_bad_before_is_422(
    client, async_session_maker, no_service, changes
):
    """AC4: a missing conversation_ref or before key, or a before that is neither null
    nor a parseable ISO string (a number is not a Unix time) -> 422, nothing deleted."""
    await _seed_copies(async_session_maker)
    resp = await _post(client, _purge(**changes))
    assert resp.status_code == 422
    assert resp.json()["error"]["code"] == "INVALID_EVENT"
    assert await _ids(async_session_maker) == {"m-out", "ref", "old", "crm"}


# --- AC5: the triage queue is unchanged ---


async def test_customer_message_still_queues_triage(client, async_session_maker, monkeypatch):
    """AC5: a stored customer_message is still the only event that queues triage."""
    await _seed(async_session_maker)
    queued = AsyncMock()
    monkeypatch.setattr(internal_chatbot, "_queue_triage", queued)
    await _post(client, _valid("customer_message", conversation_ref="501"))
    await _post(client, _valid("console_reply", conversation_ref="501"))
    assert queued.await_count == 1
    assert queued.await_args.args[2] == "wamid.in"
