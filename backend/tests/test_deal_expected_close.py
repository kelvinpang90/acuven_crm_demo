"""CRM-TASK-159: deals take and return ``expected_close_date``.

docs/sales-forecast.md 4.1 and section 10, item 7, through the API. Every
request goes through `committing_client`, which commits like the real `get_db`
even when the router answers with an error, so anything written before a
refusal would be stored and show up here.

AC numbers are this task's acceptance criteria: AC1 create, AC2 update, AC3 the
accepted form and range and the status rules, AC4 the deal and pipeline
responses.
"""

from datetime import date

import pytest
import pytest_asyncio
from sqlalchemy import func, select

from app.database import get_db
from app.main import app
from app.models.activity import Activity
from app.models.deal import Deal
from tests._people import ADMIN, logged_in_as, seed_people

CONTACT_ID = "c-mine"

# Not a date, or not written as YYYY-MM-DD (section 10, item 7), or out of range.
BAD_DATES = [
    1790035200,
    "1790035200",
    1790035200.0,
    True,
    "2026-09-23T00:00:00",
    "2026-09-23 00:00:00",
    "2026-09-23T00:00:00Z",
    "2026-9-23",
    "20260923",
    "2026/09/23",
    "2026-02-30",
    " 2026-09-23",
    "2026-09-23\n",
    "1999-12-31",
    "2100-01-01",
    "0027-01-15",
    "not a date",
    [],
    {},
]


@pytest_asyncio.fixture
async def committing_client(client, async_session_maker):
    """`client`, but each request commits like the real `get_db`."""

    async def _get_db_committing():
        async with async_session_maker() as session:
            yield session
            await session.commit()

    app.dependency_overrides[get_db] = _get_db_committing
    yield client


async def _create(client, **extra):
    with logged_in_as(ADMIN):
        return await client.post("/api/deals", json={"contact_id": CONTACT_ID, **extra})


async def _created_id(client, **extra):
    resp = await _create(client, **extra)
    assert resp.status_code == 201, resp.text
    return resp.json()["data"]["id"]


async def _update(client, deal_id, body):
    with logged_in_as(ADMIN):
        return await client.put(f"/api/deals/{deal_id}", json=body)


async def _stored(session_maker, deal_id):
    async with session_maker() as session:
        return (await session.execute(select(Deal).where(Deal.id == deal_id))).scalar_one()


async def _activity_count(session_maker, deal_id):
    async with session_maker() as session:
        return (
            await session.execute(
                select(func.count(Activity.id)).where(Activity.deal_id == deal_id)
            )
        ).scalar_one()


async def _listed(client, deal_id):
    with logged_in_as(ADMIN):
        resp = await client.get("/api/deals", params={"contact_id": CONTACT_ID})
    return next(d for d in resp.json()["data"] if d["id"] == deal_id)


async def _card(client, deal_id):
    with logged_in_as(ADMIN):
        resp = await client.get("/api/pipeline")
    cards = [deal for stage in resp.json()["data"]["stages"] for deal in stage["deals"]]
    return next(c for c in cards if c["id"] == deal_id)


# --- Create (AC1) ---


async def test_create_without_the_field_stores_empty(committing_client, async_session_maker):
    """AC1: not sent is stored empty and returned as null."""
    await seed_people(async_session_maker)
    resp = await _create(committing_client)
    assert resp.status_code == 201
    assert resp.json()["data"]["expected_close_date"] is None
    assert (
        await _stored(async_session_maker, resp.json()["data"]["id"])
    ).expected_close_date is None


async def test_create_with_null_stores_empty(committing_client, async_session_maker):
    """AC1: null is stored empty."""
    await seed_people(async_session_maker)
    resp = await _create(committing_client, expected_close_date=None)
    assert resp.status_code == 201
    assert resp.json()["data"]["expected_close_date"] is None
    assert (
        await _stored(async_session_maker, resp.json()["data"]["id"])
    ).expected_close_date is None


async def test_create_with_a_date_stores_it(committing_client, async_session_maker):
    """AC1 and AC4: a date is stored and returned as YYYY-MM-DD."""
    await seed_people(async_session_maker)
    resp = await _create(committing_client, expected_close_date="2027-01-15")
    assert resp.status_code == 201
    assert resp.json()["data"]["expected_close_date"] == "2027-01-15"
    stored = await _stored(async_session_maker, resp.json()["data"]["id"])
    assert stored.expected_close_date == date(2027, 1, 15)


async def test_create_with_empty_string_is_422_and_stores_nothing(
    committing_client, async_session_maker
):
    """AC1: an empty string is refused on create; no deal is written."""
    await seed_people(async_session_maker)
    resp = await _create(committing_client, expected_close_date="")
    assert resp.status_code == 422
    async with async_session_maker() as session:
        assert (await session.execute(select(func.count(Deal.id)))).scalar_one() == 0


@pytest.mark.parametrize("value", BAD_DATES)
async def test_create_refuses_anything_but_an_in_range_yyyy_mm_dd(
    committing_client, async_session_maker, value
):
    """AC3: numbers (the timestamp 1790035200 too), datetimes, other layouts,
    impossible days and years outside 2000-2099 are 422 on create."""
    await seed_people(async_session_maker)
    resp = await _create(committing_client, expected_close_date=value)
    assert resp.status_code == 422
    async with async_session_maker() as session:
        assert (await session.execute(select(func.count(Deal.id)))).scalar_one() == 0


@pytest.mark.parametrize("value", ["2000-01-01", "2099-12-31"])
async def test_create_takes_both_boundary_days(committing_client, async_session_maker, value):
    """AC3: 2000-01-01 and 2099-12-31 are taken on create."""
    await seed_people(async_session_maker)
    resp = await _create(committing_client, expected_close_date=value)
    assert resp.status_code == 201
    assert resp.json()["data"]["expected_close_date"] == value


@pytest.mark.parametrize("status", ["lead", "following", "negotiating", "won", "lost"])
async def test_create_takes_a_date_in_every_status(committing_client, async_session_maker, status):
    """AC3: any status takes a date, past ones included."""
    await seed_people(async_session_maker)
    resp = await _create(committing_client, status=status, expected_close_date="2020-06-30")
    assert resp.status_code == 201
    assert resp.json()["data"]["status"] == status
    assert resp.json()["data"]["expected_close_date"] == "2020-06-30"


# --- Update (AC2) ---


async def test_update_with_a_date_sets_it(committing_client, async_session_maker):
    """AC2: a date on an empty deal sets it."""
    await seed_people(async_session_maker)
    deal_id = await _created_id(committing_client)
    resp = await _update(committing_client, deal_id, {"expected_close_date": "2027-02-10"})
    assert resp.status_code == 200
    assert resp.json()["data"]["expected_close_date"] == "2027-02-10"
    assert (await _stored(async_session_maker, deal_id)).expected_close_date == date(2027, 2, 10)


async def test_update_with_a_date_changes_it(committing_client, async_session_maker):
    """AC2: a date replaces the stored one."""
    await seed_people(async_session_maker)
    deal_id = await _created_id(committing_client, expected_close_date="2026-12-20")
    resp = await _update(committing_client, deal_id, {"expected_close_date": "2027-02-10"})
    assert resp.status_code == 200
    assert (await _stored(async_session_maker, deal_id)).expected_close_date == date(2027, 2, 10)


async def test_update_with_empty_string_clears_it(committing_client, async_session_maker):
    """AC2: an empty string clears it; it is stored as empty, not as ''."""
    await seed_people(async_session_maker)
    deal_id = await _created_id(committing_client, expected_close_date="2027-01-15")
    resp = await _update(committing_client, deal_id, {"expected_close_date": ""})
    assert resp.status_code == 200
    assert resp.json()["data"]["expected_close_date"] is None
    assert (await _stored(async_session_maker, deal_id)).expected_close_date is None


async def test_update_with_empty_string_on_an_empty_deal_keeps_it_empty(
    committing_client, async_session_maker
):
    """AC2: clearing a deal with no date answers 200 and leaves it empty."""
    await seed_people(async_session_maker)
    deal_id = await _created_id(committing_client)
    resp = await _update(committing_client, deal_id, {"expected_close_date": ""})
    assert resp.status_code == 200
    assert (await _stored(async_session_maker, deal_id)).expected_close_date is None


@pytest.mark.parametrize("body", [{}, {"expected_close_date": None}])
async def test_update_without_the_field_or_with_null_keeps_it(
    committing_client, async_session_maker, body
):
    """AC2: not sent or null leaves the date as it was."""
    await seed_people(async_session_maker)
    deal_id = await _created_id(committing_client, expected_close_date="2027-01-15")
    resp = await _update(committing_client, deal_id, body)
    assert resp.status_code == 200
    assert resp.json()["data"]["expected_close_date"] == "2027-01-15"
    assert (await _stored(async_session_maker, deal_id)).expected_close_date == date(2027, 1, 15)


async def test_update_of_only_the_title_keeps_the_date(committing_client, async_session_maker):
    """AC2: changing only the title leaves the date as it was."""
    await seed_people(async_session_maker)
    deal_id = await _created_id(committing_client, expected_close_date="2027-01-15")
    resp = await _update(committing_client, deal_id, {"title": "Roof"})
    assert resp.status_code == 200
    stored = await _stored(async_session_maker, deal_id)
    assert (stored.title, stored.expected_close_date) == ("Roof", date(2027, 1, 15))


async def test_update_of_date_and_other_fields_follows_each_rule(
    committing_client, async_session_maker
):
    """AC2: sent together, the date is cleared while the title and amount
    change and the null priority stays as it was."""
    await seed_people(async_session_maker)
    deal_id = await _created_id(
        committing_client, title="Old", priority="high", expected_close_date="2027-01-15"
    )
    resp = await _update(
        committing_client,
        deal_id,
        {"title": "New", "amount": "1200.50", "priority": None, "expected_close_date": ""},
    )
    assert resp.status_code == 200
    stored = await _stored(async_session_maker, deal_id)
    assert (stored.title, float(stored.amount), stored.priority, stored.expected_close_date) == (
        "New",
        1200.5,
        "high",
        None,
    )


async def test_update_of_date_with_title_null_sets_only_the_date(
    committing_client, async_session_maker
):
    """AC2: a null title stays as it was while the date sent with it is set."""
    await seed_people(async_session_maker)
    deal_id = await _created_id(committing_client, title="Keep")
    resp = await _update(
        committing_client, deal_id, {"title": None, "expected_close_date": "2027-03-01"}
    )
    assert resp.status_code == 200
    stored = await _stored(async_session_maker, deal_id)
    assert (stored.title, stored.expected_close_date) == ("Keep", date(2027, 3, 1))


@pytest.mark.parametrize("value", BAD_DATES)
async def test_update_refuses_anything_but_an_in_range_yyyy_mm_dd_and_changes_nothing(
    committing_client, async_session_maker, value
):
    """AC3: a bad date is 422 on update and the deal is not touched at all,
    not even the title sent with it."""
    await seed_people(async_session_maker)
    deal_id = await _created_id(committing_client, title="Keep", expected_close_date="2027-01-15")
    before = await _stored(async_session_maker, deal_id)
    resp = await _update(
        committing_client, deal_id, {"title": "Changed", "expected_close_date": value}
    )
    assert resp.status_code == 422
    after = await _stored(async_session_maker, deal_id)
    assert (after.title, after.expected_close_date, after.updated_at) == (
        "Keep",
        date(2027, 1, 15),
        before.updated_at,
    )


@pytest.mark.parametrize("value", ["2000-01-01", "2099-12-31"])
async def test_update_takes_both_boundary_days(committing_client, async_session_maker, value):
    """AC3: 2000-01-01 and 2099-12-31 are taken on update."""
    await seed_people(async_session_maker)
    deal_id = await _created_id(committing_client)
    resp = await _update(committing_client, deal_id, {"expected_close_date": value})
    assert resp.status_code == 200
    assert (await _stored(async_session_maker, deal_id)).expected_close_date == date.fromisoformat(
        value
    )


@pytest.mark.parametrize("value", ["1999-12-31", "2100-01-01"])
async def test_one_day_past_either_boundary_is_422(committing_client, async_session_maker, value):
    """AC3: the day before 2000-01-01 and the day after 2099-12-31 are 422."""
    await seed_people(async_session_maker)
    deal_id = await _created_id(committing_client)
    assert (await _create(committing_client, expected_close_date=value)).status_code == 422
    resp = await _update(committing_client, deal_id, {"expected_close_date": value})
    assert resp.status_code == 422
    assert (await _stored(async_session_maker, deal_id)).expected_close_date is None


async def test_update_takes_a_past_date(committing_client, async_session_maker):
    """AC3: a date in the past is taken."""
    await seed_people(async_session_maker)
    deal_id = await _created_id(committing_client)
    resp = await _update(committing_client, deal_id, {"expected_close_date": "2001-05-05"})
    assert resp.status_code == 200
    assert (await _stored(async_session_maker, deal_id)).expected_close_date == date(2001, 5, 5)


@pytest.mark.parametrize("status", ["lead", "following", "negotiating", "won", "lost"])
async def test_setting_changing_and_clearing_keep_status_and_write_no_activity(
    committing_client, async_session_maker, status
):
    """AC3: in every status, setting, changing and clearing the date leave the
    status as it was and write no activity."""
    await seed_people(async_session_maker)
    deal_id = await _created_id(committing_client, status=status)
    activities = await _activity_count(async_session_maker, deal_id)
    for value in ("2027-01-15", "2027-02-10", ""):
        resp = await _update(committing_client, deal_id, {"expected_close_date": value})
        assert resp.status_code == 200
        assert resp.json()["data"]["status"] == status
    stored = await _stored(async_session_maker, deal_id)
    assert (stored.status, stored.expected_close_date) == (status, None)
    assert await _activity_count(async_session_maker, deal_id) == activities


async def test_won_lost_and_reopened_keep_the_date(committing_client, async_session_maker):
    """AC3: becoming won, reopened, lost and reopened again leave the date."""
    await seed_people(async_session_maker)
    deal_id = await _created_id(
        committing_client, status="negotiating", expected_close_date="2027-01-15"
    )
    for body in (
        {"status": "won"},
        {"status": "following"},
        {"status": "lost", "lost_reason": "price"},
        {"status": "negotiating"},
    ):
        resp = await _update(committing_client, deal_id, body)
        assert resp.status_code == 200, resp.text
        assert resp.json()["data"]["expected_close_date"] == "2027-01-15"
        stored = await _stored(async_session_maker, deal_id)
        assert (stored.status, stored.expected_close_date) == (body["status"], date(2027, 1, 15))


# --- Responses (AC4) ---


async def test_deal_list_returns_the_date_or_null(committing_client, async_session_maker):
    """AC4: the deal list returns YYYY-MM-DD or null."""
    await seed_people(async_session_maker)
    dated = await _created_id(committing_client, expected_close_date="2027-01-15")
    undated = await _created_id(committing_client)
    assert (await _listed(committing_client, dated))["expected_close_date"] == "2027-01-15"
    assert (await _listed(committing_client, undated))["expected_close_date"] is None


async def test_pipeline_card_returns_the_date_or_null(committing_client, async_session_maker):
    """AC4: the pipeline card returns YYYY-MM-DD or null, and follows a change."""
    await seed_people(async_session_maker)
    dated = await _created_id(committing_client, expected_close_date="2027-01-15")
    undated = await _created_id(committing_client)
    assert (await _card(committing_client, dated))["expected_close_date"] == "2027-01-15"
    assert (await _card(committing_client, undated))["expected_close_date"] is None

    await _update(committing_client, dated, {"expected_close_date": ""})
    await _update(committing_client, undated, {"expected_close_date": "2027-02-10"})
    assert (await _card(committing_client, dated))["expected_close_date"] is None
    assert (await _card(committing_client, undated))["expected_close_date"] == "2027-02-10"


async def test_deal_response_keeps_its_other_fields(committing_client, async_session_maker):
    """AC4: create, update and the list return the fields they had plus
    expected_close_date."""
    await seed_people(async_session_maker)
    fields = {
        "id",
        "contact_id",
        "contact_name",
        "contact_company",
        "title",
        "status",
        "priority",
        "amount",
        "source",
        "expected_close_date",
        "assigned_to",
        "assigned_to_name",
        "won_at",
        "lost_reason",
        "lost_note",
        "lost_at",
        "project_id",
        "created_at",
        "updated_at",
    }
    created = await _create(committing_client, expected_close_date="2027-01-15")
    deal_id = created.json()["data"]["id"]
    updated = await _update(committing_client, deal_id, {"title": "Roof"})
    assert set(created.json()["data"]) == fields
    assert set(updated.json()["data"]) == fields
    assert set(await _listed(committing_client, deal_id)) == fields
