"""The company profile, kept under one key of the `settings` table
(docs/quotation.md 3.2 and 4.2).

Everyone logged in reads it, only an admin replaces it. The tax rate is stored
and returned as a two-decimal string: a `Decimal` cannot go into the JSON
column. Writing only flushes; the router commits.
"""

from decimal import Decimal

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.setting import Setting
from app.schemas.company_profile import CompanyProfileUpdate
from app.utils.money import money_str

COMPANY_PROFILE_KEY = "company_profile"
# What an issued quotation copies into `seller`, under the same names (section
# 11 item 10); the default tax rate and terms are not copied.
SELLER_FIELDS = ("name", "address", "phone", "email", "sst_no")
_TEXT_FIELDS = (*SELLER_FIELDS, "default_terms")


async def get_company_profile(db: AsyncSession) -> dict:
    """The whole profile; never filled in, every text is empty and the tax rate
    0.00."""
    row = await db.get(Setting, COMPANY_PROFILE_KEY)
    stored = row.value if row and isinstance(row.value, dict) else {}
    profile = {field: str(stored.get(field) or "") for field in _TEXT_FIELDS}
    profile["default_tax_rate"] = money_str(Decimal(str(stored.get("default_tax_rate") or "0")))
    return profile


async def get_seller(db: AsyncSession) -> dict:
    """The five fields an issued quotation copies."""
    profile = await get_company_profile(db)
    return {field: profile[field] for field in SELLER_FIELDS}


async def replace_company_profile(db: AsyncSession, body: CompanyProfileUpdate) -> None:
    """Replace the whole profile with `body`. Two admins saving the first one
    at once may make the later fail; saving again is enough (section 11 item 9)."""
    value = {field: getattr(body, field) for field in _TEXT_FIELDS}
    value["default_tax_rate"] = money_str(body.default_tax_rate)
    row = await db.get(Setting, COMPANY_PROFILE_KEY)
    if row is None:
        db.add(Setting(key=COMPANY_PROFILE_KEY, value=value))
    else:
        row.value = value
    await db.flush()
