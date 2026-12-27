import uuid
from datetime import datetime
from decimal import Decimal
from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.activity import Activity
from app.models.contact import Contact
from app.models.deal import Deal
from app.models.user import User
from app.services import project_service

VALID_STATUSES = {"lead", "following", "negotiating", "won", "lost"}
VALID_PRIORITIES = {"high", "mid", "low"}

# Kept out of the plain field copy in update_deal: they follow the status rules
# of docs/deal-lost-reason.md 4.1 instead.
_LOST_FIELDS = {"lost_reason", "lost_note", "lost_at"}
# Its empty string means clear and must not reach the date column
# (docs/sales-forecast.md 4.1).
_DATE_FIELDS = {"expected_close_date"}


class DealRuleError(Exception):
    """A deal rule failed; the router turns `code` into a 400. Raised before the
    deal is touched, so nothing of the request is stored."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


async def create_deal(
    db: AsyncSession,
    contact_id: str,
    data: dict,
    creator_id: str,
) -> dict:
    status = data.get("status", "lead")
    contact = await _get_contact(db, contact_id)
    deal = Deal(
        id=str(uuid.uuid4()),
        contact_id=contact_id,
        title=data.get("title"),
        status=status,
        priority=data.get("priority", "mid"),
        amount=Decimal(str(data.get("amount", "0.00"))),
        source=data.get("source"),
        expected_close_date=data.get("expected_close_date"),
        assigned_to=data.get("assigned_to") or (contact.assigned_to if contact else None),
        won_at=datetime.utcnow() if status == "won" else None,
        # Created as lost: the time is kept, the reason left empty (4.2).
        lost_at=datetime.utcnow() if status == "lost" else None,
    )
    db.add(deal)
    await db.flush()
    return await _deal_to_dict(db, deal)


async def list_deals(
    db: AsyncSession,
    current_user: User,
    contact_id: Optional[str] = None,
) -> list[dict]:
    scope = await _scope_conditions(db, current_user)
    query = select(Deal).where(Deal.deleted_at.is_(None), *scope)
    if contact_id:
        query = query.where(Deal.contact_id == contact_id)
    query = query.order_by(Deal.created_at.desc())
    result = await db.execute(query)
    deals = result.scalars().all()
    # One query for every deal's project (docs/won-deal-to-project.md 4.3).
    project_ids = await project_service.project_ids_by_deal(db, [d.id for d in deals])
    return [await _deal_to_dict(db, d, project_ids) for d in deals]


async def get_deal(db: AsyncSession, deal_id: str) -> Optional[dict]:
    result = await db.execute(select(Deal).where(Deal.id == deal_id, Deal.deleted_at.is_(None)))
    deal = result.scalar_one_or_none()
    if not deal:
        return None
    return await _deal_to_dict(db, deal)


async def update_deal(
    db: AsyncSession,
    deal_id: str,
    data: dict,
    updater_id: str,
) -> Optional[dict]:
    result = await db.execute(select(Deal).where(Deal.id == deal_id, Deal.deleted_at.is_(None)))
    deal = result.scalar_one_or_none()
    if not deal:
        return None

    old_status = deal.status
    new_status = data.get("status")
    result_status = new_status or old_status

    # The resulting reason and note: the request's when it carries one, else the
    # deal's (docs/deal-lost-reason.md 4.1). None means not sent; an empty or
    # blank note clears it.
    result_reason = data["lost_reason"] if data.get("lost_reason") is not None else deal.lost_reason
    if data.get("lost_note") is not None:
        result_note = data["lost_note"].strip() or None
    else:
        result_note = deal.lost_note

    # Every check before anything is assigned: the session is committed even
    # when the router answers with an error. A missing reason is reported before
    # a missing note (10.2).
    if result_status == "lost" and old_status != "lost" and data.get("lost_reason") is None:
        raise DealRuleError("LOST_REASON_REQUIRED")
    if result_status == "lost" and result_reason == "other" and not (result_note or "").strip():
        raise DealRuleError("LOST_NOTE_REQUIRED")

    for key, value in data.items():
        if key not in _LOST_FIELDS | _DATE_FIELDS and value is not None and hasattr(deal, key):
            setattr(deal, key, value)
    # None means not sent; an empty string clears it. Never touched by the
    # status rules below.
    if data.get("expected_close_date") is not None:
        deal.expected_close_date = data["expected_close_date"] or None
    deal.updated_at = datetime.utcnow()

    # Maintain lost_reason, lost_note and lost_at: all empty unless lost.
    if result_status == "lost":
        if old_status != "lost":
            deal.lost_at = datetime.utcnow()
        deal.lost_reason = result_reason
        deal.lost_note = result_note
    elif old_status == "lost":
        deal.lost_reason = None
        deal.lost_note = None
        deal.lost_at = None

    # Maintain won_at
    if new_status and new_status != old_status:
        if new_status == "won":
            deal.won_at = datetime.utcnow()
        elif old_status == "won":
            deal.won_at = None

        # Log status change as Activity. The reason and note given when it
        # became lost stay readable here after it is reopened (10.4).
        content = f"Deal status changed from {old_status} to {new_status}"
        if new_status == "lost":
            if result_reason:
                content += f". Reason: {result_reason}"
            if result_note:
                content += f". Note: {result_note}"
        activity = Activity(
            id=str(uuid.uuid4()),
            contact_id=deal.contact_id,
            deal_id=deal.id,
            user_id=updater_id,
            type="status change",
            content=content,
            follow_date=datetime.utcnow(),
        )
        db.add(activity)

    await db.flush()
    return await _deal_to_dict(db, deal)


async def delete_deal(db: AsyncSession, deal_id: str) -> bool:
    result = await db.execute(select(Deal).where(Deal.id == deal_id, Deal.deleted_at.is_(None)))
    deal = result.scalar_one_or_none()
    if not deal:
        return False
    deal.deleted_at = datetime.utcnow()
    await db.flush()
    return True


async def cascade_delete_by_contact(db: AsyncSession, contact_id: str) -> None:
    result = await db.execute(
        select(Deal).where(Deal.contact_id == contact_id, Deal.deleted_at.is_(None))
    )
    now = datetime.utcnow()
    for deal in result.scalars().all():
        deal.deleted_at = now


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


async def _scope_conditions(db: AsyncSession, current_user: User) -> list:
    if current_user.role == "sales":
        return [Deal.assigned_to == current_user.id]
    if current_user.role == "manager":
        r = await db.execute(
            select(User.id).where(
                (User.manager_id == current_user.id) | (User.id == current_user.id)
            )
        )
        team_ids = [row[0] for row in r.all()]
        return [Deal.assigned_to.in_(team_ids)]
    return []


async def _get_contact(db: AsyncSession, contact_id: str) -> Optional[Contact]:
    result = await db.execute(
        select(Contact).where(Contact.id == contact_id, Contact.deleted_at.is_(None))
    )
    return result.scalar_one_or_none()


async def _deal_to_dict(
    db: AsyncSession, deal: Deal, project_ids: Optional[dict[str, str]] = None
) -> dict:
    """`project_ids` is the deal id -> project id map a list has fetched for
    all its deals at once; a single deal looks its own up."""
    if project_ids is None:
        project_ids = await project_service.project_ids_by_deal(db, [deal.id])

    contact_name = None
    contact_company = None
    contact = await _get_contact(db, deal.contact_id)
    if contact:
        contact_name = contact.name
        contact_company = contact.company

    assigned_to_name = None
    if deal.assigned_to:
        u = await db.execute(select(User.name).where(User.id == deal.assigned_to))
        assigned_to_name = u.scalar()

    return {
        "id": deal.id,
        "contact_id": deal.contact_id,
        "contact_name": contact_name,
        "contact_company": contact_company,
        "title": deal.title,
        "status": deal.status,
        "priority": deal.priority,
        "amount": float(deal.amount),
        "source": deal.source,
        "expected_close_date": (
            deal.expected_close_date.isoformat() if deal.expected_close_date else None
        ),
        "assigned_to": deal.assigned_to,
        "assigned_to_name": assigned_to_name,
        "won_at": deal.won_at.isoformat() if deal.won_at else None,
        "lost_reason": deal.lost_reason,
        "lost_note": deal.lost_note,
        "lost_at": deal.lost_at.isoformat() if deal.lost_at else None,
        "project_id": project_ids.get(deal.id),
        "created_at": deal.created_at.isoformat() if deal.created_at else None,
        "updated_at": deal.updated_at.isoformat() if deal.updated_at else None,
    }
