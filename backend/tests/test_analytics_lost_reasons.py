"""Lost reasons and the channel split on the analytics page (CRM-TASK-138).

docs/deal-lost-reason.md 4.4: `lost_reasons` counts lost deals per reason in the
chosen window, within the same reach as the page's other deal figures; the
channel split is limited by `Message.assigned_to` like the inbox list. The
endpoint as a whole uses MySQL date functions, so the two queries are called
directly here on SQLite.

REP reports to BOSS; OTHER is on nobody's team (tests/_people.py).
"""

from datetime import datetime, timedelta
from decimal import Decimal

from app.models.deal import Deal
from app.models.message import Message
from app.routers.analytics import (
    _get_channel_distribution,
    _get_lost_reasons,
    _get_scoped_deal_conditions,
)
from tests._people import ADMIN, BOSS, OTHER, REP, seed_people

DAYS = 90


def _since() -> datetime:
    return datetime.utcnow() - timedelta(days=DAYS)


def _recent(days_ago: int = 1) -> datetime:
    return datetime.utcnow() - timedelta(days=days_ago)


_seq = iter(range(1, 10_000))
_RECENT = object()


def _lost(owner, reason, amount, lost_at=_RECENT, **extra) -> Deal:
    return Deal(
        id=f"d-{next(_seq)}",
        contact_id="c-mine",
        assigned_to=owner,
        status=extra.pop("status", "lost"),
        amount=Decimal(str(amount)),
        lost_reason=reason,
        lost_at=_recent() if lost_at is _RECENT else lost_at,
        **extra,
    )


def _msg(owner, channel, created_at=None) -> Message:
    n = next(_seq)
    return Message(
        id=f"m-{n}",
        channel=channel,
        direction="inbound",
        sender_id=f"s-{n}",
        recipient_id="r",
        body="hi",
        assigned_to=owner,
        created_at=created_at or _recent(),
    )


async def _add(session_maker, *rows) -> None:
    await seed_people(session_maker)
    async with session_maker() as session:
        session.add_all(rows)
        await session.commit()


async def _lost_reasons_for(session_maker, user) -> list[dict]:
    async with session_maker() as session:
        scope = await _get_scoped_deal_conditions(user, session)
        return await _get_lost_reasons(session, scope, _since())


async def _channels_for(session_maker, user) -> list[dict]:
    async with session_maker() as session:
        return await _get_channel_distribution(session, user, _since())


def _by_channel(rows: list[dict]) -> dict[str, int]:
    return {r["channel"]: r["count"] for r in rows}


def _total(rows: list[dict]) -> int:
    return sum(r["count"] for r in rows)


def _company() -> list:
    """Example 11: REP lost 3 deals in the window, the whole company 7."""
    return [
        _lost("u-rep", "price", 1000),
        _lost("u-rep", "price", 2000),
        _lost("u-rep", None, 500),
        _lost("u-boss", "budget", 300),
        _lost("u-other", "competitor", 4000),
        _lost("u-other", "price", 100),
        _lost(None, "unfit", 50),
        _msg("u-rep", "whatsapp"),
        _msg("u-rep", "email"),
        _msg("u-boss", "whatsapp"),
        _msg("u-other", "email"),
        _msg("u-other", "email"),
        _msg(None, "whatsapp"),
    ]


# AC: lost_reasons only counts deals the user may see, same reach as the page's
# other deal figures; channel split limited by Message.assigned_to (example 11).
async def test_example_11_rep_sees_only_own(async_session_maker):
    await _add(async_session_maker, *_company())

    reasons = await _lost_reasons_for(async_session_maker, REP)
    assert reasons == [
        {"reason": "price", "count": 2, "amount": 3000.0},
        {"reason": None, "count": 1, "amount": 500.0},
    ]
    assert _total(reasons) == 3

    channels = await _channels_for(async_session_maker, REP)
    assert _by_channel(channels) == {"whatsapp": 1, "email": 1}


# AC: a lost deal with no reason counts in the window by its (backfilled)
# lost_at and is reported with reason null (example 7).
async def test_example_7_old_lost_without_reason(async_session_maker):
    await _add(async_session_maker, _lost("u-rep", None, 800, lost_at=_recent(30)))

    reasons = await _lost_reasons_for(async_session_maker, REP)
    assert reasons == [{"reason": None, "count": 1, "amount": 800.0}]
    assert isinstance(reasons[0]["amount"], float)


# AC: a manager counts themselves and direct reports, for both queries.
async def test_manager_sees_self_and_direct_reports(async_session_maker):
    await _add(async_session_maker, *_company())

    reasons = await _lost_reasons_for(async_session_maker, BOSS)
    assert _total(reasons) == 4
    assert {r["reason"] for r in reasons} == {"price", "budget", None}

    channels = await _channels_for(async_session_maker, BOSS)
    assert _by_channel(channels) == {"whatsapp": 2, "email": 1}


# AC: a sales rep off any team counts only their own, for both queries.
async def test_other_rep_sees_only_own(async_session_maker):
    await _add(async_session_maker, *_company())

    reasons = await _lost_reasons_for(async_session_maker, OTHER)
    assert reasons == [
        {"reason": "competitor", "count": 1, "amount": 4000.0},
        {"reason": "price", "count": 1, "amount": 100.0},
    ]

    channels = await _channels_for(async_session_maker, OTHER)
    assert _by_channel(channels) == {"email": 2}


# AC: an admin counts everything, including records with no owner.
async def test_admin_sees_all_including_unassigned(async_session_maker):
    await _add(async_session_maker, *_company())

    reasons = await _lost_reasons_for(async_session_maker, ADMIN)
    assert _total(reasons) == 7
    assert {"reason": "unfit", "count": 1, "amount": 50.0} in reasons

    channels = await _channels_for(async_session_maker, ADMIN)
    assert _by_channel(channels) == {"whatsapp": 3, "email": 3}


# AC: deals that are deleted, not lost, or lost before the window start are not
# counted; messages before the window start are not counted either.
async def test_outside_window_deleted_and_not_lost_excluded(async_session_maker):
    await _add(
        async_session_maker,
        _lost("u-rep", "price", 100),
        _lost("u-rep", "price", 200, lost_at=_recent(DAYS + 5)),
        _lost("u-rep", "price", 400, deleted_at=_recent()),
        # Keeps a recent lost_at, so only the status filter can leave it out.
        _lost("u-rep", "price", 800, status="won", won_at=_recent()),
        _lost("u-rep", None, 1600, status="negotiating", lost_at=None),
        _msg("u-rep", "email"),
        _msg("u-rep", "email", created_at=_recent(DAYS + 5)),
    )

    reasons = await _lost_reasons_for(async_session_maker, ADMIN)
    assert reasons == [{"reason": "price", "count": 1, "amount": 100.0}]

    channels = await _channels_for(async_session_maker, ADMIN)
    assert _by_channel(channels) == {"email": 1}


# AC: order is most deals first, then most money, then reason code; no reason is
# always last; reasons with no deals are not returned.
async def test_order_and_no_reason_last(async_session_maker):
    await _add(
        async_session_maker,
        # No reason has the most deals and money but still goes last.
        *[_lost("u-rep", None, 9000) for _ in range(4)],
        _lost("u-rep", "unreachable", 10),
        _lost("u-rep", "unreachable", 10),
        _lost("u-rep", "price", 100),
        _lost("u-rep", "price", 100),
        _lost("u-rep", "budget", 50),
        _lost("u-rep", "competitor", 50),
        _lost("u-rep", "other", 70),
    )

    reasons = await _lost_reasons_for(async_session_maker, REP)
    assert [(r["reason"], r["count"], r["amount"]) for r in reasons] == [
        ("price", 2, 200.0),
        ("unreachable", 2, 20.0),
        ("other", 1, 70.0),
        ("budget", 1, 50.0),
        ("competitor", 1, 50.0),
        (None, 4, 36000.0),
    ]
    assert "no_need" not in {r["reason"] for r in reasons}


# AC: with no lost deals at all the list is empty; the channel split is empty
# too when there are no messages.
async def test_empty(async_session_maker):
    await _add(async_session_maker, _lost("u-rep", "price", 100, status="following", lost_at=None))

    assert await _lost_reasons_for(async_session_maker, ADMIN) == []
    assert await _channels_for(async_session_maker, ADMIN) == []


# AC: the channel split keeps its shape and percentage formula (count over the
# in-scope total, one decimal).
async def test_channel_percentages(async_session_maker):
    await _add(
        async_session_maker,
        _msg("u-rep", "whatsapp"),
        _msg("u-rep", "whatsapp"),
        _msg("u-rep", "email"),
        _msg("u-other", "email"),
    )

    channels = sorted(await _channels_for(async_session_maker, REP), key=lambda r: r["channel"])
    assert channels == [
        {"channel": "email", "count": 1, "percentage": 33.3},
        {"channel": "whatsapp", "count": 2, "percentage": 66.7},
    ]
