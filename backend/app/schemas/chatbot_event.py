"""Request body of POST /internal/chatbot/events (docs/chatbot-events.md
section 4 and 9.5; docs/chatbot-workbench.md 3.1 to 3.4). Anything that fails
here is a 422: the chatbot dead-letters it instead of retrying. Optional keys
added later (M-11) are lenient instead: a present but invalid value counts as
absent and is logged, never a 422.
"""

import logging
from datetime import datetime
from typing import Any, Literal, Optional, Union

from pydantic import (
    AwareDatetime,
    BaseModel,
    Field,
    StrictBool,
    StrictInt,
    StrictStr,
    field_validator,
    model_validator,
)

from app.utils.phone import normalize_phone

logger = logging.getLogger("crm.chatbot_events")

EventType = Literal[
    "customer_message",
    "ai_reply",
    "console_reply",
    "agent_reply",
    "handover_changed",
    "delivery_status",
    "workbench_reply",
    "phone_reply",
]
MESSAGES_PURGED = "messages_purged"
# Every type this version handles (3.1); anything else is answered `ignored`.
KNOWN_EVENT_TYPES = frozenset(EventType.__args__) | {MESSAGES_PURGED}
MESSAGE_EVENTS = ("customer_message", "ai_reply", "console_reply", "workbench_reply", "phone_reply")
REPLY_EVENTS = ("workbench_reply", "phone_reply")
# Events that hand conversation_ref to the service (delivery_status ignores it).
REF_EVENTS = MESSAGE_EVENTS + ("agent_reply", "handover_changed")
MAX_CONVERSATION_REF = 64


def _iso_string_only(value):
    """Times come as ISO 8601 strings; a bare number would otherwise be read
    as a Unix time."""
    if value is not None and not isinstance(value, str):
        raise ValueError("must be an ISO 8601 date-time string")
    return value


def _clean_conversation_ref(value) -> str:
    """A non-empty string or an integer (not a boolean), at most 64 characters
    as a string (3.2)."""
    if isinstance(value, bool) or not isinstance(value, (str, int)):
        raise ValueError("not a string or an integer")
    text = str(value)
    if not 1 <= len(text) <= MAX_CONVERSATION_REF:
        raise ValueError(f"length must be 1 to {MAX_CONVERSATION_REF}")
    return text


def _clean_text(value, max_length: int) -> str:
    if not isinstance(value, str) or not 1 <= len(value) <= max_length:
        raise ValueError(f"not a string of 1 to {max_length} characters")
    return value


def _clean_template(value) -> dict:
    """Both name (1 to 100) and language (1 to 20), or none of it (3.3)."""
    if not isinstance(value, dict):
        raise ValueError("not an object")
    return {
        "name": _clean_text(value.get("name"), 100),
        "language": _clean_text(value.get("language"), 20),
    }


def _lenient(event_id, key: str, value, clean):
    """M-11: absent or null is none, silently; a present but invalid value is
    none too, with a WARNING. The value itself is not logged."""
    if value is None:
        return None
    try:
        return clean(value)
    except ValueError as exc:
        shown = event_id if isinstance(event_id, str) else None
        logger.warning("chatbot event %s: %s ignored: %s", shown, key, exc)
        return None


class EventVisitor(BaseModel):
    phone: Optional[StrictStr] = None
    bsuid: Optional[StrictStr] = Field(None, max_length=128)
    profile_name: Optional[StrictStr] = None

    @model_validator(mode="after")
    def phone_or_bsuid(self) -> "EventVisitor":
        if not self.phone and not self.bsuid:
            raise ValueError("visitor needs a phone or a bsuid")
        if self.phone and normalize_phone(self.phone) is None:
            raise ValueError("visitor.phone cannot be normalized")
        return self


class EventMessage(BaseModel):
    wa_message_id: StrictStr = Field(min_length=1, max_length=200)
    body: StrictStr


class EventHandover(BaseModel):
    active: StrictBool
    # Required key, null allowed: null exactly when the takeover has ended (9.5).
    expires_at: Optional[AwareDatetime]

    @field_validator("expires_at", mode="before")
    @classmethod
    def expires_at_is_string(cls, value):
        return _iso_string_only(value)

    @model_validator(mode="after")
    def expiry_matches_active(self) -> "EventHandover":
        if self.active and self.expires_at is None:
            raise ValueError("handover.expires_at is required while active")
        if not self.active and self.expires_at is not None:
            raise ValueError("handover.expires_at must be null when not active")
        return self


class EventStatus(BaseModel):
    wa_message_id: StrictStr = Field(min_length=1, max_length=200)
    status: Literal["sent", "delivered", "read", "failed"]
    error_code: Optional[Union[StrictInt, StrictStr]] = None
    error_title: Optional[StrictStr] = None


class ChatbotEvent(BaseModel):
    # Only logged, never stored.
    event_id: Optional[StrictStr] = None
    type: EventType
    occurred_at: AwareDatetime
    visitor: EventVisitor
    message: Optional[EventMessage] = None
    bot_id: Optional[StrictStr] = Field(None, max_length=50)
    handover: Optional[EventHandover] = None
    status: Optional[EventStatus] = None
    crm_message_id: Optional[StrictStr] = Field(None, min_length=1, max_length=36)
    # Lenient optional keys: taken as sent, replaced by the checked value (or
    # None) in drop_invalid_optional_keys.
    conversation_ref: Any = None
    template: Any = None
    crm_user_ref: Any = None

    @field_validator("occurred_at", mode="before")
    @classmethod
    def occurred_at_is_string(cls, value):
        return _iso_string_only(value)

    @model_validator(mode="after")
    def type_fields_present(self) -> "ChatbotEvent":
        if (self.type in MESSAGE_EVENTS or self.type == "agent_reply") and self.message is None:
            raise ValueError(f"{self.type} needs message")
        if self.type == "agent_reply" and not self.crm_message_id:
            raise ValueError("agent_reply needs crm_message_id")
        if self.type == "handover_changed" and self.handover is None:
            raise ValueError("handover_changed needs handover")
        if self.type == "delivery_status" and self.status is None:
            raise ValueError("delivery_status needs status")
        return self

    @model_validator(mode="after")
    def drop_invalid_optional_keys(self) -> "ChatbotEvent":
        """Runs once the event is otherwise valid. Keys a type does not use are
        ignored like any other extra key, without a check or a log."""
        ref = self.conversation_ref if self.type in REF_EVENTS else None
        self.conversation_ref = _lenient(
            self.event_id, "conversation_ref", ref, _clean_conversation_ref
        )
        reply = self.type in REPLY_EVENTS
        self.template = _lenient(
            self.event_id, "template", self.template if reply else None, _clean_template
        )
        self.crm_user_ref = _lenient(
            self.event_id,
            "crm_user_ref",
            self.crm_user_ref if reply else None,
            lambda value: _clean_text(value, 36),
        )
        return self

    def service_kwargs(self) -> dict:
        """Plain values for chatbot_event_service.process_event."""
        kwargs: dict = {
            "event_type": self.type,
            "occurred_at": self.occurred_at,
            "phone": self.visitor.phone,
            "bsuid": self.visitor.bsuid,
            "profile_name": self.visitor.profile_name,
        }
        if self.type in MESSAGE_EVENTS:
            kwargs.update(
                wa_message_id=self.message.wa_message_id,
                body=self.message.body,
                bot_id=self.bot_id if self.type == "ai_reply" else None,
                conversation_ref=self.conversation_ref,
            )
            if self.type in REPLY_EVENTS:
                template = self.template or {}
                kwargs.update(
                    crm_user_ref=self.crm_user_ref,
                    template_name=template.get("name"),
                    template_language=template.get("language"),
                )
        elif self.type == "agent_reply":
            kwargs.update(
                crm_message_id=self.crm_message_id,
                wa_message_id=self.message.wa_message_id,
                body=self.message.body,
                conversation_ref=self.conversation_ref,
            )
        elif self.type == "handover_changed":
            kwargs.update(
                handover_active=self.handover.active,
                handover_expires_at=self.handover.expires_at,
                conversation_ref=self.conversation_ref,
            )
        else:
            code = self.status.error_code
            kwargs.update(
                wa_message_id=self.status.wa_message_id,
                status=self.status.status,
                error_code=None if code is None else str(code),
                error_title=self.status.error_title,
            )
        return kwargs


class MessagesPurgedEvent(BaseModel):
    """messages_purged (docs/chatbot-workbench.md 3.4). CRM refusing it blocks
    every later event on the chatbot side, so it is read as widely as possible:
    only a missing conversation_ref or before key, or a before that is neither
    null nor an ISO 8601 string, is a 422. reason, occurred_at and any other
    key are not checked."""

    event_id: Any = None
    # Required keys (no default), any value; an invalid ref matches nothing.
    conversation_ref: Any
    # Required key, null allowed; a time without an offset is UTC.
    before: Optional[datetime]
    visitor: Any = None

    @field_validator("before", mode="before")
    @classmethod
    def before_is_string(cls, value):
        return _iso_string_only(value)

    @model_validator(mode="after")
    def drop_invalid_ref(self) -> "MessagesPurgedEvent":
        self.conversation_ref = _lenient(
            self.event_id, "conversation_ref", self.conversation_ref, _clean_conversation_ref
        )
        return self

    def _visitor_text(self, key: str) -> Optional[str]:
        """visitor that is not an object, and phone / bsuid that are not
        strings, count as none. The phone is normalized by the service."""
        visitor = self.visitor if isinstance(self.visitor, dict) else {}
        value = visitor.get(key)
        return value if isinstance(value, str) else None

    def service_kwargs(self) -> dict:
        """Plain values for chatbot_purge_service.purge_messages; `before` is
        still as parsed (the router turns it into naive UTC)."""
        return {
            "conversation_ref": self.conversation_ref,
            "before": self.before,
            "phone": self._visitor_text("phone"),
            "bsuid": self._visitor_text("bsuid"),
        }
