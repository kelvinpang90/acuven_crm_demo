"""Conversation events pushed by ai_chatbot_demo (docs/chatbot-events.md section 4,
docs/chatbot-workbench.md 3.1 to 3.4).

Reachable only on the shared Docker network; nginx forwards nothing under
/internal/. The signature is checked against the raw body before the body is
parsed. A handled event answers `{"result": ...}` at the top level, without the
usual `ok()` wrapper: the chatbot reads only the top-level `result`. Events about
a visitor with a contact also carry `owner_ref` and `owner_set_at` (4.5).
"""

import hashlib
import hmac
import logging
import re
import time
from datetime import datetime
from typing import Annotated, Optional

from fastapi import APIRouter, BackgroundTasks, Depends, Header, Request
from fastapi.responses import JSONResponse
from pydantic import ValidationError
from pydantic_core import from_json
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.database import get_db
from app.models.message import Message
from app.schemas.chatbot_event import (
    KNOWN_EVENT_TYPES,
    MESSAGES_PURGED,
    ChatbotEvent,
    MessagesPurgedEvent,
)
from app.services import (
    ai_api_client,
    chatbot_event_service,
    chatbot_purge_service,
    message_triage_service,
)
from app.utils.response import fail

router = APIRouter()
logger = logging.getLogger("crm.chatbot_events")

MAX_CLOCK_SKEW_SECONDS = 300
SIGNATURE_PREFIX = "sha256="
_TIMESTAMP = re.compile(r"[0-9]{1,12}")
_HEX_DIGEST = re.compile(r"[0-9a-fA-F]{64}")


def _now() -> int:
    return int(time.time())


def _configured_secrets() -> list[str]:
    candidates = (settings.chatbot_events_secret, settings.chatbot_events_secret_previous)
    return [s for s in candidates if s]


def signature_ok(
    timestamp: Optional[str], signature: Optional[str], raw_body: bytes, secrets: list[str]
) -> bool:
    """HMAC-SHA256 over `<timestamp>.<raw body>` with any configured secret's
    UTF-8 bytes, compared in constant time; the timestamp (Unix seconds) must be
    within 300 seconds of now."""
    if not timestamp or not signature:
        return False
    if not _TIMESTAMP.fullmatch(timestamp):
        return False
    if abs(_now() - int(timestamp)) > MAX_CLOCK_SKEW_SECONDS:
        return False
    if not signature.startswith(SIGNATURE_PREFIX):
        return False
    given = signature[len(SIGNATURE_PREFIX) :]
    if not _HEX_DIGEST.fullmatch(given):
        return False
    given = given.lower()
    signed = timestamp.encode("ascii") + b"." + raw_body
    matched = False
    for secret in secrets:
        expected = hmac.new(secret.encode("utf-8"), signed, hashlib.sha256).hexdigest()
        # No early exit: every configured key is compared.
        matched |= hmac.compare_digest(expected, given)
    return matched


async def _queue_triage(
    db: AsyncSession, background_tasks: BackgroundTasks, wa_message_id: str
) -> None:
    """After the commit: queue run_triage for the customer message just stored
    (docs/inbox-ai-triage.md 4.2). Any error is only logged."""
    try:
        if not settings.ai_triage_enabled or not ai_api_client.is_ai_configured():
            return
        result = await db.execute(
            select(Message.id, Message.contact_id).where(Message.external_id == wa_message_id)
        )
        row = result.one_or_none()
        if row is None:
            logger.warning("triage not queued: no message with external_id %s", wa_message_id)
            return
        background_tasks.add_task(message_triage_service.run_triage, row.contact_id, row.id)
    except Exception:
        logger.exception("triage not queued for external_id %s", wa_message_id)


def _answers_owner(event_type: str, result: str) -> bool:
    """Events whose answer carries the visitor's owner (docs/chatbot-workbench.md
    4.5): message events stored or duplicate, and handover_changed whatever its
    result. Whether a contact is found decides the rest."""
    if event_type in chatbot_event_service.MESSAGE_EVENTS:
        return result in (chatbot_event_service.STORED, chatbot_event_service.DUPLICATE)
    return event_type == "handover_changed"


def _utc_ms(value: datetime) -> str:
    """UTC with three millisecond digits and a trailing Z, e.g. 2026-12-10T08:00:00.123Z."""
    value = chatbot_event_service.to_naive_utc(value)
    return value.strftime("%Y-%m-%dT%H:%M:%S") + f".{value.microsecond // 1000:03d}Z"


def _invalid_event(fields: dict):
    logger.warning("chatbot event rejected: %s", sorted(fields))
    return fail("Invalid event body", code="INVALID_EVENT", fields=fields, status_code=422)


def _validation_fields(exc: ValidationError) -> dict:
    return {".".join(str(p) for p in e["loc"]) or "body": e["msg"] for e in exc.errors()}


def _parse_object(raw_body: bytes) -> Optional[dict]:
    """The body as a JSON object, or None when it is not one. pydantic's parser,
    as before: a lone surrogate, a BOM or deep nesting stays a 422."""
    try:
        data = from_json(raw_body)
    except ValueError:
        return None
    return data if isinstance(data, dict) else None


@router.post("/events")
async def chatbot_event(
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
    background_tasks: BackgroundTasks,
    x_acuven_timestamp: Annotated[Optional[str], Header()] = None,
    x_acuven_signature: Annotated[Optional[str], Header()] = None,
):
    secrets = _configured_secrets()
    if not secrets:
        return fail(
            "Chatbot events secret is not configured", code="NOT_CONFIGURED", status_code=503
        )

    raw_body = await request.body()
    if not signature_ok(x_acuven_timestamp, x_acuven_signature, raw_body, secrets):
        return fail("Invalid signature or timestamp", code="UNAUTHORIZED", status_code=401)

    data = _parse_object(raw_body)
    if data is None:
        return _invalid_event({"body": "must be a JSON object"})
    event_type = data.get("type")
    if not isinstance(event_type, str):
        return _invalid_event({"type": "must be a string"})
    event_id = data.get("event_id") if isinstance(data.get("event_id"), str) else None

    # 3.1: a type this version does not know is answered, not dead-lettered.
    if event_type not in KNOWN_EVENT_TYPES:
        logger.info("chatbot event %s type=%r ignored: unknown type", event_id, event_type)
        return JSONResponse({"result": chatbot_event_service.IGNORED})

    if event_type == MESSAGES_PURGED:
        try:
            purge = MessagesPurgedEvent.model_validate(data)
        except ValidationError as exc:
            return _invalid_event(_validation_fields(exc))
        kwargs = purge.service_kwargs()
        kwargs["before"] = chatbot_event_service.to_naive_utc(kwargs["before"])
        result = await chatbot_purge_service.purge_messages(db, **kwargs)
        await db.commit()
        logger.info("chatbot event %s type=%s result=%s", event_id, event_type, result)
        return JSONResponse({"result": result})

    try:
        event = ChatbotEvent.model_validate(data)
    except ValidationError as exc:
        return _invalid_event(_validation_fields(exc))

    if event.type == "agent_reply":
        result = await chatbot_event_service.store_agent_reply(
            db,
            crm_message_id=event.crm_message_id,
            wa_message_id=event.message.wa_message_id,
            body=event.message.body,
            conversation_ref=event.conversation_ref,
        )
    else:
        result = await chatbot_event_service.process_event(db, **event.service_kwargs())
    owner = None
    if _answers_owner(event.type, result):
        owner = await chatbot_event_service.response_owner(
            db, event.visitor.phone, event.visitor.bsuid
        )
    await db.commit()
    if event.type == "customer_message" and result == chatbot_event_service.STORED:
        await _queue_triage(db, background_tasks, event.message.wa_message_id)
    logger.info("chatbot event %s type=%s result=%s", event.event_id, event.type, result)
    content = {"result": result}
    if owner is not None:
        owner_ref, owner_set_at = owner
        content["owner_ref"] = owner_ref
        content["owner_set_at"] = _utc_ms(owner_set_at)
    return JSONResponse(content)
