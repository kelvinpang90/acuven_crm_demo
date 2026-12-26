"""The company profile PUT body (docs/quotation.md 3.2, 4.1 and section 11 item 11).

Text is trimmed before its length is checked; the address is made one line,
the terms keep their newlines. Only `name` is required: other text not sent is
an empty string and the tax rate not sent is 0, but null is a 422.
"""

from decimal import Decimal

from pydantic import BaseModel, field_validator

from app.utils.money import round_money
from app.utils.text import one_line

NAME_MAX_LENGTH = 100
ADDRESS_MAX_LENGTH = 300
PHONE_MAX_LENGTH = 50
EMAIL_MAX_LENGTH = 100
SST_NO_MAX_LENGTH = 50
DEFAULT_TERMS_MAX_LENGTH = 1000
TAX_RATE_MAX = Decimal("100")


def _capped(v: str, limit: int) -> str:
    if len(v) > limit:
        raise ValueError(f"Must be at most {limit} characters")
    return v


class CompanyProfileUpdate(BaseModel):
    name: str
    address: str = ""
    phone: str = ""
    email: str = ""
    sst_no: str = ""
    # A string or a number; "1e1" and "-0.00" are accepted as 10.00 and 0.00.
    default_tax_rate: Decimal = Decimal("0.00")
    default_terms: str = ""

    @field_validator("name")
    @classmethod
    def name_required(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("Name is required")
        return _capped(v, NAME_MAX_LENGTH)

    @field_validator("address")
    @classmethod
    def address_one_line(cls, v: str) -> str:
        return _capped(one_line(v), ADDRESS_MAX_LENGTH)

    @field_validator("phone")
    @classmethod
    def phone_trimmed(cls, v: str) -> str:
        return _capped(v.strip(), PHONE_MAX_LENGTH)

    @field_validator("email")
    @classmethod
    def email_trimmed(cls, v: str) -> str:
        return _capped(v.strip(), EMAIL_MAX_LENGTH)

    @field_validator("sst_no")
    @classmethod
    def sst_no_trimmed(cls, v: str) -> str:
        return _capped(v.strip(), SST_NO_MAX_LENGTH)

    @field_validator("default_terms")
    @classmethod
    def terms_keep_newlines(cls, v: str) -> str:
        return _capped(v.strip(), DEFAULT_TERMS_MAX_LENGTH)

    @field_validator("default_tax_rate")
    @classmethod
    def tax_rate_in_range(cls, v: Decimal) -> Decimal:
        if not v.is_finite():
            raise ValueError("Tax rate must be a number")
        # Places are counted on the value, so 10.500 is two places and 1e1 none.
        if v.normalize().as_tuple().exponent < -2:
            raise ValueError("Tax rate takes at most two decimals")
        if v < 0 or v > TAX_RATE_MAX:
            raise ValueError("Tax rate must be between 0 and 100")
        return round_money(v)
