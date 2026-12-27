"""CRM-TASK-161: close-date buckets and the three-month forecast.

docs/sales-forecast.md 4.2, 4.3 and section 10, item 2, on the service directly.
AC numbers are this task's acceptance criteria: AC1 the bucket function and its
boundaries, AC2 the time, the open deals and the owner scope, AC3 the weighting
and rounding, AC4 won, target and gap, AC5 the response shape.
"""

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

import pytest
from sqlalchemy import select

from app.models.contact import Contact
from app.models.deal import Deal
from app.models.sales_target import SalesTarget
from app.services.forecast_service import (
    BUCKETS,
    STAGE_PERCENTS,
    build_forecast,
    close_conditions,
)
from tests._people import ADMIN, BOSS, OTHER, REP, seed_people

TODAY = date(2026, 12, 27)
NOW = datetime(2026, 12, 27, 10, 0, tzinfo=timezone.utc)

_seq = 0


def _deal(status="lead", amount="0", close=None, contact="c-mine", owner="u-rep", **extra):
    global _seq
    _seq += 1
    return Deal(
        id=extra.pop("id", f"d-{_seq}"),
        contact_id=contact,
        status=status,
        amount=Decimal(amount),
        expected_close_date=close,
        assigned_to=owner,
        **extra,
    )


def _target(user_id, year, month, amount):
    return SalesTarget(
        user_id=user_id, year=year, month=month, target_amount=Decimal(amount), target_count=0
    )


async def _add(maker, *rows):
    async with maker() as session:
        session.add_all(rows)
        await session.commit()


async def _ids_in(maker, bucket, today):
    async with maker() as session:
        r = await session.execute(select(Deal.id).where(*close_conditions(bucket, today)))
        return set(r.scalars().all())


async def _forecast(maker, user=ADMIN, now=NOW):
    async with maker() as session:
        return await build_forecast(session, user=user, now=now)


def _open(month, status):
    return next(row for row in month["open"] if row["status"] == status)


# --- Buckets (AC1) ---


BOUNDARY_DATES = {
    "yesterday": (date(2026, 12, 26), "overdue"),
    "today": (date(2026, 12, 27), "this_month"),
    "month_end": (date(2026, 12, 31), "this_month"),
    "next_first": (date(2027, 1, 1), "next_month"),
    "next_last": (date(2027, 1, 31), "next_month"),
    "third_first": (date(2027, 2, 1), "third_month"),
    "third_last": (date(2027, 2, 28), "third_month"),
    "after": (date(2027, 3, 1), "later"),
    "undated": (None, "none"),
}


async def test_each_boundary_falls_in_exactly_its_bucket(async_session_maker):
    """AC1: the six buckets of 4.2 at every boundary, each open deal in exactly one."""
    await seed_people(async_session_maker)
    await _add(
        async_session_maker,
        *[
            _deal(status=status, close=close, id=f"{name}-{status}")
            for name, (close, _) in BOUNDARY_DATES.items()
            for status, _ in STAGE_PERCENTS
        ],
    )
    found = {bucket: await _ids_in(async_session_maker, bucket, TODAY) for bucket in BUCKETS}
    for name, (_, bucket) in BOUNDARY_DATES.items():
        for status, _ in STAGE_PERCENTS:
            deal_id = f"{name}-{status}"
            assert [b for b in BUCKETS if deal_id in found[b]] == [bucket], deal_id


async def test_won_or_lost_with_a_date_is_in_no_bucket(async_session_maker):
    """AC1: the buckets hold only the three open statuses, whatever the date."""
    await seed_people(async_session_maker)
    await _add(
        async_session_maker,
        *[
            _deal(status=status, close=close, id=f"{name}-{status}")
            for name, (close, _) in BOUNDARY_DATES.items()
            for status in ("won", "lost")
        ],
    )
    for bucket in BUCKETS:
        assert await _ids_in(async_session_maker, bucket, TODAY) == set()


def test_unknown_bucket_is_refused():
    """AC1: only the six codes of 4.2 have conditions."""
    with pytest.raises(ValueError):
        close_conditions("next_year", TODAY)


@pytest.mark.parametrize(
    "today, expected",
    [
        # January: the year before is overdue, March is the third month.
        (
            date(2027, 1, 15),
            {
                date(2026, 12, 31): "overdue",
                date(2027, 1, 15): "this_month",
                date(2027, 1, 31): "this_month",
                date(2027, 2, 1): "next_month",
                date(2027, 3, 31): "third_month",
                date(2027, 4, 1): "later",
            },
        ),
        # November: the third month is January of the next year.
        (
            date(2026, 11, 30),
            {
                date(2026, 11, 29): "overdue",
                date(2026, 11, 30): "this_month",
                date(2026, 12, 31): "next_month",
                date(2027, 1, 1): "third_month",
                date(2027, 1, 31): "third_month",
                date(2027, 2, 1): "later",
            },
        ),
        # December: both later months are in the next year.
        (
            date(2026, 12, 1),
            {
                date(2026, 11, 30): "overdue",
                date(2026, 12, 1): "this_month",
                date(2027, 1, 1): "next_month",
                date(2027, 2, 28): "third_month",
                date(2027, 3, 1): "later",
            },
        ),
    ],
)
async def test_buckets_across_the_year_end(async_session_maker, today, expected):
    """AC1: the month boundaries roll over the year in January, November and December."""
    await seed_people(async_session_maker)
    await _add(
        async_session_maker,
        *[_deal(close=close, id=close.isoformat()) for close in expected],
    )
    for close, bucket in expected.items():
        for code in BUCKETS:
            assert (close.isoformat() in await _ids_in(async_session_maker, code, today)) == (
                code == bucket
            ), (close, code)


@pytest.mark.parametrize(
    "now, as_of, months",
    [
        (
            datetime(2027, 1, 15, tzinfo=timezone.utc),
            "2027-01-15",
            ["2027-01", "2027-02", "2027-03"],
        ),
        (
            datetime(2026, 11, 30, tzinfo=timezone.utc),
            "2026-11-30",
            ["2026-11", "2026-12", "2027-01"],
        ),
        (
            datetime(2026, 12, 1, tzinfo=timezone.utc),
            "2026-12-01",
            ["2026-12", "2027-01", "2027-02"],
        ),
    ],
)
async def test_forecast_months_across_the_year_end(async_session_maker, now, as_of, months):
    """AC1, AC5: the three months the forecast lists roll over the year."""
    await seed_people(async_session_maker)
    result = await _forecast(async_session_maker, now=now)
    assert result["as_of"] == as_of
    assert [m["month"] for m in result["months"]] == months


async def test_forecast_counts_each_boundary_in_its_bucket(async_session_maker):
    """AC1: the forecast uses the same buckets, so the boundaries land where close_conditions puts them."""
    await seed_people(async_session_maker)
    await _add(
        async_session_maker,
        *[_deal(close=close, amount="100") for close, _ in BOUNDARY_DATES.values()],
    )
    result = await _forecast(async_session_maker)
    this, nxt, third = result["months"]
    assert _open(this, "lead")["count"] == 2
    assert _open(nxt, "lead")["count"] == 2
    assert _open(third, "lead")["count"] == 2
    assert result["overdue"] == {"count": 1, "amount": 100.0}
    assert result["later"] == {"count": 1, "amount": 100.0}
    assert result["undated"] == {"count": 1, "amount": 100.0}


# --- Time, open deals and scope (AC2) ---


async def test_now_is_turned_into_utc(async_session_maker):
    """AC2: 05:00 on 1 January in UTC+8 is still 31 December in UTC."""
    await seed_people(async_session_maker)
    await _add(async_session_maker, _deal(close=date(2026, 12, 31), amount="100"))
    now = datetime(2027, 1, 1, 5, 0, tzinfo=timezone(timedelta(hours=8)))
    result = await _forecast(async_session_maker, now=now)
    assert result["as_of"] == "2026-12-31"
    assert result["months"][0]["month"] == "2026-12"
    assert _open(result["months"][0], "lead")["count"] == 1
    assert result["overdue"]["count"] == 0


async def test_naive_now_is_refused(async_session_maker):
    """AC2: `now` must carry a timezone, or it cannot be turned into UTC."""
    await seed_people(async_session_maker)
    with pytest.raises(ValueError):
        await _forecast(async_session_maker, now=datetime(2026, 12, 27, 10, 0))


async def test_open_deals_skip_deleted_deals_and_archived_or_deleted_customers(
    async_session_maker,
):
    """AC2: as in the pipeline, only live deals of live, unarchived customers count."""
    await seed_people(async_session_maker)
    await _add(
        async_session_maker,
        Contact(
            id="c-archived",
            name="Archived",
            phone="60144444444",
            assigned_to="u-rep",
            is_archived=1,
        ),
        Contact(
            id="c-deleted",
            name="Deleted",
            phone="60155555555",
            assigned_to="u-rep",
            deleted_at=datetime(2026, 12, 1),
        ),
    )
    for close in (
        date(2026, 12, 1),
        TODAY,
        date(2027, 1, 10),
        date(2027, 2, 10),
        date(2027, 5, 1),
        None,
    ):
        await _add(
            async_session_maker,
            _deal(close=close, amount="100", contact="c-archived"),
            _deal(close=close, amount="100", contact="c-deleted"),
            _deal(close=close, amount="100", deleted_at=datetime(2026, 12, 1)),
        )
    result = await _forecast(async_session_maker)
    for month in result["months"]:
        assert all(row["count"] == 0 and row["amount"] == 0 for row in month["open"])
        assert month["expected_amount"] == 0
    for key in ("overdue", "later", "undated"):
        assert result[key] == {"count": 0, "amount": 0.0}


async def _seed_scope(maker):
    await seed_people(maker)
    await _add(
        maker,
        _deal(close=TODAY, amount="100", owner="u-rep"),
        _deal(close=TODAY, amount="200", owner="u-boss"),
        _deal(close=TODAY, amount="400", owner="u-other", contact="c-theirs"),
        _deal(close=TODAY, amount="800", owner=None, contact="c-orphan"),
        _deal(close=None, amount="1000", owner=None, contact="c-orphan"),
        _deal(status="won", amount="10", owner="u-rep", won_at=datetime(2026, 12, 5)),
        _deal(status="won", amount="20", owner="u-boss", won_at=datetime(2026, 12, 5)),
        _deal(
            status="won",
            amount="40",
            owner="u-other",
            contact="c-theirs",
            won_at=datetime(2026, 12, 5),
        ),
        _deal(
            status="won", amount="80", owner=None, contact="c-orphan", won_at=datetime(2026, 12, 5)
        ),
        _target("u-rep", 2026, 12, "1000"),
        _target("u-boss", 2026, 12, "2000"),
        _target("u-other", 2026, 12, "4000"),
    )


@pytest.mark.parametrize(
    "user, open_amount, won_amount, target, undated",
    [
        (REP, 100.0, 10.0, 1000.0, 0),
        (BOSS, 300.0, 30.0, 3000.0, 0),
        (ADMIN, 1500.0, 150.0, 7000.0, 1),
    ],
)
async def test_scope_and_target_follow_the_role(
    async_session_maker, user, open_amount, won_amount, target, undated
):
    """AC2, AC4: sales see their own, a manager adds direct reports, an admin
    sees everything including unassigned deals; the target is summed over the same people."""
    await _seed_scope(async_session_maker)
    month = (await _forecast(async_session_maker, user=user))["months"][0]
    assert _open(month, "lead")["amount"] == open_amount
    assert month["won"]["amount"] == won_amount
    assert month["target_amount"] == target
    result = await _forecast(async_session_maker, user=user)
    assert result["undated"]["count"] == undated


async def test_other_rep_is_outside_the_manager_scope(async_session_maker):
    """AC2: a rep on nobody's team is not in the manager's figures."""
    await _seed_scope(async_session_maker)
    month = (await _forecast(async_session_maker, user=OTHER))["months"][0]
    assert _open(month, "lead")["amount"] == 400.0
    assert month["won"]["amount"] == 40.0
    assert month["target_amount"] == 4000.0


# --- Weighting and rounding (AC3) ---


async def test_five_cents_at_ten_percent_rounds_half_up_to_one_cent(async_session_maker):
    """AC3: 0.05 × 10% = 0.005, rounded half up to 0.01 (not to 0 as the default rounding would)."""
    await seed_people(async_session_maker)
    await _add(async_session_maker, _deal(status="lead", close=TODAY, amount="0.05"))
    month = (await _forecast(async_session_maker))["months"][0]
    assert _open(month, "lead") == {
        "status": "lead",
        "count": 1,
        "amount": 0.05,
        "percent": 10,
        "weighted": 0.01,
    }
    assert month["expected_amount"] == 0.01


async def test_amounts_are_summed_before_the_percentage(async_session_maker):
    """AC3: 0.03 + 0.02 at 10% is 0.01; rounding each deal first would give 0."""
    await seed_people(async_session_maker)
    await _add(
        async_session_maker,
        _deal(status="lead", close=TODAY, amount="0.03"),
        _deal(status="lead", close=date(2026, 12, 31), amount="0.02"),
    )
    month = (await _forecast(async_session_maker))["months"][0]
    assert _open(month, "lead")["weighted"] == 0.01


async def test_expected_is_the_sum_of_the_rounded_stages(async_session_maker):
    """AC3: 0.03 + 0.02 (0.015 → 0.02) + 0.01 (0.005) = 0.06, not the unrounded 0.05."""
    await seed_people(async_session_maker)
    await _add(
        async_session_maker,
        _deal(status="negotiating", close=TODAY, amount="0.05"),
        _deal(status="following", close=TODAY, amount="0.05"),
        _deal(status="lead", close=TODAY, amount="0.05"),
    )
    month = (await _forecast(async_session_maker))["months"][0]
    assert [row["weighted"] for row in month["open"]] == [0.03, 0.02, 0.01]
    assert month["expected_amount"] == 0.06


async def test_percentages_are_the_designed_constant():
    """AC3: one constant holds 60, 30 and 10, negotiating first."""
    assert STAGE_PERCENTS == (("negotiating", 60), ("following", 30), ("lead", 10))


async def test_design_example_figures(async_session_maker):
    """AC3, AC4: the 4.3 example adds up as designed."""
    await seed_people(async_session_maker)
    await _add(
        async_session_maker,
        _deal(status="negotiating", close=TODAY, amount="40000"),
        _deal(status="negotiating", close=date(2026, 12, 30), amount="45000"),
        _deal(status="following", close=TODAY, amount="42000"),
        _deal(status="lead", close=TODAY, amount="28000"),
        _deal(status="won", amount="428000", won_at=datetime(2026, 12, 3)),
        _target("u-rep", 2026, 12, "580000"),
    )
    month = (await _forecast(async_session_maker, user=REP))["months"][0]
    assert [row["weighted"] for row in month["open"]] == [51000.0, 12600.0, 2800.0]
    assert month["expected_amount"] == 66400.0
    assert month["projected_amount"] == 494400.0
    assert month["target_amount"] == 580000.0
    assert month["gap"] == 85600.0


# --- Won, target and gap (AC4) ---


async def test_won_counts_from_the_month_start_to_just_before_the_next(async_session_maker):
    """AC4: won_at at 00:00:00 on the 1st is in that month, one second earlier is not."""
    await seed_people(async_session_maker)
    await _add(
        async_session_maker,
        _deal(status="won", amount="1", won_at=datetime(2026, 11, 30, 23, 59, 59)),
        _deal(status="won", amount="2", won_at=datetime(2026, 12, 1, 0, 0, 0)),
        _deal(status="won", amount="4", won_at=datetime(2026, 12, 31, 23, 59, 59)),
        _deal(status="won", amount="8", won_at=datetime(2027, 1, 1, 0, 0, 0)),
    )
    this, nxt, _ = (await _forecast(async_session_maker))["months"]
    assert this["won"] == {"count": 2, "amount": 6.0}
    assert nxt["won"] == {"count": 1, "amount": 8.0}


async def test_won_includes_archived_customers_but_not_deleted_deals(async_session_maker):
    """AC4: won is the dashboard's figure -- archived customers count, deleted deals and other statuses do not."""
    await seed_people(async_session_maker)
    await _add(
        async_session_maker,
        Contact(
            id="c-archived",
            name="Archived",
            phone="60144444444",
            assigned_to="u-rep",
            is_archived=1,
        ),
        _deal(status="won", amount="100", contact="c-archived", won_at=datetime(2026, 12, 5)),
        _deal(
            status="won",
            amount="200",
            won_at=datetime(2026, 12, 5),
            deleted_at=datetime(2026, 12, 6),
        ),
        _deal(status="lost", amount="400", won_at=datetime(2026, 12, 5)),
    )
    month = (await _forecast(async_session_maker))["months"][0]
    assert month["won"] == {"count": 1, "amount": 100.0}


async def test_no_target_record_gives_null(async_session_maker):
    """AC4: a month with no target row has no target and no gap."""
    await seed_people(async_session_maker)
    await _add(async_session_maker, _target("u-rep", 2026, 12, "1000"))
    this, nxt, third = (await _forecast(async_session_maker, user=REP))["months"]
    assert this["target_amount"] == 1000.0
    for month in (nxt, third):
        assert month["target_amount"] is None
        assert month["gap"] is None


async def test_zero_target_gives_null(async_session_maker):
    """AC4: targets that add up to 0 count as not set."""
    await seed_people(async_session_maker)
    await _add(
        async_session_maker,
        _target("u-rep", 2027, 1, "0"),
        _target("u-boss", 2027, 1, "0"),
        _deal(close=date(2027, 1, 10), amount="100"),
    )
    month = (await _forecast(async_session_maker, user=BOSS))["months"][1]
    assert month["target_amount"] is None
    assert month["gap"] is None


async def test_gap_goes_negative_past_the_target(async_session_maker):
    """AC4: gap is target minus won plus expected, negative when the target is exceeded."""
    await seed_people(async_session_maker)
    await _add(
        async_session_maker,
        _target("u-rep", 2026, 12, "1000"),
        _deal(status="won", amount="900", won_at=datetime(2026, 12, 2)),
        _deal(status="negotiating", close=TODAY, amount="500"),
    )
    month = (await _forecast(async_session_maker, user=REP))["months"][0]
    assert month["projected_amount"] == 1200.0
    assert month["gap"] == -200.0


async def test_gap_is_target_minus_projected(async_session_maker):
    """AC4: a positive gap is what is still missing."""
    await seed_people(async_session_maker)
    await _add(
        async_session_maker,
        _target("u-rep", 2027, 2, "1000"),
        _deal(status="following", close=date(2027, 2, 28), amount="1000"),
    )
    month = (await _forecast(async_session_maker, user=REP))["months"][2]
    assert month["expected_amount"] == 300.0
    assert month["gap"] == 700.0


# --- Shape (AC5) ---


async def test_empty_forecast_has_every_key_with_zeros(async_session_maker):
    """AC5: keys, order and shape follow 4.3; empty stages and buckets are written as 0."""
    await seed_people(async_session_maker)
    result = await _forecast(async_session_maker)
    assert list(result) == ["as_of", "months", "overdue", "later", "undated"]
    assert result["as_of"] == "2026-12-27"
    assert [m["bucket"] for m in result["months"]] == ["this_month", "next_month", "third_month"]
    for month in result["months"]:
        assert list(month) == [
            "month",
            "bucket",
            "won",
            "open",
            "expected_amount",
            "projected_amount",
            "target_amount",
            "gap",
        ]
        assert month["won"] == {"count": 0, "amount": 0.0}
        assert month["open"] == [
            {"status": status, "count": 0, "amount": 0.0, "percent": percent, "weighted": 0.0}
            for status, percent in STAGE_PERCENTS
        ]
        assert month["expected_amount"] == 0.0
        assert month["projected_amount"] == 0.0
        assert month["target_amount"] is None
        assert month["gap"] is None
    for key in ("overdue", "later", "undated"):
        assert result[key] == {"count": 0, "amount": 0.0}


async def test_amounts_are_floats(async_session_maker):
    """AC3, AC5: Decimal inside, floats in the result."""
    await seed_people(async_session_maker)
    await _add(
        async_session_maker,
        _target("u-rep", 2026, 12, "1000"),
        _deal(status="negotiating", close=TODAY, amount="100"),
        _deal(close=date(2026, 12, 1), amount="5"),
    )
    result = await _forecast(async_session_maker, user=REP)
    month = result["months"][0]
    for value in (
        month["won"]["amount"],
        month["expected_amount"],
        month["projected_amount"],
        month["target_amount"],
        month["gap"],
        result["overdue"]["amount"],
        *(row["amount"] for row in month["open"]),
        *(row["weighted"] for row in month["open"]),
    ):
        assert type(value) is float
