"""CRM-TASK-160: `seed.py` gives the open demo deals expected close dates and
the reps targets for the previous, current and next two months
(docs/sales-forecast.md 三 and 十.1).

The seed runs against the test SQLite with a fake password hash and a no-op
engine dispose; it is never run against a real database here.
"""

import sys
from datetime import date
from types import SimpleNamespace

import pytest
import seed
from sqlalchemy import select

from app.models.contact import Contact
from app.models.deal import Deal
from app.models.sales_target import SalesTarget
from app.models.user import User

EDGE_DAYS = [date(2027, 1, 1), date(2027, 1, 31), date(2027, 2, 28), date(2026, 12, 31)]

# docs/sales-forecast.md 十.1, by company of the seed's contact keys.
EXPECTED_GROUPS = {
    "overdue": {"Vertex Manufacturing", "TechForward Staffing"},  # 5, 17
    "this_month": {"BioCore Diagnostics", "Pacific Realty Group"},  # 2, 15
    "next_month": {"GreenLeaf Energy", "Atlas Insurance", "Bloom E-commerce"},  # 3, 16, 19
    "third_month": {"Summit Real Estate", "CoreLogic Analytics", "CleanTech Systems"},  # 6, 11, 18
    "later": {"SwiftLog Logistics"},  # 9
    "none": {"NexGen Retail", "Clarity Consulting", "FreshBite Foods", "EduPath Online"},
}

REP_TARGETS = {
    "ryan@crm.com": (180000, 4),
    "emma@crm.com": (150000, 3),
    "marcus@crm.com": (200000, 5),
}


def _bucket(close: date | None, today: date) -> str:
    """The grouping of docs/sales-forecast.md 4.2, written out independently."""
    if close is None:
        return "none"
    if close < today:
        return "overdue"
    months_ahead = (close.year - today.year) * 12 + close.month - today.month
    return {0: "this_month", 1: "next_month", 2: "third_month"}.get(months_ahead, "later")


def _months(today: date) -> list[tuple[int, int]]:
    index = today.year * 12 + today.month - 1
    return [((index + n) // 12, (index + n) % 12 + 1) for n in (-1, 0, 1, 2)]


async def _run_seed(monkeypatch, maker, today: date) -> None:
    async def _no_dispose():
        return None

    monkeypatch.setattr(seed, "AsyncSessionLocal", maker)
    monkeypatch.setattr(seed, "hp", lambda password: "not-a-hash")
    monkeypatch.setattr(seed, "engine", SimpleNamespace(dispose=_no_dispose))
    monkeypatch.setattr(seed, "utc_today", lambda: today)
    monkeypatch.setattr(sys, "argv", ["seed.py"])
    await seed.seed()


@pytest.mark.parametrize("today", [seed.utc_today(), *EDGE_DAYS])
async def test_seed_puts_open_deals_in_their_groups(monkeypatch, async_session_maker, today):
    """AC1: the 15 open deals fall into the six groups of 十.1 counted from the run's
    UTC date, on any day including the first and last of a month; won and lost
    deals have no date."""
    await _run_seed(monkeypatch, async_session_maker, today)

    async with async_session_maker() as session:
        rows = (
            await session.execute(
                select(Contact.company, Deal.status, Deal.expected_close_date).join(
                    Contact, Contact.id == Deal.contact_id
                )
            )
        ).all()

    groups: dict[str, set[str]] = {name: set() for name in EXPECTED_GROUPS}
    for company, status, close in rows:
        if status in ("won", "lost"):
            assert close is None, company
        else:
            groups[_bucket(close, today)].add(company)

    assert groups == EXPECTED_GROUPS
    assert {name: len(found) for name, found in groups.items()} == {
        "overdue": 2,
        "this_month": 2,
        "next_month": 3,
        "third_month": 3,
        "later": 1,
        "none": 4,
    }


@pytest.mark.parametrize("today", [seed.utc_today(), *EDGE_DAYS])
async def test_seed_gives_reps_four_months_of_targets_and_managers_none(
    monkeypatch, async_session_maker, today
):
    """AC2: each of the three reps has targets for the previous, current, next and
    the following month, with their existing amounts, years right across New Year;
    the two managers have no target."""
    await _run_seed(monkeypatch, async_session_maker, today)

    async with async_session_maker() as session:
        rows = (
            await session.execute(
                select(
                    User.email,
                    User.role,
                    SalesTarget.year,
                    SalesTarget.month,
                    SalesTarget.target_amount,
                    SalesTarget.target_count,
                ).join(User, User.id == SalesTarget.user_id)
            )
        ).all()

    assert all(role == "sales" for _, role, *_ in rows)
    assert sorted((email, year, month) for email, _, year, month, _, _ in rows) == sorted(
        (email, year, month) for email in REP_TARGETS for year, month in _months(today)
    )
    for email, _, _, _, amount, count in rows:
        assert (float(amount), count) == REP_TARGETS[email]


@pytest.mark.parametrize(
    ("today", "expected"),
    [
        (
            date(2027, 1, 1),
            {
                5: date(2026, 12, 25),
                17: date(2026, 12, 29),
                2: date(2027, 1, 31),
                15: date(2027, 1, 31),
                3: date(2027, 2, 10),
                16: date(2027, 2, 15),
                19: date(2027, 2, 20),
                6: date(2027, 3, 10),
                11: date(2027, 3, 15),
                18: date(2027, 3, 20),
                9: date(2027, 4, 15),
            },
        ),
        (
            date(2027, 1, 31),
            {
                5: date(2027, 1, 24),
                17: date(2027, 1, 28),
                2: date(2027, 1, 31),
                15: date(2027, 1, 31),
                3: date(2027, 2, 10),
                16: date(2027, 2, 15),
                19: date(2027, 2, 20),
                6: date(2027, 3, 10),
                11: date(2027, 3, 15),
                18: date(2027, 3, 20),
                9: date(2027, 4, 15),
            },
        ),
        (
            date(2027, 2, 28),
            {
                5: date(2027, 2, 21),
                17: date(2027, 2, 25),
                2: date(2027, 2, 28),
                15: date(2027, 2, 28),
                3: date(2027, 3, 10),
                16: date(2027, 3, 15),
                19: date(2027, 3, 20),
                6: date(2027, 4, 10),
                11: date(2027, 4, 15),
                18: date(2027, 4, 20),
                9: date(2027, 5, 15),
            },
        ),
        (
            date(2026, 12, 31),
            {
                5: date(2026, 12, 24),
                17: date(2026, 12, 28),
                2: date(2026, 12, 31),
                15: date(2026, 12, 31),
                3: date(2027, 1, 10),
                16: date(2027, 1, 15),
                19: date(2027, 1, 20),
                6: date(2027, 2, 10),
                11: date(2027, 2, 15),
                18: date(2027, 2, 20),
                9: date(2027, 3, 15),
            },
        ),
    ],
)
def test_expected_close_dates_on_edge_days(today, expected):
    """AC1: the dates of 十.1 worked out from a given day, on 1 January, 31 January,
    28 February and 31 December; the undated keys 4, 7, 8 and 10 get none."""
    assert seed.expected_close_dates(today) == expected


@pytest.mark.parametrize(
    ("today", "expected"),
    [
        (date(2027, 1, 1), [(2026, 12), (2027, 1), (2027, 2), (2027, 3)]),
        (date(2027, 1, 31), [(2026, 12), (2027, 1), (2027, 2), (2027, 3)]),
        (date(2027, 2, 28), [(2027, 1), (2027, 2), (2027, 3), (2027, 4)]),
        (date(2026, 12, 31), [(2026, 11), (2026, 12), (2027, 1), (2027, 2)]),
    ],
)
def test_target_months_on_edge_days(today, expected):
    """AC2: the four target months worked out from a given day, with the year right
    across New Year, on 1 January, 31 January, 28 February and 31 December."""
    assert seed.target_months(today) == expected
