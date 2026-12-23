"""The deal endpoints take the lost reason and note, require the reason when a
deal becomes lost, accept only the five statuses and return the three lost
fields.

docs/deal-lost-reason.md 4.1 and 4.3, section 10 items 2, 3 and 6. Every request
goes through `committing_client`, which commits like the real `get_db` even when
the router answers with an error, so anything assigned before a refusal would be
stored and show up here.
"""

import re
from datetime import datetime
from decimal import Decimal

import pytest
import pytest_asyncio
from sqlalchemy import func, select

from app.database import get_db
from app.main import app
from app.models.activity import Activity
from app.models.deal import Deal
from tests._people import ADMIN, REP, logged_in_as, seed_people

DEAL_ID = "d-lost"
DEC_1 = datetime(2026, 12, 1, 9, 30)
LOST_FIELDS = ("lost_reason", "lost_note", "lost_at")
# How the API writes a naive UTC timestamp, updated_at included.
TIMESTAMP = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d+)?Z")


@pytest_asyncio.fixture
async def committing_client(client, async_session_maker):
    """`client`, but each request commits like the real `get_db`."""

    async def _get_db_committing():
        async with async_session_maker() as session:
            yield session
            await session.commit()

    app.dependency_overrides[get_db] = _get_db_committing
    yield client


async def _seed_deal(session_maker, deal_id=DEAL_ID, contact_id="c-mine", **fields) -> None:
    values = {
        "status": "negotiating",
        "amount": Decimal("12000.00"),
        "title": "Original",
        "assigned_to": "u-rep",
        **fields,
    }
    async with session_maker() as session:
        session.add(Deal(id=deal_id, contact_id=contact_id, **values))
        await session.commit()


async def _put(client, user, body, deal_id=DEAL_ID):
    with logged_in_as(user):
        return await client.put(f"/api/deals/{deal_id}", json=body)


async def _deal(session_maker, deal_id=DEAL_ID) -> Deal:
    async with session_maker() as session:
        return (await session.execute(select(Deal).where(Deal.id == deal_id))).scalar_one()


def _columns(deal: Deal) -> dict:
    return {column.name: getattr(deal, column.name) for column in Deal.__table__.columns}


async def _activity_contents(session_maker, deal_id=DEAL_ID) -> list[str]:
    async with session_maker() as session:
        result = await session.execute(
            select(Activity.content)
            .where(Activity.deal_id == deal_id)
            .order_by(Activity.created_at)
        )
        return list(result.scalars().all())


async def _pipeline_cards(client, user=ADMIN) -> list[dict]:
    with logged_in_as(user):
        resp = await client.get("/api/pipeline")
    assert resp.status_code == 200
    return [deal for stage in resp.json()["data"]["stages"] for deal in stage["deals"]]


# --- Examples 1, 3, 4 and 5 through PUT /api/deals/{id} ---


async def test_example_1_becoming_lost_takes_reason_and_note(
    committing_client, async_session_maker
):
    """AC2 and AC4: the request's reason and note reach the business function;
    the response and the stored deal carry them with lost_at, and the status
    change record names them."""
    await seed_people(async_session_maker)
    await _seed_deal(async_session_maker)
    before = datetime.utcnow()

    resp = await _put(
        committing_client,
        REP,
        {"status": "lost", "lost_reason": "price", "lost_note": "比别家贵两成"},
    )

    assert resp.status_code == 200, resp.text
    data = resp.json()["data"]
    assert (data["status"], data["lost_reason"], data["lost_note"]) == (
        "lost",
        "price",
        "比别家贵两成",
    )
    assert TIMESTAMP.fullmatch(data["lost_at"])
    deal = await _deal(async_session_maker)
    assert deal.lost_at >= before
    assert await _activity_contents(async_session_maker) == [
        "Deal status changed from negotiating to lost. Reason: price. Note: 比别家贵两成"
    ]


@pytest.mark.parametrize("note", [None, "", "   "])
async def test_example_3_other_without_note_is_a_400_and_stores_nothing(
    committing_client, async_session_maker, note
):
    """AC3: DealRuleError becomes a 400 in the project's failure envelope with the
    business function's code; the title and amount of the same request are not
    stored and no follow-up record is added."""
    await seed_people(async_session_maker)
    await _seed_deal(async_session_maker)
    before = _columns(await _deal(async_session_maker))
    body = {"status": "lost", "lost_reason": "other", "title": "Changed", "amount": "1.00"}
    if note is not None:
        body["lost_note"] = note

    resp = await _put(committing_client, REP, body)

    assert resp.status_code == 400
    payload = resp.json()
    assert payload["success"] is False
    assert payload["error"]["code"] == "LOST_NOTE_REQUIRED"
    assert set(payload["error"]) == {"code", "message", "fields"}
    assert _columns(await _deal(async_session_maker)) == before
    assert await _activity_contents(async_session_maker) == []


@pytest.mark.parametrize("old_status", ["lead", "following", "negotiating", "won"])
@pytest.mark.parametrize("extra", [{}, {"lost_reason": None}, {"lost_note": "Went quiet"}])
async def test_becoming_lost_without_reason_is_a_400_and_stores_nothing(
    committing_client, async_session_maker, old_status, extra
):
    """CRM-TASK-137 AC1: becoming lost from any other status without a reason
    (absent, null, or with only a note) is a 400 LOST_REASON_REQUIRED; the title
    and amount of the same request are not stored and no follow-up record is
    added."""
    await seed_people(async_session_maker)
    await _seed_deal(async_session_maker, status=old_status)
    before = _columns(await _deal(async_session_maker))

    resp = await _put(
        committing_client, REP, {"status": "lost", "title": "Changed", "amount": "1.00", **extra}
    )

    assert resp.status_code == 400
    payload = resp.json()
    assert payload["success"] is False
    assert payload["error"]["code"] == "LOST_REASON_REQUIRED"
    assert _columns(await _deal(async_session_maker)) == before
    assert await _activity_contents(async_session_maker) == []


@pytest.mark.parametrize("note", [None, "", "   "])
async def test_missing_reason_is_reported_before_the_note(
    committing_client, async_session_maker, note
):
    """CRM-TASK-137 AC1: with neither a reason nor a note the answer is
    LOST_REASON_REQUIRED, not LOST_NOTE_REQUIRED, and nothing is stored."""
    await seed_people(async_session_maker)
    await _seed_deal(async_session_maker)
    before = _columns(await _deal(async_session_maker))
    body = {"status": "lost", "title": "Changed"}
    if note is not None:
        body["lost_note"] = note

    resp = await _put(committing_client, REP, body)

    assert resp.status_code == 400
    assert resp.json()["error"]["code"] == "LOST_REASON_REQUIRED"
    assert _columns(await _deal(async_session_maker)) == before
    assert await _activity_contents(async_session_maker) == []


@pytest.mark.parametrize("with_status", [False, True])
async def test_example_8_old_lost_deal_without_reason_saves_amount(
    committing_client, async_session_maker, with_status
):
    """CRM-TASK-137 AC2 (design example 8): an old lost deal without a reason
    saves an amount change through the API, with or without the unchanged status
    sent along; the reason stays empty, lost_at is unchanged and no follow-up
    record is added."""
    await seed_people(async_session_maker)
    await _seed_deal(async_session_maker, status="lost", lost_at=DEC_1)
    body = {"amount": "13000.00"}
    if with_status:
        body["status"] = "lost"

    resp = await _put(committing_client, REP, body)

    assert resp.status_code == 200, resp.text
    deal = await _deal(async_session_maker)
    assert deal.amount == Decimal("13000.00")
    assert (deal.status, deal.lost_reason, deal.lost_note, deal.lost_at) == (
        "lost",
        None,
        None,
        DEC_1,
    )
    assert await _activity_contents(async_session_maker) == []


async def test_example_4_changing_the_reason_keeps_lost_at_and_logs_nothing(
    committing_client, async_session_maker
):
    """AC2 and AC4: a deal that stays lost takes a new reason through the API;
    lost_at is unchanged and no follow-up record is added."""
    await seed_people(async_session_maker)
    await _seed_deal(async_session_maker, status="lost", lost_reason="unreachable", lost_at=DEC_1)

    resp = await _put(committing_client, REP, {"status": "lost", "lost_reason": "competitor"})

    assert resp.status_code == 200, resp.text
    data = resp.json()["data"]
    assert data["lost_reason"] == "competitor"
    assert data["lost_at"] == "2026-12-01T09:30:00Z"
    deal = await _deal(async_session_maker)
    assert (deal.lost_reason, deal.lost_at) == ("competitor", DEC_1)
    assert await _activity_contents(async_session_maker) == []


async def test_example_5_reopening_clears_all_three_and_keeps_the_first_reason_in_the_log(
    committing_client, async_session_maker
):
    """AC2 and AC4: lost with "unreachable", changed to "competitor", then moved
    back to following: the three fields are empty, the log still names
    "unreachable" and never "competitor"."""
    await seed_people(async_session_maker)
    await _seed_deal(async_session_maker)

    for body in (
        {"status": "lost", "lost_reason": "unreachable"},
        {"status": "lost", "lost_reason": "competitor"},
        {"status": "following", "lost_reason": "price", "lost_note": "ignored"},
    ):
        resp = await _put(committing_client, REP, body)
        assert resp.status_code == 200, resp.text

    data = resp.json()["data"]
    assert data["status"] == "following"
    assert [data[f] for f in LOST_FIELDS] == [None, None, None]
    deal = await _deal(async_session_maker)
    assert [getattr(deal, f) for f in LOST_FIELDS] == [None, None, None]
    log = await _activity_contents(async_session_maker)
    assert log == [
        "Deal status changed from negotiating to lost. Reason: unreachable",
        "Deal status changed from lost to following",
    ]


# --- The five statuses ---

BAD_STATUSES = ["Lost", "LOST", "Won", "1", "0", "closed", ""]


@pytest.mark.parametrize("status", BAD_STATUSES)
async def test_update_rejects_other_statuses(committing_client, async_session_maker, status):
    """AC1: DealUpdate.status takes only the five values; anything else,
    other case or a numeric string included, is the framework's 422 and the deal
    is unchanged."""
    await seed_people(async_session_maker)
    await _seed_deal(async_session_maker)
    before = _columns(await _deal(async_session_maker))

    resp = await _put(committing_client, REP, {"status": status, "title": "Changed"})

    assert resp.status_code == 422
    assert _columns(await _deal(async_session_maker)) == before
    assert await _activity_contents(async_session_maker) == []


@pytest.mark.parametrize("status", BAD_STATUSES)
async def test_deal_create_rejects_other_statuses(committing_client, async_session_maker, status):
    """AC1: DealCreate.status takes only the five values."""
    await seed_people(async_session_maker)
    with logged_in_as(ADMIN):
        resp = await committing_client.post(
            "/api/deals", json={"contact_id": "c-mine", "status": status}
        )
    assert resp.status_code == 422
    async with async_session_maker() as session:
        assert (await session.execute(select(func.count(Deal.id)))).scalar_one() == 0


@pytest.mark.parametrize("status", BAD_STATUSES)
async def test_contact_create_rejects_other_initial_statuses(
    committing_client, async_session_maker, status
):
    """AC1: ContactCreate.initial_status takes only the five values."""
    await seed_people(async_session_maker)
    with logged_in_as(ADMIN):
        resp = await committing_client.post(
            "/api/contacts", json={"name": "Fresh", "initial_status": status}
        )
    assert resp.status_code == 422
    async with async_session_maker() as session:
        assert (await session.execute(select(func.count(Deal.id)))).scalar_one() == 0


@pytest.mark.parametrize("status", ["lead", "following", "negotiating", "won", "lost"])
async def test_the_five_statuses_are_accepted_everywhere(
    committing_client, async_session_maker, status
):
    """AC1, and CRM-TASK-137 AC2: each of the five values still goes through all
    three fields; creating a deal or a contact as lost needs no reason."""
    await seed_people(async_session_maker)
    await _seed_deal(async_session_maker)
    with logged_in_as(ADMIN):
        created = await committing_client.post(
            "/api/deals", json={"contact_id": "c-mine", "status": status}
        )
        contact = await committing_client.post(
            "/api/contacts", json={"name": "Fresh", "initial_status": status}
        )
    updated = await _put(committing_client, REP, {"status": status, "lost_reason": "price"})

    assert created.status_code == 201, created.text
    assert created.json()["data"]["status"] == status
    assert contact.status_code == 201, contact.text
    assert updated.status_code == 200, updated.text
    assert updated.json()["data"]["status"] == status


async def test_status_defaults_are_unchanged(committing_client, async_session_maker):
    """AC1: without a status, a new deal and a new contact's deal are still leads."""
    await seed_people(async_session_maker)
    with logged_in_as(ADMIN):
        created = await committing_client.post("/api/deals", json={"contact_id": "c-mine"})
        contact = await committing_client.post("/api/contacts", json={"name": "Fresh"})
    assert created.status_code == 201
    assert created.json()["data"]["status"] == "lead"
    assert contact.status_code == 201
    contact_id = contact.json()["data"]["id"]
    cards = [c for c in await _pipeline_cards(committing_client) if c["contact_id"] == contact_id]
    assert [c["status"] for c in cards] == ["lead"]


# --- Reason and note ---


@pytest.mark.parametrize("reason", ["Price", "PRICE", "cheap", "", "1"])
async def test_unknown_reason_is_a_422(committing_client, async_session_maker, reason):
    """AC2: lost_reason takes only the seven codes; the deal is unchanged."""
    await seed_people(async_session_maker)
    await _seed_deal(async_session_maker)
    before = _columns(await _deal(async_session_maker))

    resp = await _put(committing_client, REP, {"status": "lost", "lost_reason": reason})

    assert resp.status_code == 422
    assert _columns(await _deal(async_session_maker)) == before


@pytest.mark.parametrize(
    "reason", ["price", "competitor", "budget", "no_need", "unfit", "unreachable", "other"]
)
async def test_each_of_the_seven_reasons_is_accepted(
    committing_client, async_session_maker, reason
):
    """AC1 and AC2: the seven codes defined in schemas/deal.py all go through."""
    await seed_people(async_session_maker)
    await _seed_deal(async_session_maker)
    resp = await _put(
        committing_client, REP, {"status": "lost", "lost_reason": reason, "lost_note": "n"}
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["data"]["lost_reason"] == reason


async def test_note_over_300_after_trimming_is_a_422(committing_client, async_session_maker):
    """AC2: the note is trimmed first and then capped at 300 characters."""
    await seed_people(async_session_maker)
    await _seed_deal(async_session_maker)
    before = _columns(await _deal(async_session_maker))

    too_long = await _put(
        committing_client, REP, {"status": "lost", "lost_reason": "price", "lost_note": "字" * 301}
    )
    assert too_long.status_code == 422
    assert _columns(await _deal(async_session_maker)) == before

    padded = "  " + "字" * 300 + "  "
    fits = await _put(
        committing_client, REP, {"status": "lost", "lost_reason": "price", "lost_note": padded}
    )
    assert fits.status_code == 200, fits.text
    assert (await _deal(async_session_maker)).lost_note == "字" * 300


@pytest.mark.parametrize(
    "note, stored",
    [
        ("  Went quiet  ", "Went quiet"),  # trimmed
        ("", None),  # an empty string clears it
        (None, "Old"),  # null is the same as not sent
    ],
)
async def test_note_trimmed_empty_and_null(committing_client, async_session_maker, note, stored):
    """AC2: surrounding whitespace is trimmed, an empty string is passed on and
    clears the note, null leaves it as it is."""
    await seed_people(async_session_maker)
    await _seed_deal(
        async_session_maker, status="lost", lost_reason="price", lost_note="Old", lost_at=DEC_1
    )

    resp = await _put(committing_client, REP, {"lost_note": note})

    assert resp.status_code == 200, resp.text
    assert resp.json()["data"]["lost_note"] == stored
    deal = await _deal(async_session_maker)
    assert (deal.lost_reason, deal.lost_note, deal.lost_at) == ("price", stored, DEC_1)


async def test_null_reason_is_the_same_as_not_sent(committing_client, async_session_maker):
    """AC2: lost_reason null keeps the deal's reason."""
    await seed_people(async_session_maker)
    await _seed_deal(async_session_maker, status="lost", lost_reason="budget", lost_at=DEC_1)

    resp = await _put(committing_client, REP, {"lost_reason": None, "amount": "13000.00"})

    assert resp.status_code == 200, resp.text
    deal = await _deal(async_session_maker)
    assert (deal.lost_reason, deal.amount) == ("budget", Decimal("13000.00"))


async def test_creating_ignores_reason_and_note(committing_client, async_session_maker):
    """AC3, and CRM-TASK-137 AC2: creating a deal or a contact takes no reason or
    note; a deal created as lost has only lost_at."""
    await seed_people(async_session_maker)
    extra = {"lost_reason": "price", "lost_note": "Should not be kept"}
    with logged_in_as(ADMIN):
        created = await committing_client.post(
            "/api/deals", json={"contact_id": "c-mine", "status": "lost", **extra}
        )
        contact = await committing_client.post(
            "/api/contacts", json={"name": "Fresh", "initial_status": "lost", **extra}
        )

    assert created.status_code == 201, created.text
    assert contact.status_code == 201, contact.text
    async with async_session_maker() as session:
        deals = (await session.execute(select(Deal))).scalars().all()
    assert len(deals) == 2
    for deal in deals:
        assert (deal.status, deal.lost_reason, deal.lost_note) == ("lost", None, None)
        assert deal.lost_at is not None


# --- The three fields in every deal response ---


async def test_list_create_and_update_return_the_three_fields(
    committing_client, async_session_maker
):
    """AC2 and AC5: the deal list and the create and update responses carry
    lost_reason, lost_note and lost_at (there is no single-deal endpoint)."""
    await seed_people(async_session_maker)
    await _seed_deal(
        async_session_maker, status="lost", lost_reason="unfit", lost_note="Too big", lost_at=DEC_1
    )

    with logged_in_as(ADMIN):
        created = await committing_client.post("/api/deals", json={"contact_id": "c-mine"})
        listed = await committing_client.get("/api/deals")
    updated = await _put(committing_client, REP, {"title": "Renamed"})

    created_data = created.json()["data"]
    assert [created_data[f] for f in LOST_FIELDS] == [None, None, None]
    updated_data = updated.json()["data"]
    assert [updated_data[f] for f in LOST_FIELDS] == ["unfit", "Too big", "2026-12-01T09:30:00Z"]
    by_id = {d["id"]: d for d in listed.json()["data"]}
    assert [by_id[DEAL_ID][f] for f in LOST_FIELDS] == ["unfit", "Too big", "2026-12-01T09:30:00Z"]
    assert [by_id[created_data["id"]][f] for f in LOST_FIELDS] == [None, None, None]


async def test_pipeline_cards_return_the_three_fields(committing_client, async_session_maker):
    """AC4: every pipeline card carries lost_reason, lost_note and lost_at, the
    time written like updated_at; stages, order, counts and scope unchanged."""
    await seed_people(async_session_maker)
    await _seed_deal(
        async_session_maker,
        deal_id="d-lost-big",
        status="lost",
        amount=Decimal("500.00"),
        lost_reason="price",
        lost_note="Too dear",
        lost_at=DEC_1,
    )
    await _seed_deal(
        async_session_maker,
        deal_id="d-lost-small",
        status="lost",
        amount=Decimal("100.00"),
        lost_at=DEC_1,
    )
    await _seed_deal(async_session_maker, deal_id="d-open", status="following")
    await _seed_deal(
        async_session_maker,
        deal_id="d-theirs",
        contact_id="c-theirs",
        assigned_to="u-other",
        status="lost",
        lost_reason="budget",
        lost_at=DEC_1,
    )

    with logged_in_as(REP):
        resp = await committing_client.get("/api/pipeline")
    stages = resp.json()["data"]["stages"]

    assert [s["status"] for s in stages] == ["lead", "following", "negotiating", "won", "lost"]
    by_status = {s["status"]: s for s in stages}
    lost = by_status["lost"]
    assert (lost["count"], lost["total_value"]) == (2, 600.0)
    assert [d["id"] for d in lost["deals"]] == ["d-lost-big", "d-lost-small"]
    big, small = lost["deals"]
    assert [big[f] for f in LOST_FIELDS] == ["price", "Too dear", "2026-12-01T09:30:00Z"]
    assert [small[f] for f in LOST_FIELDS] == [None, None, "2026-12-01T09:30:00Z"]
    open_card = by_status["following"]["deals"][0]
    assert [open_card[f] for f in LOST_FIELDS] == [None, None, None]
    for card in (big, small, open_card):
        assert TIMESTAMP.fullmatch(card["updated_at"])
    assert TIMESTAMP.fullmatch(big["lost_at"])


# --- Permission, missing and reassignment come first, as before ---


async def test_rep_editing_someone_elses_deal_is_still_404(committing_client, async_session_maker):
    """AC3, and CRM-TASK-137 AC1: a request that would break a lost rule (the
    missing reason included) on a deal the rep may not see is the usual 404
    NOT_FOUND, and the deal is unchanged."""
    await seed_people(async_session_maker)
    await _seed_deal(async_session_maker, contact_id="c-theirs", assigned_to="u-other")
    before = _columns(await _deal(async_session_maker))

    for body in (
        {"status": "lost"},
        {"status": "lost", "lost_reason": "other"},
        {"status": "lost", "lost_reason": "price", "lost_note": "Peek"},
    ):
        resp = await _put(committing_client, REP, body)
        assert resp.status_code == 404
        assert resp.json()["error"]["code"] == "NOT_FOUND"
    assert _columns(await _deal(async_session_maker)) == before
    assert await _activity_contents(async_session_maker) == []


async def test_missing_deal_is_still_404(committing_client, async_session_maker):
    """AC3: a deal that does not exist answers 404 before any lost rule."""
    await seed_people(async_session_maker)
    resp = await _put(
        committing_client, ADMIN, {"status": "lost", "lost_reason": "other"}, "d-nope"
    )
    assert resp.status_code == 404
    assert resp.json()["error"]["code"] == "NOT_FOUND"


async def test_reassignment_is_still_checked_before_the_lost_rules(
    committing_client, async_session_maker
):
    """AC3: a rep handing their deal to someone else is 403 FORBIDDEN even when
    the same request would also break a lost rule, and nothing is stored."""
    await seed_people(async_session_maker)
    await _seed_deal(async_session_maker)
    before = _columns(await _deal(async_session_maker))

    resp = await _put(
        committing_client,
        REP,
        {"status": "lost", "lost_reason": "other", "assigned_to": "u-other"},
    )

    assert resp.status_code == 403
    assert resp.json()["error"]["code"] == "FORBIDDEN"
    assert _columns(await _deal(async_session_maker)) == before
    assert await _activity_contents(async_session_maker) == []
