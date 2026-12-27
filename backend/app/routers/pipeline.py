from datetime import datetime, timezone
from typing import Annotated, Literal, Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.dependencies import get_current_user
from app.models.contact import Contact
from app.models.deal import Deal
from app.models.user import User
from app.schemas.deal import DealSource
from app.services import forecast_service, project_service
from app.utils.response import ok

router = APIRouter()

STAGES = ["lead", "following", "negotiating", "won", "lost"]

# The six bucket codes of docs/sales-forecast.md 4.2.
CloseBucket = Literal["overdue", "this_month", "next_month", "third_month", "later", "none"]


def _now() -> datetime:
    return datetime.now(timezone.utc)


@router.get("")
async def get_pipeline(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    # docs/pipeline-filter.md 4.1: all optional; only `search` may be empty.
    search: Optional[str] = Query(None, max_length=100),
    owner: Optional[str] = Query(None, min_length=1, max_length=36),
    source: Optional[Literal[DealSource, "none"]] = Query(None),
    priority: Optional[Literal["high", "mid", "low"]] = Query(None),
    close: Optional[CloseBucket] = Query(None),
    limit: int = Query(100, ge=100, le=500),
):
    # Scope by role via Deal.assigned_to
    base_where = [Deal.deleted_at.is_(None)]

    if current_user.role == "sales":
        base_where.append(Deal.assigned_to == current_user.id)
    elif current_user.role == "manager":
        team_q = select(User.id).where(User.manager_id == current_user.id)
        team_result = await db.execute(team_q)
        team_ids = [r for r in team_result.scalars().all()]
        team_ids.append(current_user.id)
        base_where.append(Deal.assigned_to.in_(team_ids))

    # Exclude deals whose contact is archived or deleted
    base_where.append(
        Deal.contact_id.in_(
            select(Contact.id).where(
                Contact.deleted_at.is_(None),
                Contact.is_archived == 0,
            )
        )
    )

    # Owners of the deals in scope, before any filter (docs/pipeline-filter.md 4.2):
    # the inner join drops unassigned deals and owners with no user row.
    r = await db.execute(
        select(User.id, User.name, User.is_active)
        .join(Deal, Deal.assigned_to == User.id)
        .where(*base_where)
        .distinct()
        .order_by(User.name, User.id)
    )
    owners = [{"id": row.id, "name": row.name, "is_active": bool(row.is_active)} for row in r.all()]

    # Filters narrow the role scope above, never widen it (4.1).
    filter_where = []
    term = search.strip() if search else ""
    if term:
        # autoescape makes %, _ and / match literally; phone and email are not searched.
        filter_where.append(
            or_(
                Deal.title.icontains(term, autoescape=True),
                Deal.contact_id.in_(
                    select(Contact.id).where(
                        or_(
                            Contact.name.icontains(term, autoescape=True),
                            Contact.company.icontains(term, autoescape=True),
                        )
                    )
                ),
            )
        )
    if owner is not None:
        filter_where.append(
            Deal.assigned_to.is_(None) if owner == "none" else Deal.assigned_to == owner
        )
    if source is not None:
        filter_where.append(Deal.source.is_(None) if source == "none" else Deal.source == source)
    if priority is not None:
        filter_where.append(Deal.priority == priority)
    if close is not None:
        # Open deals of one bucket only (docs/sales-forecast.md 4.4), so the won
        # and lost columns come back empty; today is the UTC date, read once.
        today = _now().astimezone(timezone.utc).date()
        filter_where.extend(forecast_service.close_conditions(close, today))

    stages = []
    for status in STAGES:
        # Count + sum of every matching deal, not just the returned cards
        r = await db.execute(
            select(
                func.count(Deal.id),
                func.coalesce(func.sum(Deal.amount), 0),
            ).where(*base_where, *filter_where, Deal.status == status)
        )
        count, total_value = r.one()

        # Deals with contact info and assigned user name
        r = await db.execute(
            select(Deal, Contact.name, Contact.company, User.name.label("assigned_to_name"))
            .join(Contact, Contact.id == Deal.contact_id)
            .outerjoin(User, User.id == Deal.assigned_to)
            .where(*base_where, *filter_where, Deal.status == status)
            .order_by(Deal.amount.desc(), Deal.id)
            .limit(limit)
        )
        deals = [
            {
                "id": row.Deal.id,
                "contact_id": row.Deal.contact_id,
                "contact_name": row.name,
                "contact_company": row.company,
                "title": row.Deal.title,
                "amount": float(row.Deal.amount),
                "source": row.Deal.source,
                "priority": row.Deal.priority,
                "status": row.Deal.status,
                "assigned_to": row.Deal.assigned_to,
                "assigned_to_name": row.assigned_to_name,
                "lost_reason": row.Deal.lost_reason,
                "lost_note": row.Deal.lost_note,
                "lost_at": row.Deal.lost_at.isoformat() if row.Deal.lost_at else None,
                "expected_close_date": (
                    row.Deal.expected_close_date.isoformat()
                    if row.Deal.expected_close_date
                    else None
                ),
                "updated_at": row.Deal.updated_at.isoformat() if row.Deal.updated_at else None,
            }
            for row in r.all()
        ]

        stages.append(
            {
                "status": status,
                "count": count,
                "total_value": float(total_value),
                "deals": deals,
            }
        )

    # One lookup for the cards of every stage (docs/won-deal-to-project.md 4.3).
    cards = [deal for stage in stages for deal in stage["deals"]]
    project_ids = await project_service.project_ids_by_deal(db, [d["id"] for d in cards])
    for card in cards:
        card["project_id"] = project_ids.get(card["id"])

    return ok(data={"stages": stages, "owners": owners})
