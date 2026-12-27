"""Close-date buckets and the three-month sales forecast (docs/sales-forecast.md
4.2, 4.3 and section 10, item 2).

`close_conditions` is the only place the six buckets are defined; the forecast
below and the pipeline filter both use it, so the number of deals a forecast
link points at is the number the pipeline shows. Every boundary is a UTC month
start or `today`, taken half-open, so each open deal falls in exactly one bucket.
"""

from datetime import date, datetime, timezone
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.contact import Contact
from app.models.deal import Deal
from app.models.sales_target import SalesTarget
from app.models.user import User
from app.services.access_service import owner_scope

# Fixed assumptions (Q1), negotiating first as the response lists them.
STAGE_PERCENTS: tuple[tuple[str, int], ...] = (
    ("negotiating", 60),
    ("following", 30),
    ("lead", 10),
)
OPEN_STATUSES: tuple[str, ...] = tuple(status for status, _ in STAGE_PERCENTS)

MONTH_BUCKETS = ("this_month", "next_month", "third_month")
BUCKETS = ("overdue", *MONTH_BUCKETS, "later", "none")

_CENT = Decimal("0.01")


def _month_start(day: date, months_ahead: int = 0) -> date:
    index = day.year * 12 + day.month - 1 + months_ahead
    return date(index // 12, index % 12 + 1, 1)


def close_conditions(bucket: str, today: date) -> list[Any]:
    """Predicates for the open deals in `bucket`, `today` being the UTC date.

    Role scope and the customer's deleted/archived state are left to the caller.
    """
    column = Deal.expected_close_date
    starts = [_month_start(today, k) for k in range(1, 4)]
    if bucket == "overdue":
        dated = [column < today]
    elif bucket == "this_month":
        dated = [column >= today, column < starts[0]]
    elif bucket == "next_month":
        dated = [column >= starts[0], column < starts[1]]
    elif bucket == "third_month":
        dated = [column >= starts[1], column < starts[2]]
    elif bucket == "later":
        dated = [column >= starts[2]]
    elif bucket == "none":
        dated = [column.is_(None)]
    else:
        raise ValueError(f"unknown close bucket: {bucket!r}")
    return [Deal.status.in_(OPEN_STATUSES), *dated]


def _money(value: Any) -> Decimal:
    return Decimal(str(value or 0)).quantize(_CENT, rounding=ROUND_HALF_UP)


def _weighted(amount: Decimal, percent: int) -> Decimal:
    return (amount * percent / 100).quantize(_CENT, rounding=ROUND_HALF_UP)


async def _open_by_status(
    db: AsyncSession, where: list[Any], bucket: str, today: date
) -> dict[str, tuple[int, Decimal]]:
    r = await db.execute(
        select(Deal.status, func.count(Deal.id), func.coalesce(func.sum(Deal.amount), 0))
        .where(*where, *close_conditions(bucket, today))
        .group_by(Deal.status)
    )
    return {status: (count, _money(amount)) for status, count, amount in r.all()}


def _total(by_status: dict[str, tuple[int, Decimal]]) -> dict:
    count = sum(c for c, _ in by_status.values())
    amount = sum((a for _, a in by_status.values()), Decimal("0.00"))
    return {"count": count, "amount": float(amount)}


async def build_forecast(db: AsyncSession, *, user: User, now: datetime) -> dict:
    """The forecast of section 4.3 for `user`'s scope as of `now` (timezone-aware)."""
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("now must be timezone-aware")
    today = now.astimezone(timezone.utc).date()

    deal_scope = await owner_scope(db, user, Deal.assigned_to)
    target_scope = await owner_scope(db, user, SalesTarget.user_id)
    open_where = [
        Deal.deleted_at.is_(None),
        Deal.contact_id.in_(
            select(Contact.id).where(Contact.deleted_at.is_(None), Contact.is_archived == 0)
        ),
        *deal_scope,
    ]

    months = []
    for offset, bucket in enumerate(MONTH_BUCKETS):
        start = _month_start(today, offset)
        end = _month_start(today, offset + 1)

        r = await db.execute(
            select(func.count(Deal.id), func.coalesce(func.sum(Deal.amount), 0)).where(
                Deal.deleted_at.is_(None),
                Deal.status == "won",
                Deal.won_at >= datetime(start.year, start.month, 1),
                Deal.won_at < datetime(end.year, end.month, 1),
                *deal_scope,
            )
        )
        won_count, won_amount = r.one()
        won_amount = _money(won_amount)

        by_status = await _open_by_status(db, open_where, bucket, today)
        open_rows = []
        expected = Decimal("0.00")
        for status, percent in STAGE_PERCENTS:
            count, amount = by_status.get(status, (0, Decimal("0.00")))
            weighted = _weighted(amount, percent)
            expected += weighted
            open_rows.append(
                {
                    "status": status,
                    "count": count,
                    "amount": float(amount),
                    "percent": percent,
                    "weighted": float(weighted),
                }
            )
        projected = won_amount + expected

        r = await db.execute(
            select(func.sum(SalesTarget.target_amount)).where(
                SalesTarget.year == start.year,
                SalesTarget.month == start.month,
                *target_scope,
            )
        )
        target = r.scalar()
        target = _money(target) if target is not None else None
        if not target:
            target = None

        months.append(
            {
                "month": f"{start.year:04d}-{start.month:02d}",
                "bucket": bucket,
                "won": {"count": won_count, "amount": float(won_amount)},
                "open": open_rows,
                "expected_amount": float(expected),
                "projected_amount": float(projected),
                "target_amount": float(target) if target is not None else None,
                "gap": float(target - projected) if target is not None else None,
            }
        )

    return {
        "as_of": today.isoformat(),
        "months": months,
        "overdue": _total(await _open_by_status(db, open_where, "overdue", today)),
        "later": _total(await _open_by_status(db, open_where, "later", today)),
        "undated": _total(await _open_by_status(db, open_where, "none", today)),
    }
