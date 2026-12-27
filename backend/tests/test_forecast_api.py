"""CRM-TASK-162: GET /api/dashboard/forecast and the `close` filter on GET /api/pipeline.

docs/sales-forecast.md 4.3 and 4.4. AC numbers are this task's acceptance
criteria: AC1 the forecast endpoint (every role, 401 when not logged in, the
response envelope, the existing dashboard endpoints unchanged), AC2 the `close`
parameter and its 422s, AC3 what `close` keeps and what it leaves alone, AC4
today read once per request in UTC, AC5 the test list's item that the
forecast and the pipeline agree for each of the six buckets.

Cast (see tests/_people.py): REP reports to BOSS; OTHER is on nobody's team;
c-orphan's deals have no owner. The clock is pinned to 2026-12-27 10:00 UTC.
logged_in_as replaces get_current_user only, so forecast requests also send a
placeholder bearer header to get past the endpoint's own credentials check.
"""

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

import pytest

from app.models.contact import Contact
from app.models.deal import Deal
from app.routers import dashboard as dashboard_router
from app.routers import pipeline as pipeline_router
from tests._people import ADMIN, BOSS, REP, logged_in_as, seed_people

NOW = datetime(2026, 12, 27, 10, 0, tzinfo=timezone.utc)
BEARER = {"Authorization": "Bearer placeholder"}

STAGES = ["lead", "following", "negotiating", "won", "lost"]
OPEN = ("lead", "following", "negotiating")
PRIORITIES = ("high", "mid", "low")

# One date per bucket of 4.2, as of NOW.
CLOSES = {
    "overdue": date(2026, 12, 20),
    "this_month": date(2026, 12, 27),
    "next_month": date(2027, 1, 15),
    "third_month": date(2027, 2, 10),
    "later": date(2027, 3, 1),
    "none": None,
}
BUCKETS = list(CLOSES)
# The forecast's key for each bucket outside the three months.
OUTSIDE_KEYS = {"overdue": "overdue", "later": "later", "none": "undated"}

OWNERS = {"u-rep": "c-mine", "u-boss": "c-mine", "u-other": "c-theirs", None: "c-orphan"}
SCOPES = {
    REP.id: {"u-rep"},
    BOSS.id: {"u-rep", "u-boss"},
    ADMIN.id: set(OWNERS),
}


def _open_rows() -> list[tuple[str, str, str | None, str, Decimal, str]]:
    """(id, bucket, owner, status, amount, priority) of every visible open deal."""
    rows = []
    for i, bucket in enumerate(BUCKETS):
        for j, owner in enumerate(OWNERS):
            for k, status in enumerate(OPEN):
                rows.append(
                    (
                        f"d-{bucket}-{owner or 'nobody'}-{status}",
                        bucket,
                        owner,
                        status,
                        Decimal(f"{(i + 1) * 100 + j * 10 + k}.25"),
                        PRIORITIES[(i + j + k) % 3],
                    )
                )
    return rows


OPEN_ROWS = _open_rows()


def _deal(deal_id, contact_id, status, amount, priority, owner, close, **extra):
    return Deal(
        id=deal_id,
        contact_id=contact_id,
        title=deal_id,
        status=status,
        amount=Decimal(amount),
        priority=priority,
        assigned_to=owner,
        expected_close_date=close,
        **extra,
    )


async def _seed(maker) -> None:
    """The visible open deals above, plus, in every bucket and for every owner,
    a won and a lost deal with the same date, an open deal on an archived
    customer and a deleted open deal -- none of which either endpoint counts
    as open."""
    await seed_people(maker)
    rows = [Contact(id="c-archived", name="Archived", phone="60144444444", is_archived=1)]
    for deal_id, bucket, owner, status, amount, priority in OPEN_ROWS:
        rows.append(_deal(deal_id, OWNERS[owner], status, amount, priority, owner, CLOSES[bucket]))
    for bucket, close in CLOSES.items():
        for owner, contact in OWNERS.items():
            tag = f"{bucket}-{owner or 'nobody'}"
            rows += [
                _deal(
                    f"w-{tag}",
                    contact,
                    "won",
                    "1000",
                    "high",
                    owner,
                    close,
                    won_at=datetime(2026, 12, 5),
                ),
                _deal(
                    f"l-{tag}",
                    contact,
                    "lost",
                    "2000",
                    "high",
                    owner,
                    close,
                    lost_reason="price",
                    lost_at=datetime(2026, 12, 6),
                ),
                _deal(f"a-{tag}", "c-archived", "negotiating", "5000", "high", owner, close),
                _deal(
                    f"x-{tag}",
                    contact,
                    "negotiating",
                    "7000",
                    "high",
                    owner,
                    close,
                    deleted_at=datetime(2026, 12, 7),
                ),
            ]
    async with maker() as session:
        session.add_all(rows)
        await session.commit()


class _Clock:
    def __init__(self, now: datetime):
        self.now = now
        self.calls = 0

    def __call__(self) -> datetime:
        self.calls += 1
        return self.now


@pytest.fixture
def clock(monkeypatch) -> _Clock:
    fake = _Clock(NOW)
    monkeypatch.setattr(dashboard_router, "_now", fake)
    monkeypatch.setattr(pipeline_router, "_now", fake)
    return fake


async def _pipeline(client, user, **params):
    with logged_in_as(user):
        return await client.get("/api/pipeline", params=params)


async def _pipeline_data(client, user, **params) -> dict:
    resp = await _pipeline(client, user, **params)
    assert resp.status_code == 200, resp.text
    return resp.json()["data"]


async def _pipeline_ids(client, user, **params) -> set[str]:
    data = await _pipeline_data(client, user, **params)
    return {deal["id"] for stage in data["stages"] for deal in stage["deals"]}


async def _forecast(client, user) -> dict:
    with logged_in_as(user):
        resp = await client.get("/api/dashboard/forecast", headers=BEARER)
    assert resp.status_code == 200, resp.text
    return resp.json()["data"]


def _expected_ids(user, bucket, **conditions) -> set[str]:
    return {
        deal_id
        for deal_id, b, owner, _, _, priority in OPEN_ROWS
        if b == bucket
        and owner in SCOPES[user.id]
        and conditions.get("owner", owner) == owner
        and conditions.get("priority", priority) == priority
    }


def _forecast_bucket(forecast: dict, bucket: str) -> tuple[int, float]:
    if bucket in OUTSIDE_KEYS:
        total = forecast[OUTSIDE_KEYS[bucket]]
        return total["count"], total["amount"]
    month = next(m for m in forecast["months"] if m["bucket"] == bucket)
    return sum(r["count"] for r in month["open"]), sum(r["amount"] for r in month["open"])


# --- The forecast endpoint (AC1) ---


@pytest.mark.parametrize("user", [REP, BOSS, ADMIN], ids=["sales", "manager", "admin"])
async def test_every_role_gets_the_forecast_in_the_usual_envelope(
    client, async_session_maker, clock, user
):
    """AC1: sales, manager and admin all get 200 with the service's result
    wrapped in the existing success/data/message envelope."""
    await _seed(async_session_maker)
    with logged_in_as(user):
        resp = await client.get("/api/dashboard/forecast", headers=BEARER)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert set(body) == {"success", "data", "message"}
    assert body["success"] is True
    assert list(body["data"]) == ["as_of", "months", "overdue", "later", "undated"]
    assert body["data"]["as_of"] == "2026-12-27"
    assert [m["month"] for m in body["data"]["months"]] == ["2026-12", "2027-01", "2027-02"]


@pytest.mark.parametrize("user", [REP, BOSS, ADMIN], ids=["sales", "manager", "admin"])
async def test_forecast_follows_the_role_scope(client, async_session_maker, clock, user):
    """AC1 and 4.3: sales see their own deals, a manager adds direct reports,
    an admin sees everything including unassigned deals; archived customers'
    and deleted deals are left out."""
    await _seed(async_session_maker)
    forecast = await _forecast(client, user)
    for bucket in BUCKETS:
        rows = [r for r in OPEN_ROWS if r[1] == bucket and r[2] in SCOPES[user.id]]
        count, amount = _forecast_bucket(forecast, bucket)
        assert count == len(rows), bucket
        assert amount == pytest.approx(float(sum(r[4] for r in rows))), bucket


@pytest.mark.parametrize(
    "headers",
    [
        {},
        {"Authorization": ""},
        {"Authorization": "Basic dXNlcjpwYXNz"},
        {"Authorization": "Bearer not-a-valid-token"},
    ],
    ids=["no-header", "empty-header", "not-bearer", "invalid-token"],
)
async def test_forecast_without_login_is_401(client, async_session_maker, clock, headers):
    """AC1: a request with no Authorization header at all, a header that is not
    a bearer token, or a token that is not a valid login is refused with 401
    before any figure is computed."""
    await _seed(async_session_maker)
    resp = await client.get("/api/dashboard/forecast", headers=headers)
    assert resp.status_code == 401
    assert clock.calls == 0


async def test_forecast_takes_no_parameters(client, async_session_maker, clock):
    """AC1: the endpoint has no parameters; anything in the query string is
    ignored and the result is the same."""
    await _seed(async_session_maker)
    plain = await _forecast(client, ADMIN)
    with logged_in_as(ADMIN):
        resp = await client.get(
            "/api/dashboard/forecast", params={"month": "2027-05"}, headers=BEARER
        )
    assert resp.status_code == 200
    assert resp.json()["data"] == plain


@pytest.mark.parametrize(
    "path, allowed",
    [
        ("/api/dashboard/admin", {"u-admin"}),
        ("/api/dashboard/manager", {"u-boss"}),
        ("/api/dashboard/sales", {"u-rep"}),
        ("/api/dashboard/leaderboard", {"u-admin"}),
        ("/api/dashboard/team-leaderboard", {"u-boss"}),
    ],
)
async def test_existing_dashboard_endpoints_keep_their_roles(
    client, async_session_maker, clock, path, allowed
):
    """AC1: the existing dashboard endpoints still refuse, with 403, the roles
    they refused before; only the role check is exercised, not their figures."""
    await seed_people(async_session_maker)
    for user in (REP, BOSS, ADMIN):
        if user.id in allowed:
            continue
        with logged_in_as(user):
            resp = await client.get(path)
        assert resp.status_code == 403, (path, user.id)


# --- The close parameter (AC2) ---


@pytest.mark.parametrize(
    "value", ["", "OVERDUE", "This_month", "next_year", "None", "null", "this-month", " later"]
)
async def test_unknown_close_and_empty_string_are_422(client, async_session_maker, clock, value):
    """AC2: only the six codes of 4.2 are accepted; any other value, including
    the empty string, is refused by the framework."""
    await _seed(async_session_maker)
    assert (await _pipeline(client, ADMIN, close=value)).status_code == 422


async def test_every_close_code_is_accepted(client, async_session_maker, clock):
    """AC2: each of the six codes is a valid value."""
    await _seed(async_session_maker)
    for bucket in BUCKETS:
        assert (await _pipeline(client, ADMIN, close=bucket)).status_code == 200, bucket


async def test_without_close_the_pipeline_is_as_before(client, async_session_maker, clock):
    """AC2: not sending close leaves the pipeline as it was -- every live deal
    of every visible customer in its column, won and lost included -- and the
    clock is not read."""
    await _seed(async_session_maker)
    data = await _pipeline_data(client, ADMIN)
    assert set(data) == {"stages", "owners"}
    by_stage = {s["status"]: {d["id"] for d in s["deals"]} for s in data["stages"]}
    for status in OPEN:
        assert by_stage[status] == {r[0] for r in OPEN_ROWS if r[3] == status}
    assert by_stage["won"] == {f"w-{b}-{o or 'nobody'}" for b in BUCKETS for o in OWNERS}
    assert by_stage["lost"] == {f"l-{b}-{o or 'nobody'}" for b in BUCKETS for o in OWNERS}
    assert [s["count"] for s in data["stages"]] == [24, 24, 24, 24, 24]
    assert clock.calls == 0


# --- What close keeps (AC3) ---


@pytest.mark.parametrize("bucket", BUCKETS)
@pytest.mark.parametrize("user", [REP, BOSS, ADMIN], ids=["sales", "manager", "admin"])
async def test_close_keeps_one_bucket_of_open_deals_in_scope(
    client, async_session_maker, clock, user, bucket
):
    """AC3: close leaves only that bucket's open deals within the role's scope;
    won and lost are empty with count 0 and total 0; cards keep the amount-then-id order."""
    await _seed(async_session_maker)
    data = await _pipeline_data(client, user, close=bucket)
    assert [s["status"] for s in data["stages"]] == STAGES
    expected = _expected_ids(user, bucket)
    assert {d["id"] for s in data["stages"] for d in s["deals"]} == expected
    for stage in data["stages"]:
        rows = [r for r in OPEN_ROWS if r[0] in expected and r[3] == stage["status"]]
        assert stage["count"] == len(rows)
        assert stage["total_value"] == pytest.approx(float(sum(r[4] for r in rows)))
        assert [d["id"] for d in stage["deals"]] == [
            r[0] for r in sorted(rows, key=lambda r: (-r[4], r[0]))
        ]
    won, lost = data["stages"][3], data["stages"][4]
    assert (won["count"], won["total_value"], won["deals"]) == (0, 0.0, [])
    assert (lost["count"], lost["total_value"], lost["deals"]) == (0, 0.0, [])


async def test_close_with_owner_and_priority_must_all_hold(client, async_session_maker, clock):
    """AC3: close together with owner and priority keeps only deals matching every one."""
    await _seed(async_session_maker)
    for bucket in BUCKETS:
        for owner in ("u-rep", "u-boss", "u-other", "none"):
            for priority in PRIORITIES:
                owner_value = None if owner == "none" else owner
                expected = _expected_ids(ADMIN, bucket, owner=owner_value, priority=priority)
                # Each bucket, owner and priority together pick out exactly one deal.
                assert len(expected) == 1
                got = await _pipeline_ids(
                    client, ADMIN, close=bucket, owner=owner, priority=priority
                )
                assert got == expected, (bucket, owner, priority)
    assert (
        await _pipeline_ids(client, ADMIN, close="later", owner="u-nobody", priority="high")
        == set()
    )


async def test_close_never_widens_the_role_scope(client, async_session_maker, clock):
    """AC3: with close, an owner outside the caller's scope still gives nothing."""
    await _seed(async_session_maker)
    assert await _pipeline_ids(client, REP, close="this_month", owner="u-boss") == set()
    assert await _pipeline_ids(client, BOSS, close="this_month", owner="u-other") == set()
    assert await _pipeline_ids(client, BOSS, close="none", owner="none") == set()


async def test_owners_ignore_close(client, async_session_maker, clock):
    """AC3: owners stay the full list of the caller's scope whatever close is."""
    await _seed(async_session_maker)
    for user in (REP, BOSS, ADMIN):
        plain = (await _pipeline_data(client, user))["owners"]
        assert plain
        for bucket in BUCKETS:
            assert (await _pipeline_data(client, user, close=bucket))["owners"] == plain
            assert (await _pipeline_data(client, user, close=bucket, owner="u-nobody"))[
                "owners"
            ] == plain


async def test_close_keeps_limit_and_whole_column_count(client, async_session_maker, clock):
    """AC3: under close, count and total_value cover every matching deal while
    the cards stop at limit; limit's bounds are unchanged."""
    await seed_people(async_session_maker)
    async with async_session_maker() as session:
        session.add_all(
            [
                _deal(f"d-{i:03d}", "c-mine", "lead", "10", "mid", "u-rep", CLOSES["next_month"])
                for i in range(110)
            ]
            + [_deal("d-other", "c-mine", "lead", "10", "mid", "u-rep", CLOSES["later"])]
        )
        await session.commit()

    lead = (await _pipeline_data(client, REP, close="next_month"))["stages"][0]
    assert (lead["count"], lead["total_value"], len(lead["deals"])) == (110, 1100.0, 100)
    lead = (await _pipeline_data(client, REP, close="next_month", limit=200))["stages"][0]
    assert (lead["count"], len(lead["deals"])) == (110, 110)
    assert (await _pipeline(client, REP, close="next_month", limit=99)).status_code == 422


# --- Today, once and in UTC (AC4) ---


async def test_each_request_reads_the_clock_once(client, async_session_maker, clock):
    """AC4: the forecast and a pipeline request with close read the time once each."""
    await _seed(async_session_maker)
    await _forecast(client, ADMIN)
    assert clock.calls == 1
    await _pipeline_data(client, ADMIN, close="overdue")
    assert clock.calls == 2


async def test_today_is_the_utc_date(client, async_session_maker, clock):
    """AC4: at 05:00 on 1 January in UTC+8 it is still 31 December in UTC, so a
    deal due on the 31st is this month, not overdue, in both endpoints."""
    await seed_people(async_session_maker)
    async with async_session_maker() as session:
        session.add(_deal("d-eve", "c-mine", "lead", "100", "mid", "u-rep", date(2026, 12, 31)))
        await session.commit()
    clock.now = datetime(2027, 1, 1, 5, 0, tzinfo=timezone(timedelta(hours=8)))

    forecast = await _forecast(client, REP)
    assert forecast["as_of"] == "2026-12-31"
    assert _forecast_bucket(forecast, "this_month") == (1, 100.0)
    assert forecast["overdue"]["count"] == 0
    assert await _pipeline_ids(client, REP, close="this_month") == {"d-eve"}
    assert await _pipeline_ids(client, REP, close="overdue") == set()


# --- The forecast and the pipeline agree (AC5) ---


@pytest.mark.parametrize("bucket", BUCKETS)
@pytest.mark.parametrize("user", [REP, BOSS, ADMIN], ids=["sales", "manager", "admin"])
async def test_forecast_matches_the_pipeline_for_the_same_close(
    client, async_session_maker, clock, user, bucket
):
    """AC5 and 4.2: for each of the six buckets, the forecast's count and
    (unweighted) amount equal the sum of the pipeline's five columns under the
    same close, with archived customers' deals in the data."""
    await _seed(async_session_maker)
    forecast = await _forecast(client, user)
    stages = (await _pipeline_data(client, user, close=bucket))["stages"]
    count, amount = _forecast_bucket(forecast, bucket)
    assert count == sum(s["count"] for s in stages)
    assert amount == pytest.approx(sum(s["total_value"] for s in stages))
    assert count > 0
