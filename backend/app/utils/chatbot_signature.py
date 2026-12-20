"""Signing for CRM -> ai_chatbot_demo requests (docs/chatbot-workbench.md 4.4).

Shared by the reply send service and the owner notifier so the send service can
later be removed without taking the signature with it.
"""

import hashlib
import hmac
import time
from typing import Optional

from app.config import settings


def request_signature(timestamp: str, body: bytes) -> str:
    """HMAC-SHA256 of ``<timestamp>.<raw body>`` keyed with CHATBOT_SEND_SECRET."""
    signed = timestamp.encode("utf-8") + b"." + body
    digest = hmac.new(settings.chatbot_send_secret.encode("utf-8"), signed, hashlib.sha256)
    return "sha256=" + digest.hexdigest()


def signed_headers(body: bytes, timestamp: Optional[str] = None) -> dict[str, str]:
    """Headers for one signed JSON request carrying exactly ``body``."""
    if timestamp is None:
        timestamp = str(int(time.time()))
    return {
        "Content-Type": "application/json",
        "X-Acuven-Timestamp": timestamp,
        "X-Acuven-Signature": request_signature(timestamp, body),
    }
