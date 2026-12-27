import re
from datetime import date, datetime
from decimal import Decimal
from typing import Literal, Optional, Union

from pydantic import BaseModel, field_validator

# ai_chatbot_demo industry bots, by their bot id.
DealSource = Literal["banking", "food", "hotel", "realestate", "retail", "saas"]

# Exact values only: "Lost" would pass the case-insensitive enum column yet skip
# the lost rules (docs/deal-lost-reason.md 4.1).
DealStatus = Literal["lead", "following", "negotiating", "won", "lost"]

# docs/deal-lost-reason.md 3.1.
LostReason = Literal["price", "competitor", "budget", "no_need", "unfit", "unreachable", "other"]

LOST_NOTE_MAX_LENGTH = 300

# docs/sales-forecast.md 4.1: catches a mistyped year.
EXPECTED_CLOSE_MIN = date(2000, 1, 1)
EXPECTED_CLOSE_MAX = date(2099, 12, 31)
_ISO_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")


def _parse_expected_close(v: object) -> date:
    # The written form is checked first: Pydantic would otherwise take some
    # numbers as timestamps and a midnight datetime as a date (section 10, item 7).
    if not isinstance(v, str) or not _ISO_DATE.fullmatch(v):
        raise ValueError("Expected close date must be a YYYY-MM-DD string")
    try:
        parsed = date.fromisoformat(v)
    except ValueError:
        raise ValueError("Expected close date is not a valid date") from None
    if not EXPECTED_CLOSE_MIN <= parsed <= EXPECTED_CLOSE_MAX:
        raise ValueError("Expected close date must be between 2000-01-01 and 2099-12-31")
    return parsed


class DealCreate(BaseModel):
    contact_id: str
    title: Optional[str] = None
    status: DealStatus = "lead"
    priority: str = "mid"
    amount: Decimal = Decimal("0.00")
    assigned_to: Optional[str] = None
    source: Optional[DealSource] = None
    expected_close_date: Optional[date] = None

    @field_validator("amount")
    @classmethod
    def amount_non_negative(cls, v: Decimal) -> Decimal:
        if v < 0:
            raise ValueError("Amount must be non-negative")
        return v

    @field_validator("expected_close_date", mode="before")
    @classmethod
    def expected_close_written_as_date(cls, v: object) -> Optional[date]:
        # Not sent and null are both empty; an empty string is not taken here.
        if v is None:
            return None
        return _parse_expected_close(v)


class DealUpdate(BaseModel):
    title: Optional[str] = None
    status: Optional[DealStatus] = None
    priority: Optional[str] = None
    amount: Optional[Decimal] = None
    assigned_to: Optional[str] = None
    # null means not sent; an empty note is passed on and clears it.
    lost_reason: Optional[LostReason] = None
    lost_note: Optional[str] = None
    # null means not sent; an empty string is passed on and clears it.
    expected_close_date: Optional[Union[date, Literal[""]]] = None

    @field_validator("amount")
    @classmethod
    def amount_non_negative(cls, v: Optional[Decimal]) -> Optional[Decimal]:
        if v is not None and v < 0:
            raise ValueError("Amount must be non-negative")
        return v

    @field_validator("expected_close_date", mode="before")
    @classmethod
    def expected_close_written_as_date(cls, v: object) -> Union[date, str, None]:
        if v is None or v == "":
            return v
        return _parse_expected_close(v)

    @field_validator("lost_note")
    @classmethod
    def lost_note_stripped_and_capped(cls, v: Optional[str]) -> Optional[str]:
        # Counted after trimming (docs/deal-lost-reason.md section 10, item 3).
        if v is None:
            return None
        v = v.strip()
        if len(v) > LOST_NOTE_MAX_LENGTH:
            raise ValueError(f"Note must be at most {LOST_NOTE_MAX_LENGTH} characters")
        return v


class DealResponse(BaseModel):
    id: str
    contact_id: str
    contact_name: Optional[str] = None
    contact_company: Optional[str] = None
    title: Optional[str] = None
    status: str
    priority: str
    amount: Decimal
    source: Optional[str] = None
    assigned_to: Optional[str] = None
    assigned_to_name: Optional[str] = None
    won_at: Optional[datetime] = None
    lost_reason: Optional[str] = None
    lost_note: Optional[str] = None
    lost_at: Optional[datetime] = None
    # Its project that is not deleted (docs/won-deal-to-project.md 4.3).
    project_id: Optional[str] = None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}
