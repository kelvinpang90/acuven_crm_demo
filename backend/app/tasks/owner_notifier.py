"""Background sender for owner notifications (docs/chatbot-workbench.md 4.4).

Every 10 seconds, POST the due rows of chatbot_owner_outbox to
``<CHATBOT_SEND_URL>/internal/crm/owner``, signed like the reply sends
(app/utils/chatbot_signature.py). Follows app/tasks/autocount_poller.py.

The backend runs as a single process, so no two notifiers can pick the same
row. Running more than one instance later needs a row lock here (for example
``SELECT ... FOR UPDATE SKIP LOCKED``) before rows are sent.

Logs carry only the row id, the contact id and the outcome: never the phone,
the BSUID or the request body.
"""

import asyncio
import json
import logging
from datetime import datetime, timedelta
from typing import Any, Optional

import httpx
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.database import get_db
from app.models.chatbot_owner_outbox import ChatbotOwnerOutbox
from app.utils.chatbot_signature import signed_headers

logger = logging.getLogger(__name__)

scheduler = AsyncIOScheduler()

INTERVAL_SECONDS = 10
BATCH_SIZE = 50
REQUEST_TIMEOUT_SECONDS = 10
GIVE_UP_AFTER = timedelta(hours=24)
BASE_DELAY = timedelta(seconds=10)
MAX_DELAY = timedelta(hours=1)
PATH = "/internal/crm/owner"


def backoff(attempts: int) -> timedelta:
    """Delay before the next try; ``attempts`` already counts the failure just seen."""
    # Past 2^9 the delay is capped anyway; stop the power from growing further.
    return min(BASE_DELAY * 2 ** min(attempts, 16), MAX_DELAY)


def _format_time(value: datetime) -> str:
    """Naive UTC to ``2026-12-10T08:00:00.123Z``."""
    return value.strftime("%Y-%m-%dT%H:%M:%S.") + f"{value.microsecond // 1000:03d}Z"


def _payload(row: ChatbotOwnerOutbox) -> dict[str, Any]:
    return {
        "type": "owner_changed",
        "visitor": {"phone": row.phone, "bsuid": row.bsuid},
        "owner_ref": row.owner_ref,
        "owner_set_at": _format_time(row.owner_set_at),
    }


async def _post_owner(payload: dict[str, Any]) -> int:
    """Send one signed notification and return the status code.

    Timeouts and connection failures propagate to the caller as exceptions."""
    raw_body = json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    async with asyncio.timeout(REQUEST_TIMEOUT_SECONDS):
        async with httpx.AsyncClient(
            timeout=httpx.Timeout(float(REQUEST_TIMEOUT_SECONDS))
        ) as client:
            response = await client.post(
                f"{settings.chatbot_send_url.rstrip('/')}{PATH}",
                content=raw_body,
                headers=signed_headers(raw_body),
            )
    return response.status_code


async def _delete(db: AsyncSession, row_id: int) -> None:
    await db.execute(delete(ChatbotOwnerOutbox).where(ChatbotOwnerOutbox.id == row_id))
    await db.commit()


async def _process(db: AsyncSession, row: ChatbotOwnerOutbox, now: datetime) -> None:
    row_id, contact_id = row.id, row.contact_id
    if now - row.created_at >= GIVE_UP_AFTER:
        logger.error(
            "owner notification given up after 24 hours: row=%s contact=%s", row_id, contact_id
        )
        await _delete(db, row_id)
        return

    payload = _payload(row)
    attempts = row.attempts + 1
    try:
        status = await _post_owner(payload)
    except Exception as exc:
        error = type(exc).__name__
    else:
        if status == 200:
            logger.info("owner notification sent: row=%s contact=%s", row_id, contact_id)
            await _delete(db, row_id)
            return
        if status == 422:
            logger.error(
                "owner notification rejected (422), dropped: row=%s contact=%s",
                row_id,
                contact_id,
            )
            await _delete(db, row_id)
            return
        error = str(status)

    logger.warning(
        "owner notification failed (%s), retrying: row=%s contact=%s", error, row_id, contact_id
    )
    await db.execute(
        update(ChatbotOwnerOutbox)
        .where(ChatbotOwnerOutbox.id == row_id)
        .values(
            attempts=attempts,
            next_attempt_at=now + backoff(attempts),
            last_error=error[:300],
        )
    )
    await db.commit()


async def send_due(db: AsyncSession, now: Optional[datetime] = None) -> None:
    """Handle up to 50 due rows in id order, each in its own commit."""
    current = now if now is not None else datetime.utcnow()
    result = await db.execute(
        select(ChatbotOwnerOutbox)
        .where(ChatbotOwnerOutbox.next_attempt_at <= current)
        .order_by(ChatbotOwnerOutbox.id)
        .limit(BATCH_SIZE)
    )
    rows = list(result.scalars().all())
    # Detach the loaded rows so the per-row commits below cannot expire them;
    # every write goes through an UPDATE or DELETE by id.
    db.expunge_all()
    for row in rows:
        try:
            await _process(db, row, now if now is not None else datetime.utcnow())
        except Exception as exc:
            # Exception text may echo row values, so only its class is logged.
            logger.error(
                "owner notification row failed (%s): row=%s contact=%s",
                type(exc).__name__,
                row.id,
                row.contact_id,
            )
            await db.rollback()


async def poll_job():
    """Scheduled job to send due owner notifications."""
    async for db in get_db():
        try:
            await send_due(db)
        except Exception as exc:
            logger.error("owner notifier job failed (%s)", type(exc).__name__)


def start_owner_notifier():
    """Start the owner notifier if the chatbot send URL and secret are configured."""
    if not settings.chatbot_send_url or not settings.chatbot_send_secret:
        logger.info("Chatbot send URL or secret not configured, owner notifier disabled")
        return

    scheduler.add_job(
        poll_job,
        "interval",
        seconds=INTERVAL_SECONDS,
        id="owner_notifier",
        max_instances=1,
        coalesce=True,
    )
    scheduler.start()
    logger.info(f"Owner notifier started, interval={INTERVAL_SECONDS}s")


def stop_owner_notifier():
    """Stop the owner notifier."""
    if scheduler.running:
        scheduler.shutdown(wait=False)
