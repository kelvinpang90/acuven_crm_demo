"""Quotation drafts: prefill, list, read, create, replace and delete
(docs/quotation.md 4.1, 4.2, 4.4 and section 11).

Whoever may see a deal may work on its quotations. Every function first asks
`visible_deal`, so a deal or quotation that cannot be seen, does not exist, or
whose deal or customer is deleted is the same NOT_FOUND, for an admin too.
Replacing and deleting are each one conditional statement; when it hits no
row nothing is written and QUOTATION_CHANGED is raised. Every check comes
before the write: the session is committed even when the router answers with
an error. Writing only flushes; the router commits. No activity is logged, the
deal is not changed and customer details are not written to the log.

Amounts, quantities and rates are returned and kept in `items` as two-decimal
strings (`money_str`).
"""

from datetime import date, datetime, timedelta, timezone
from typing import Optional

from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.contact import Contact
from app.models.deal import Deal
from app.models.quotation import Quotation
from app.models.user import User
from app.schemas.quotation import (
    CUSTOMER_ADDRESS_MAX_LENGTH,
    DEFAULT_VALIDITY_DAYS,
    DESCRIPTION_MAX_LENGTH,
    QuotationCreate,
    QuotationFields,
    QuotationUpdate,
)
from app.services.access_service import may_access_contact, visible_deal
from app.services.company_profile_service import get_company_profile
from app.services.quotation_calc import calculate
from app.utils.money import money_str
from app.utils.text import one_line

DRAFT = "draft"
ISSUED = "issued"
# Malaysia keeps UTC+8 all year.
_MALAYSIA = timezone(timedelta(hours=8))


class QuotationError(Exception):
    """`code` is NOT_FOUND or QUOTATION_CHANGED; raised before anything is
    written."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


# ---------------------------------------------------------------------------
# Queries
# ---------------------------------------------------------------------------


async def get_prefill(db: AsyncSession, user: User, deal_id: str) -> dict:
    """What the new-quotation form is filled with (4.3 and section 11 item 4).

    The address only when `user` may also open the customer, whose owner can
    differ from the deal's after a reassignment.
    """
    deal, contact = await _visible(db, user, deal_id)
    address = ""
    if await may_access_contact(db, user, contact.id):
        address = one_line(contact.address, CUSTOMER_ADDRESS_MAX_LENGTH)
    profile = await get_company_profile(db)
    return {
        "deal": _deal_to_dict(deal, contact),
        "customer_name": contact.name,
        "customer_company": contact.company or "",
        "customer_address": address,
        "items": [
            {
                "description": one_line(deal.title, DESCRIPTION_MAX_LENGTH),
                "quantity": "1.00",
                "unit": "",
                "unit_price": "",
            }
        ],
        "discount": "0.00",
        "tax_rate": profile["default_tax_rate"],
        "terms": profile["default_terms"],
        "validity_days": DEFAULT_VALIDITY_DAYS,
    }


async def list_quotations(db: AsyncSession, user: User, deal_id: str) -> dict:
    """The deal's quotations, newest first (section 11 item 2)."""
    deal, contact = await _visible(db, user, deal_id)
    result = await db.execute(
        select(Quotation).where(Quotation.deal_id == deal_id).order_by(Quotation.id.desc())
    )
    today = malaysia_today()
    return {
        "deal": _deal_to_dict(deal, contact),
        "quotations": [
            {
                "id": q.id,
                "number": quotation_number(q),
                "status": q.status,
                "expired": _expired(q, today),
                "issue_date": _date_str(q.issue_date),
                "valid_until": _date_str(q.valid_until),
                "total": money_str(q.total),
            }
            for q in result.scalars().all()
        ],
    }


async def get_quotation(db: AsyncSession, user: User, quotation_id: int) -> dict:
    deal, contact = await _visible_quotation_deal(db, user, quotation_id)
    quotation = await _reload(db, quotation_id)
    if quotation is None:
        raise QuotationError("NOT_FOUND")
    return quotation_to_dict(quotation, deal, contact)


# ---------------------------------------------------------------------------
# Mutations
# ---------------------------------------------------------------------------


async def create_quotation(db: AsyncSession, user: User, body: QuotationCreate) -> dict:
    """A new draft of `body.deal_id`, version 1, computed here (4.1)."""
    deal, contact = await _visible(db, user, body.deal_id)
    now = datetime.utcnow()
    quotation = Quotation(
        deal_id=deal.id,
        status=DRAFT,
        version=1,
        created_by=user.id,
        created_at=now,
        updated_at=now,
        **_computed_columns(body),
    )
    db.add(quotation)
    await db.flush()
    quotation_id = quotation.id
    return quotation_to_dict(await _reload(db, quotation_id), deal, contact)


async def update_quotation(
    db: AsyncSession, user: User, quotation_id: int, body: QuotationUpdate
) -> dict:
    """Replace a whole draft whose version is `body.version` (4.4); the version
    goes up by 1. Read again afterwards: the conditional update does not touch
    objects in the session."""
    deal, contact = await _visible_quotation_deal(db, user, quotation_id)
    values = _computed_columns(body)
    result = await db.execute(
        update(Quotation)
        .where(
            Quotation.id == quotation_id,
            Quotation.status == DRAFT,
            Quotation.version == body.version,
        )
        .values(**values, version=Quotation.version + 1, updated_at=datetime.utcnow())
        .execution_options(synchronize_session=False)
    )
    if result.rowcount != 1:
        raise QuotationError("QUOTATION_CHANGED")
    return quotation_to_dict(await _reload(db, quotation_id), deal, contact)


async def delete_quotation(db: AsyncSession, user: User, quotation_id: int) -> None:
    """Delete a draft for good, whatever its version (4.4)."""
    await _visible_quotation_deal(db, user, quotation_id)
    result = await db.execute(
        delete(Quotation)
        .where(Quotation.id == quotation_id, Quotation.status == DRAFT)
        .execution_options(synchronize_session=False)
    )
    if result.rowcount != 1:
        raise QuotationError("QUOTATION_CHANGED")


# ---------------------------------------------------------------------------
# Shapes
# ---------------------------------------------------------------------------


def malaysia_today() -> date:
    return datetime.now(_MALAYSIA).date()


def quotation_number(quotation: Quotation) -> Optional[str]:
    """`CQ-` and at least five digits of the id once issued; a draft has none."""
    if quotation.status != ISSUED:
        return None
    return f"CQ-{quotation.id:05d}"


def quotation_to_dict(quotation: Quotation, deal: Deal, contact: Contact) -> dict:
    """The whole quotation (section 11 item 1); no `created_by` or `issued_by`."""
    return {
        "id": quotation.id,
        "number": quotation_number(quotation),
        "deal_id": quotation.deal_id,
        "status": quotation.status,
        "expired": _expired(quotation, malaysia_today()),
        "version": quotation.version,
        "customer_name": quotation.customer_name,
        "customer_company": quotation.customer_company,
        "customer_address": quotation.customer_address,
        "items": [dict(item) for item in quotation.items],
        "subtotal": money_str(quotation.subtotal),
        "discount": money_str(quotation.discount),
        "tax_rate": money_str(quotation.tax_rate),
        "tax_amount": money_str(quotation.tax_amount),
        "total": money_str(quotation.total),
        "terms": quotation.terms,
        "validity_days": quotation.validity_days,
        "issue_date": _date_str(quotation.issue_date),
        "valid_until": _date_str(quotation.valid_until),
        "seller": quotation.seller,
        "issued_at": _datetime_str(quotation.issued_at),
        "created_at": _datetime_str(quotation.created_at),
        "updated_at": _datetime_str(quotation.updated_at),
        "deal": _deal_to_dict(deal, contact),
    }


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


async def _visible(db: AsyncSession, user: User, deal_id: str) -> tuple[Deal, Contact]:
    found = await visible_deal(db, user, deal_id)
    if not found:
        raise QuotationError("NOT_FOUND")
    return found


async def _visible_quotation_deal(
    db: AsyncSession, user: User, quotation_id: int
) -> tuple[Deal, Contact]:
    """The quotation's deal and customer when `user` may see them (section 11
    item 7). Only the deal id is read, so no stale object stays in the session."""
    deal_id = (
        await db.execute(select(Quotation.deal_id).where(Quotation.id == quotation_id))
    ).scalar_one_or_none()
    if deal_id is None:
        raise QuotationError("NOT_FOUND")
    return await _visible(db, user, deal_id)


async def _reload(db: AsyncSession, quotation_id: int) -> Optional[Quotation]:
    result = await db.execute(
        select(Quotation)
        .where(Quotation.id == quotation_id)
        .execution_options(populate_existing=True)
    )
    return result.scalar_one_or_none()


def _computed_columns(body: QuotationFields) -> dict:
    """The columns a draft's form sets, with the amounts computed by
    `calculate`; totals sent by the page are never read."""
    totals = calculate(
        [(item.quantity, item.unit_price) for item in body.items], body.discount, body.tax_rate
    )
    return {
        "customer_name": body.customer_name,
        "customer_company": body.customer_company,
        "customer_address": body.customer_address,
        "items": [
            {
                "description": item.description,
                "quantity": money_str(item.quantity),
                "unit": item.unit,
                "unit_price": money_str(item.unit_price),
                "amount": money_str(amount),
            }
            for item, amount in zip(body.items, totals.amounts)
        ],
        "subtotal": totals.subtotal,
        "discount": totals.discount,
        "tax_rate": body.tax_rate,
        "tax_amount": totals.tax_amount,
        "total": totals.total,
        "terms": body.terms,
        "validity_days": body.validity_days,
    }


def _deal_to_dict(deal: Deal, contact: Contact) -> dict:
    return {
        "id": deal.id,
        "title": deal.title,
        "status": deal.status,
        "contact_name": contact.name,
        "amount": money_str(deal.amount),
    }


def _expired(quotation: Quotation, today: date) -> bool:
    """Issued and past its last valid day; on that day it is not expired yet."""
    return (
        quotation.status == ISSUED
        and quotation.valid_until is not None
        and quotation.valid_until < today
    )


def _date_str(value: Optional[date]) -> Optional[str]:
    return value.isoformat() if value else None


def _datetime_str(value: Optional[datetime]) -> Optional[str]:
    return value.isoformat() if value else None
