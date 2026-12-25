"""CRM business rules for handing a WhatsApp visitor back to ai_chatbot_demo.

This module intentionally has no HTTP or request-model concerns from the CRM
API. The API layer validates access before calling it.
"""

import asyncio
import json
import logging
import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Optional

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models.contact import Contact
from app.services import chatbot_event_service
from app.utils.chatbot_signature import signed_headers
from app.utils.phone import normalize_phone

NOT_FOUND = "not_found"
NOT_CONFIGURED = "not_configured"
NO_IDENTITY = "no_identity"
CHATBOT_FAILED = "chatbot_failed"
HANDOFF_FAILED = CHATBOT_FAILED
ENDED = "ended"
NOT_ACTIVE = "not_active"

logger = logging.getLogger(__name__)


@dataclass
class HandbackResult:
    category: str
    contact: Optional[Contact] = None


async def _live_contact(db: AsyncSession, contact_id: str) -> Optional[Contact]:
    result = await db.execute(
        select(Contact)
        .where(Contact.id == contact_id, Contact.deleted_at.is_(None))
        .execution_options(populate_existing=True)
    )
    return result.scalar_one_or_none()


async def _post_chatbot(path: str, payload: dict[str, Any]):
    """Make one signed chatbot request and preserve unknown outcomes."""
    raw_body = json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    headers = signed_headers(raw_body)
    response = None
    connection_failure = False
    try:
        async with asyncio.timeout(30):
            async with httpx.AsyncClient(timeout=httpx.Timeout(30.0)) as client:
                response = await client.post(
                    f"{settings.chatbot_send_url.rstrip('/')}{path}",
                    content=raw_body,
                    headers=headers,
                )
    except (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout):
        connection_failure = True
    except (asyncio.TimeoutError, httpx.HTTPError):
        pass
    except Exception:
        pass

    response_payload: dict[str, Any] = {}
    if response is not None:
        try:
            parsed = response.json()
            response_payload = parsed if isinstance(parsed, dict) else {}
        except (ValueError, TypeError):
            pass
    return response, response_payload, connection_failure


def _handover(payload: dict[str, Any]) -> Optional[dict[str, Any]]:
    handover = payload.get("handover")
    if not isinstance(handover, dict):
        return None
    occurred_at = handover.get("occurred_at")
    if not isinstance(occurred_at, str):
        return None
    try:
        parsed = datetime.fromisoformat(occurred_at.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None or not isinstance(handover.get("active"), bool):
        return None
    expires_at = handover.get("expires_at")
    if expires_at is not None:
        if not isinstance(expires_at, str):
            return None
        try:
            expires_at = datetime.fromisoformat(expires_at.replace("Z", "+00:00"))
        except ValueError:
            return None
    return {"active": handover["active"], "occurred_at": parsed, "expires_at": expires_at}


async def handback_to_ai(
    db: AsyncSession,
    *,
    contact_id: str,
    agent_id: str,
    agent_name: str,
) -> HandbackResult:
    """Ask chatbot to end handover; only a valid ended response changes CRM."""
    contact = await _live_contact(db, contact_id)
    if contact is None:
        return HandbackResult(NOT_FOUND)
    phone = normalize_phone(contact.phone)
    if phone is None and not contact.whatsapp_bsuid:
        return HandbackResult(NO_IDENTITY, contact=contact)
    if not (settings.chatbot_send_url and settings.chatbot_send_secret):
        return HandbackResult(NOT_CONFIGURED, contact=contact)
    payload = {
        "request_id": str(uuid.uuid4()),
        "visitor": {"phone": phone, "bsuid": contact.whatsapp_bsuid},
        "agent": {"id": agent_id, "name": agent_name},
    }
    # No open snapshot during the call, and every result re-reads the contact
    # because a handover event may arrive before the response.
    await db.commit()
    response, response_payload, _ = await _post_chatbot("/internal/crm/handback", payload)
    if response is None or response.status_code != 200:
        return HandbackResult(HANDOFF_FAILED, contact=await _live_contact(db, contact.id))
    if response_payload.get("result") == "not_active":
        return HandbackResult(NOT_ACTIVE, contact=await _live_contact(db, contact.id))
    handover = _handover(response_payload)
    if (
        response_payload.get("result") != "ended"
        or handover is None
        or handover["active"] is not False
        or handover["expires_at"] is not None
    ):
        logger.error("invalid chatbot handback response", extra={"contact_id": contact_id})
        return HandbackResult(HANDOFF_FAILED, contact=await _live_contact(db, contact.id))
    await chatbot_event_service.write_response_handover(db, contact_id=contact.id, **handover)
    await db.commit()
    return HandbackResult(ENDED, contact=await _live_contact(db, contact.id))
