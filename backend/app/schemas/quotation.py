"""Quotation request bodies: drafts and issuing (docs/quotation.md 4.1, 4.4 and
section 11 items 6 and 11).

Text is trimmed before its length is checked; the customer address and the
item descriptions are made one line, the terms keep their newlines. Numbers
come as strings or JSON numbers, are checked, then made two decimals (a
negative zero is 0.00) before anything is computed. Totals sent along are
ignored like every other extra key: the subtotal limit and the discount are
checked with `quotation_calc.calculate`, the same function that computes what
is stored.
"""

from decimal import Decimal

from pydantic import BaseModel, Field, field_validator, model_validator

from app.services.quotation_calc import calculate
from app.utils.money import round_money
from app.utils.text import one_line

ITEMS_MIN = 1
ITEMS_MAX = 50
DESCRIPTION_MAX_LENGTH = 300
UNIT_MAX_LENGTH = 20
QUANTITY_MAX = Decimal("999999.99")
UNIT_PRICE_MAX = Decimal("9999999.99")
SUBTOTAL_MAX = Decimal("9999999999.99")
TAX_RATE_MAX = Decimal("100")
VALIDITY_DAYS_MIN = 1
VALIDITY_DAYS_MAX = 365
DEFAULT_VALIDITY_DAYS = 30
TERMS_MAX_LENGTH = 1000
CUSTOMER_NAME_MAX_LENGTH = 100
CUSTOMER_COMPANY_MAX_LENGTH = 200
CUSTOMER_ADDRESS_MAX_LENGTH = 300


def _capped(v: str, limit: int) -> str:
    if len(v) > limit:
        raise ValueError(f"Must be at most {limit} characters")
    return v


def _two_places(v: Decimal, label: str) -> Decimal:
    if not v.is_finite():
        raise ValueError(f"{label} must be a number")
    # Places are counted on the value, so 18.500 is two places and 1e1 none.
    if v.normalize().as_tuple().exponent < -2:
        raise ValueError(f"{label} takes at most two decimals")
    return v


def _in_range(v: Decimal, label: str, low: Decimal, high: Decimal, *, low_open=False) -> Decimal:
    # The range is checked before rounding: a huge value cannot be quantized.
    if (v <= low if low_open else v < low) or v > high:
        raise ValueError(f"{label} is out of range")
    return round_money(v)


class QuotationItemIn(BaseModel):
    description: str
    quantity: Decimal
    unit: str = ""
    unit_price: Decimal

    @field_validator("description")
    @classmethod
    def description_one_line(cls, v: str) -> str:
        v = one_line(v)
        if not v:
            raise ValueError("Description is required")
        return _capped(v, DESCRIPTION_MAX_LENGTH)

    @field_validator("unit")
    @classmethod
    def unit_trimmed(cls, v: str) -> str:
        return _capped(v.strip(), UNIT_MAX_LENGTH)

    @field_validator("quantity")
    @classmethod
    def quantity_in_range(cls, v: Decimal) -> Decimal:
        _two_places(v, "Quantity")
        return _in_range(v, "Quantity", Decimal("0"), QUANTITY_MAX, low_open=True)

    @field_validator("unit_price")
    @classmethod
    def unit_price_in_range(cls, v: Decimal) -> Decimal:
        _two_places(v, "Unit price")
        return _in_range(v, "Unit price", Decimal("0"), UNIT_PRICE_MAX)


class QuotationFields(BaseModel):
    """What a draft's form edits; shared by creating and replacing."""

    customer_name: str
    customer_company: str = ""
    customer_address: str = ""
    items: list[QuotationItemIn] = Field(min_length=ITEMS_MIN, max_length=ITEMS_MAX)
    discount: Decimal = Decimal("0.00")
    tax_rate: Decimal = Decimal("0.00")
    validity_days: int = Field(DEFAULT_VALIDITY_DAYS, ge=VALIDITY_DAYS_MIN, le=VALIDITY_DAYS_MAX)
    terms: str = ""

    @field_validator("customer_name")
    @classmethod
    def customer_name_required(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("Customer name is required")
        return _capped(v, CUSTOMER_NAME_MAX_LENGTH)

    @field_validator("customer_company")
    @classmethod
    def customer_company_trimmed(cls, v: str) -> str:
        return _capped(v.strip(), CUSTOMER_COMPANY_MAX_LENGTH)

    @field_validator("customer_address")
    @classmethod
    def customer_address_one_line(cls, v: str) -> str:
        return _capped(one_line(v), CUSTOMER_ADDRESS_MAX_LENGTH)

    @field_validator("terms")
    @classmethod
    def terms_keep_newlines(cls, v: str) -> str:
        return _capped(v.strip(), TERMS_MAX_LENGTH)

    @field_validator("discount")
    @classmethod
    def discount_in_range(cls, v: Decimal) -> Decimal:
        # Up to the subtotal, checked once the items are known.
        _two_places(v, "Discount")
        return _in_range(v, "Discount", Decimal("0"), SUBTOTAL_MAX)

    @field_validator("tax_rate")
    @classmethod
    def tax_rate_in_range(cls, v: Decimal) -> Decimal:
        _two_places(v, "Tax rate")
        return _in_range(v, "Tax rate", Decimal("0"), TAX_RATE_MAX)

    @model_validator(mode="after")
    def subtotal_and_discount(self):
        totals = calculate(
            [(item.quantity, item.unit_price) for item in self.items],
            self.discount,
            self.tax_rate,
        )
        if totals.subtotal > SUBTOTAL_MAX:
            raise ValueError("Subtotal is over the limit")
        if self.discount > totals.subtotal:
            raise ValueError("Discount cannot be more than the subtotal")
        return self


class QuotationCreate(QuotationFields):
    deal_id: str


class QuotationUpdate(QuotationFields):
    version: int


class QuotationIssue(BaseModel):
    """Issuing (section 11 item 6): the version the page saw, and whether the
    deal's amount follows; not sent is false."""

    version: int
    update_deal_amount: bool = False
