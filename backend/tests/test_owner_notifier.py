"""CRM-TASK-109: the owner notification sender (docs/chatbot-workbench.md 4.4,
section 17 items 2 and 7).

No real request is made: the tests replace ``owner_notifier._post_owner`` (the
send step) or, for the request itself, the ``httpx`` the notifier uses.
AC numbers refer to the task's acceptance criteria in order: AC1 shared
signature, AC2 scheduler, AC3 picking rows and the 24-hour limit, AC4 request,
AC5 outcomes, AC6 logs.
"""

import asyncio
import hashlib
import hmac
import json
import logging
from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from sqlalchemy import select

from app.config import settings
from app.models.chatbot_owner_outbox import ChatbotOwnerOutbox
from app.services import chatbot_send_service
from app.tasks import owner_notifier
from app.utils import chatbot_signature

NOW = datetime(2026, 12, 10, 10, 0, 0)
SET_AT = datetime(2026, 12, 10, 9, 59, 58, 123456)
PHONE = "60123456789"
BSUID = "MY.visitor-secret"
SECRET = "owner-send-secret"
LOGGER = owner_notifier.__name__


@pytest.fixture
def configured(monkeypatch):
    monkeypatch.setattr(settings, "chatbot_send_url", "http://chatbot.internal:8000/")
    monkeypatch.setattr(settings, "chatbot_send_secret", SECRET)


def _row(row_id: int, **kwargs) -> ChatbotOwnerOutbox:
    kwargs.setdefault("contact_id", f"c{row_id}")
    kwargs.setdefault("phone", PHONE)
    kwargs.setdefault("owner_ref", "u-owner")
    kwargs.setdefault("owner_set_at", SET_AT)
    kwargs.setdefault("attempts", 0)
    kwargs.setdefault("next_attempt_at", NOW)
    kwargs.setdefault("created_at", NOW - timedelta(minutes=5))
    return ChatbotOwnerOutbox(id=row_id, **kwargs)


async def _seed(maker, *rows) -> None:
    async with maker() as session:
        session.add_all(rows)
        await session.commit()


async def _rows(maker) -> list[ChatbotOwnerOutbox]:
    async with maker() as session:
        result = await session.execute(select(ChatbotOwnerOutbox).order_by(ChatbotOwnerOutbox.id))
        return list(result.scalars().all())


async def _run(maker, now: datetime = NOW) -> None:
    async with maker() as session:
        await owner_notifier.send_due(session, now=now)


def _replace_send(monkeypatch, outcome) -> AsyncMock:
    if isinstance(outcome, BaseException):
        post = AsyncMock(side_effect=outcome)
    else:
        post = AsyncMock(return_value=outcome)
    monkeypatch.setattr(owner_notifier, "_post_owner", post)
    return post


@pytest.mark.parametrize(
    ("outcome", "kept", "error", "level"),
    [
        (200, False, None, logging.INFO),
        (422, False, None, logging.ERROR),
        (503, True, "503", logging.WARNING),
        (asyncio.TimeoutError(), True, "TimeoutError", logging.WARNING),
        (httpx.ConnectError("refused"), True, "ConnectError", logging.WARNING),
    ],
)
async def test_each_outcome_deletes_or_backs_off(
    async_session_maker, monkeypatch, caplog, configured, outcome, kept, error, level
):
    """Guards AC5 (200 and 422 delete, everything else retries with backoff) and
    AC6 (logs carry row and contact id, never phone, BSUID or body)."""
    await _seed(async_session_maker, _row(1, attempts=2), _row(2, phone=None, bsuid=BSUID))
    post = _replace_send(monkeypatch, outcome)

    with caplog.at_level(logging.INFO, logger=LOGGER):
        await _run(async_session_maker)

    assert post.await_count == 2
    rows = await _rows(async_session_maker)
    if not kept:
        assert rows == []
    else:
        assert [(r.id, r.attempts, r.next_attempt_at, r.last_error) for r in rows] == [
            (1, 3, NOW + timedelta(seconds=80), error),
            (2, 1, NOW + timedelta(seconds=20), error),
        ]
    records = [r for r in caplog.records if r.name == LOGGER]
    assert [r.levelno for r in records] == [level, level]
    for record, row_id in zip(records, (1, 2)):
        message = record.getMessage()
        assert f"row={row_id}" in message and f"contact=c{row_id}" in message
    assert PHONE not in caplog.text and BSUID not in caplog.text
    assert "owner_changed" not in caplog.text


def test_backoff_doubles_from_the_incremented_attempts_and_caps_at_one_hour():
    """Guards AC5: next try is now + min(10 s * 2^attempts, 1 h), attempts after +1."""
    assert owner_notifier.backoff(1) == timedelta(seconds=20)
    assert owner_notifier.backoff(2) == timedelta(seconds=40)
    assert owner_notifier.backoff(3) == timedelta(seconds=80)
    assert owner_notifier.backoff(8) == timedelta(seconds=2560)
    assert owner_notifier.backoff(9) == timedelta(hours=1)
    assert owner_notifier.backoff(30000) == timedelta(hours=1)


async def test_last_error_is_cut_to_300_characters(async_session_maker, monkeypatch, configured):
    """Guards AC5: last_error keeps at most 300 characters."""
    long_error = type("E" * 400, (Exception,), {})
    await _seed(async_session_maker, _row(1))
    _replace_send(monkeypatch, long_error())

    await _run(async_session_maker)

    (row,) = await _rows(async_session_maker)
    assert row.last_error == "E" * 300


async def test_row_older_than_24_hours_is_dropped_without_sending(
    async_session_maker, monkeypatch, caplog, configured
):
    """Guards AC3: created_at 24 hours ago or more is not sent, logged as ERROR
    with row and contact id, and deleted; a younger row is still sent."""
    await _seed(
        async_session_maker,
        _row(1, created_at=NOW - timedelta(hours=24)),
        _row(2, created_at=NOW - timedelta(hours=24) + timedelta(seconds=1)),
    )
    post = _replace_send(monkeypatch, 503)

    with caplog.at_level(logging.INFO, logger=LOGGER):
        await _run(async_session_maker)

    assert post.await_count == 1
    assert post.await_args.args[0]["owner_ref"] == "u-owner"
    assert [r.id for r in await _rows(async_session_maker)] == [2]
    errors = [r.getMessage() for r in caplog.records if r.levelno == logging.ERROR]
    assert len(errors) == 1
    assert "row=1" in errors[0] and "contact=c1" in errors[0]
    assert PHONE not in caplog.text


async def test_takes_at_most_50_due_rows_in_id_order(async_session_maker, monkeypatch, configured):
    """Guards AC3: only rows due by now, oldest id first, at most 50 per run."""
    rows = [_row(i, contact_id=f"c{i}") for i in range(60, 0, -1)]
    rows.append(_row(100, next_attempt_at=NOW + timedelta(seconds=1)))
    await _seed(async_session_maker, *rows)
    sent: list[dict] = []

    async def post(payload):
        sent.append(payload)
        return 200

    monkeypatch.setattr(owner_notifier, "_post_owner", post)
    contacts: list[str] = []
    original = owner_notifier._process

    async def process(db, row, now):
        contacts.append(row.contact_id)
        await original(db, row, now)

    monkeypatch.setattr(owner_notifier, "_process", process)

    await _run(async_session_maker)

    assert contacts == [f"c{i}" for i in range(1, 51)]
    assert len(sent) == 50
    assert [r.id for r in await _rows(async_session_maker)] == list(range(51, 61)) + [100]


async def test_one_failing_row_does_not_stop_the_others(
    async_session_maker, monkeypatch, configured
):
    """Guards AC5: each row commits on its own; an error in one leaves it untouched
    and the next row is still handled."""
    await _seed(async_session_maker, _row(1), _row(2))
    outcomes = iter([503, 200])

    async def post(payload):
        return next(outcomes)

    def broken_backoff(attempts):
        raise RuntimeError("boom")

    monkeypatch.setattr(owner_notifier, "_post_owner", post)
    monkeypatch.setattr(owner_notifier, "backoff", broken_backoff)

    await _run(async_session_maker)

    rows = await _rows(async_session_maker)
    assert [(r.id, r.attempts, r.next_attempt_at, r.last_error) for r in rows] == [
        (1, 0, NOW, None)
    ]


async def test_not_configured_logs_info_and_does_not_start(monkeypatch, caplog):
    """Guards AC2: an empty URL or secret logs one INFO line and schedules nothing."""
    for url, secret in (("", SECRET), ("http://chatbot", "")):
        scheduler = AsyncIOScheduler()
        monkeypatch.setattr(owner_notifier, "scheduler", scheduler)
        monkeypatch.setattr(settings, "chatbot_send_url", url)
        monkeypatch.setattr(settings, "chatbot_send_secret", secret)
        caplog.clear()

        with caplog.at_level(logging.INFO, logger=LOGGER):
            owner_notifier.start_owner_notifier()

        assert not scheduler.running
        assert scheduler.get_jobs() == []
        records = [r for r in caplog.records if r.name == LOGGER]
        assert [r.levelno for r in records] == [logging.INFO]


async def test_configured_runs_every_10_seconds_one_at_a_time(monkeypatch, configured):
    """Guards AC2: scheduled every 10 seconds with a single concurrent run, and stoppable."""
    scheduler = AsyncIOScheduler()
    monkeypatch.setattr(owner_notifier, "scheduler", scheduler)

    owner_notifier.start_owner_notifier()
    try:
        (job,) = scheduler.get_jobs()
        assert job.func is owner_notifier.poll_job
        assert job.trigger.interval == timedelta(seconds=10)
        assert job.max_instances == 1
    finally:
        owner_notifier.stop_owner_notifier()
    await asyncio.sleep(0)
    assert not scheduler.running


async def test_request_body_and_signature_verify_with_the_same_secret(monkeypatch, configured):
    """Guards AC4 (URL, body, 10-second total limit) and AC1 (shared signature
    verifiable with CHATBOT_SEND_SECRET)."""
    captured = {}

    async def post(url, *, content, headers):
        captured.update(url=url, content=content, headers=headers)
        return MagicMock(status_code=200)

    client = MagicMock()
    client.return_value.__aenter__.return_value.post = post
    monkeypatch.setattr(
        owner_notifier, "httpx", SimpleNamespace(AsyncClient=client, Timeout=httpx.Timeout)
    )
    limits: list[float] = []
    real_timeout = asyncio.timeout

    def timeout(seconds):
        limits.append(seconds)
        return real_timeout(seconds)

    monkeypatch.setattr(owner_notifier.asyncio, "timeout", timeout)

    payload = owner_notifier._payload(_row(1, phone=None, bsuid=BSUID, owner_ref=None))
    status = await owner_notifier._post_owner(payload)

    assert status == 200
    assert captured["url"] == "http://chatbot.internal:8000/internal/crm/owner"
    assert json.loads(captured["content"]) == {
        "type": "owner_changed",
        "visitor": {"phone": None, "bsuid": BSUID},
        "owner_ref": None,
        "owner_set_at": "2026-12-10T09:59:58.123Z",
    }
    headers = captured["headers"]
    assert headers["Content-Type"] == "application/json"
    expected = hmac.new(
        SECRET.encode("utf-8"),
        headers["X-Acuven-Timestamp"].encode() + b"." + captured["content"],
        hashlib.sha256,
    ).hexdigest()
    assert headers["X-Acuven-Signature"] == "sha256=" + expected
    assert limits == [10]
    assert client.call_args.kwargs["timeout"] == httpx.Timeout(10.0)


def test_owner_set_at_is_utc_with_three_millisecond_digits():
    """Guards AC4: owner_set_at is UTC, three-digit milliseconds, ending in Z."""
    phone_row = owner_notifier._payload(_row(1, owner_set_at=datetime(2026, 12, 10, 8, 0, 0)))
    assert phone_row["owner_set_at"] == "2026-12-10T08:00:00.000Z"
    assert phone_row["visitor"] == {"phone": PHONE, "bsuid": None}


def test_signature_helpers_sign_timestamp_dot_body(monkeypatch):
    """Guards AC1: HMAC-SHA256 keyed with the UTF-8 secret over timestamp.body, sha256= hex."""
    monkeypatch.setattr(settings, "chatbot_send_secret", "sécret")
    body = b'{"a":1}'
    expected = hmac.new("sécret".encode("utf-8"), b"1700000000." + body, hashlib.sha256)

    assert chatbot_signature.request_signature("1700000000", body) == (
        "sha256=" + expected.hexdigest()
    )
    assert chatbot_signature.signed_headers(body, "1700000000") == {
        "Content-Type": "application/json",
        "X-Acuven-Timestamp": "1700000000",
        "X-Acuven-Signature": "sha256=" + expected.hexdigest(),
    }


def test_send_service_uses_the_shared_signature():
    """Guards AC1: chatbot_send_service references the shared helper and keeps no copy."""
    assert chatbot_send_service.signed_headers is chatbot_signature.signed_headers
    assert not hasattr(chatbot_send_service, "_request_signature")
