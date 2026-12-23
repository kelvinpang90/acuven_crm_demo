"""The lost reason, note and time follow the deal's status.

docs/deal-lost-reason.md 4.1 and 4.2: becoming lost needs a reason and records
when, staying lost lets the reason and note change, leaving lost clears all
three; "other" needs a note. The business functions are called directly and every session is
committed, as `get_db` does even when the router answers with an error, so a
check placed after an assignment would show up here.
"""

from datetime import datetime
from decimal import Decimal

import pytest
from sqlalchemy import select

from app.models.activity import Activity
from app.models.contact import Contact
from app.models.deal import Deal
from app.services import contact_service, deal_service
from app.services.deal_service import DealRuleError
from tests._people import ADMIN, REP, seed_people

DEAL_ID = "d-lost"
DEC_1 = datetime(2026, 12, 1, 9, 30)


async def _seed_deal(session_maker, **fields) -> None:
    values = {"status": "negotiating", "amount": Decimal("12000.00"), **fields}
    async with session_maker() as session:
        session.add(Contact(id="c-lost", name="Buyer", assigned_to="u-rep"))
        session.add(Deal(id=DEAL_ID, contact_id="c-lost", assigned_to="u-rep", **values))
        await session.commit()


async def _update(session_maker, data: dict) -> dict:
    async with session_maker() as session:
        result = await deal_service.update_deal(session, DEAL_ID, data, "u-rep")
        await session.commit()
    return result


async def _refused(session_maker, data: dict) -> str:
    """The error code; the session is committed afterwards all the same."""
    async with session_maker() as session:
        with pytest.raises(DealRuleError) as raised:
            await deal_service.update_deal(session, DEAL_ID, data, "u-rep")
        await session.commit()
    return raised.value.code


async def _deal(session_maker) -> Deal:
    async with session_maker() as session:
        return (await session.execute(select(Deal).where(Deal.id == DEAL_ID))).scalar_one()


def _columns(deal: Deal) -> dict:
    return {column.name: getattr(deal, column.name) for column in Deal.__table__.columns}


async def _activity_contents(session_maker) -> list[str]:
    async with session_maker() as session:
        result = await session.execute(
            select(Activity.content)
            .where(Activity.deal_id == DEAL_ID)
            .order_by(Activity.created_at)
        )
        return list(result.scalars().all())


# --- update_deal: the four cases of 4.1 ---


async def test_example_1_becoming_lost_records_reason_note_time_and_log(async_session_maker):
    """AC1 and AC3: becoming lost sets lost_at to now (UTC) and the status change
    log carries the reason and the note."""
    await _seed_deal(async_session_maker)
    before = datetime.utcnow()
    result = await _update(
        async_session_maker,
        {"status": "lost", "lost_reason": "price", "lost_note": "比别家贵两成"},
    )
    after = datetime.utcnow()

    deal = await _deal(async_session_maker)
    assert deal.status == "lost"
    assert deal.lost_reason == "price"
    assert deal.lost_note == "比别家贵两成"
    assert before <= deal.lost_at <= after
    assert result["lost_reason"] == "price"
    assert result["lost_note"] == "比别家贵两成"
    assert result["lost_at"] == deal.lost_at.isoformat()
    assert await _activity_contents(async_session_maker) == [
        "Deal status changed from negotiating to lost. Reason: price. Note: 比别家贵两成"
    ]


@pytest.mark.parametrize("note", [None, "", "   "])
async def test_example_3_other_without_note_changes_nothing(async_session_maker, note):
    """AC2: "other" with no note (absent, empty or blank) raises LOST_NOTE_REQUIRED
    before anything is assigned: the deal is unchanged and no log is added."""
    await _seed_deal(async_session_maker)
    before = _columns(await _deal(async_session_maker))

    data = {"status": "lost", "lost_reason": "other", "amount": Decimal("9000.00")}
    if note is not None:
        data["lost_note"] = note
    assert await _refused(async_session_maker, data) == "LOST_NOTE_REQUIRED"

    assert _columns(await _deal(async_session_maker)) == before
    assert await _activity_contents(async_session_maker) == []


@pytest.mark.parametrize("with_status", [False, True])
async def test_example_4_staying_lost_changes_reason_keeps_time_and_log(
    async_session_maker, with_status
):
    """AC1 and AC3: staying lost changes the reason, lost_at stays, no log is
    written -- also when the unchanged status is sent along."""
    await _seed_deal(async_session_maker, status="lost", lost_reason="unreachable", lost_at=DEC_1)
    data = {"lost_reason": "competitor"}
    if with_status:
        data["status"] = "lost"
    await _update(async_session_maker, data)

    deal = await _deal(async_session_maker)
    assert deal.lost_reason == "competitor"
    assert deal.lost_at == DEC_1
    assert await _activity_contents(async_session_maker) == []


async def test_staying_lost_keeps_what_is_not_sent(async_session_maker):
    """AC1: staying lost without a reason or note keeps the ones stored."""
    await _seed_deal(
        async_session_maker,
        status="lost",
        lost_reason="unfit",
        lost_note="Needs on-premise",
        lost_at=DEC_1,
    )
    await _update(async_session_maker, {"amount": Decimal("15000.00")})

    deal = await _deal(async_session_maker)
    assert deal.amount == Decimal("15000.00")
    assert (deal.lost_reason, deal.lost_note, deal.lost_at) == ("unfit", "Needs on-premise", DEC_1)


async def test_examples_5_and_6_reopen_clears_and_losing_again_records_anew(
    async_session_maker,
):
    """AC1 and AC3: leaving lost clears all three and ignores a sent reason; the
    log still has the reason given when it became lost, not the later one;
    becoming lost again records a new time and reason."""
    await _seed_deal(async_session_maker)
    await _update(async_session_maker, {"status": "lost", "lost_reason": "unreachable"})
    async with async_session_maker() as session:
        (await session.get(Deal, DEAL_ID)).lost_at = DEC_1
        await session.commit()
    await _update(async_session_maker, {"lost_reason": "competitor"})

    # Example 5
    await _update(
        async_session_maker,
        {"status": "following", "lost_reason": "price", "lost_note": "ignored"},
    )
    deal = await _deal(async_session_maker)
    assert deal.status == "following"
    assert (deal.lost_reason, deal.lost_note, deal.lost_at) == (None, None, None)
    logs = await _activity_contents(async_session_maker)
    assert logs == [
        "Deal status changed from negotiating to lost. Reason: unreachable",
        "Deal status changed from lost to following",
    ]
    assert not any("competitor" in log for log in logs)

    # Example 6
    before = datetime.utcnow()
    await _update(async_session_maker, {"status": "lost", "lost_reason": "budget"})
    deal = await _deal(async_session_maker)
    assert deal.lost_reason == "budget"
    assert deal.lost_note is None
    assert deal.lost_at >= before


async def test_neither_end_lost_ignores_reason_and_note(async_session_maker):
    """AC1 and AC3: when the result is not lost the sent reason and note are
    ignored, and the status change log reads as before."""
    await _seed_deal(async_session_maker, status="lead")
    await _update(
        async_session_maker,
        {"status": "following", "lost_reason": "other", "lost_note": "x"},
    )

    deal = await _deal(async_session_maker)
    assert deal.status == "following"
    assert (deal.lost_reason, deal.lost_note, deal.lost_at) == (None, None, None)
    assert await _activity_contents(async_session_maker) == [
        "Deal status changed from lead to following"
    ]


# --- update_deal: reason and note ---


@pytest.mark.parametrize("old_status", ["lead", "following", "negotiating", "won"])
@pytest.mark.parametrize(
    "extra",
    [{}, {"lost_reason": None}, {"lost_note": "  Went quiet  "}, {"lost_note": ""}],
)
async def test_becoming_lost_without_reason_is_refused(async_session_maker, old_status, extra):
    """CRM-TASK-137 AC1: becoming lost from any other status without a reason
    (absent, null, or with only a note) raises LOST_REASON_REQUIRED before
    anything is assigned: the deal, the amount sent along included, is unchanged
    and no log is added."""
    await _seed_deal(async_session_maker, status=old_status)
    before = _columns(await _deal(async_session_maker))

    data = {"status": "lost", "amount": Decimal("9000.00"), **extra}
    assert await _refused(async_session_maker, data) == "LOST_REASON_REQUIRED"

    assert _columns(await _deal(async_session_maker)) == before
    assert await _activity_contents(async_session_maker) == []


async def test_missing_reason_is_reported_before_the_note_check(async_session_maker):
    """CRM-TASK-137 AC1: the reason check comes before the note check, so a
    request that would also fail on the note gets LOST_REASON_REQUIRED."""
    await _seed_deal(async_session_maker)
    before = _columns(await _deal(async_session_maker))

    assert (
        await _refused(async_session_maker, {"status": "lost", "lost_note": "   "})
        == "LOST_REASON_REQUIRED"
    )
    assert _columns(await _deal(async_session_maker)) == before
    assert await _activity_contents(async_session_maker) == []


async def test_old_lost_deal_without_reason_saves_without_status(async_session_maker):
    """CRM-TASK-137 AC2: an old lost deal without a reason saves a title change
    when the status is not sent either; its empty reason stays."""
    await _seed_deal(async_session_maker, status="lost", lost_at=DEC_1)
    await _update(async_session_maker, {"title": "Renamed"})

    deal = await _deal(async_session_maker)
    assert deal.title == "Renamed"
    assert (deal.lost_reason, deal.lost_note, deal.lost_at) == (None, None, DEC_1)
    assert await _activity_contents(async_session_maker) == []


async def test_example_8_old_lost_deal_without_reason_saves_amount(async_session_maker):
    """CRM-TASK-137 AC2 (design example 8): an old lost deal without a reason
    saves an amount change, the unchanged status sent along, and keeps its empty
    reason."""
    await _seed_deal(async_session_maker, status="lost", lost_at=DEC_1)
    await _update(async_session_maker, {"status": "lost", "amount": Decimal("13000.00")})

    deal = await _deal(async_session_maker)
    assert deal.amount == Decimal("13000.00")
    assert (deal.lost_reason, deal.lost_note, deal.lost_at) == (None, None, DEC_1)


async def test_old_lost_deal_without_reason_takes_a_note(async_session_maker):
    """AC2, and CRM-TASK-137 AC2: an old lost deal with no reason still takes a
    note alone."""
    await _seed_deal(async_session_maker, status="lost", lost_at=DEC_1)
    await _update(async_session_maker, {"lost_note": "Called twice"})

    deal = await _deal(async_session_maker)
    assert (deal.lost_reason, deal.lost_note) == (None, "Called twice")


async def test_empty_note_is_stored_as_null(async_session_maker):
    """AC2: an empty note clears it to null."""
    await _seed_deal(
        async_session_maker, status="lost", lost_reason="price", lost_note="Old", lost_at=DEC_1
    )
    await _update(async_session_maker, {"lost_note": ""})

    deal = await _deal(async_session_maker)
    assert (deal.lost_reason, deal.lost_note) == ("price", None)


async def test_other_with_its_stored_note_saves_an_amount_change(async_session_maker):
    """AC2: "other" with the note already stored passes with only the amount sent."""
    await _seed_deal(
        async_session_maker,
        status="lost",
        lost_reason="other",
        lost_note="Merged with parent",
        lost_at=DEC_1,
    )
    await _update(async_session_maker, {"amount": Decimal("1.00")})

    deal = await _deal(async_session_maker)
    assert deal.amount == Decimal("1.00")
    assert (deal.lost_reason, deal.lost_note) == ("other", "Merged with parent")


@pytest.mark.parametrize("note", ["", "  "])
async def test_clearing_the_note_of_other_is_refused(async_session_maker, note):
    """AC2: clearing the note of an "other" deal raises LOST_NOTE_REQUIRED and
    changes nothing."""
    await _seed_deal(
        async_session_maker,
        status="lost",
        lost_reason="other",
        lost_note="Merged with parent",
        lost_at=DEC_1,
    )
    before = _columns(await _deal(async_session_maker))

    assert (
        await _refused(async_session_maker, {"lost_note": note, "amount": Decimal("1.00")})
        == "LOST_NOTE_REQUIRED"
    )
    assert _columns(await _deal(async_session_maker)) == before
    assert await _activity_contents(async_session_maker) == []


async def test_example_9_won_to_lost_clears_won_at_and_records_lost_at(async_session_maker):
    """AC1 and AC3: won -> lost clears won_at and sets lost_at to now."""
    await _seed_deal(async_session_maker, status="won", won_at=DEC_1)
    before = datetime.utcnow()
    await _update(async_session_maker, {"status": "lost", "lost_reason": "no_need"})

    deal = await _deal(async_session_maker)
    assert deal.won_at is None
    assert deal.lost_reason == "no_need"
    assert deal.lost_at >= before
    assert await _activity_contents(async_session_maker) == [
        "Deal status changed from won to lost. Reason: no_need"
    ]


# --- Creating and importing (4.2) ---


async def _deals_of(session_maker, contact_name: str) -> list[Deal]:
    async with session_maker() as session:
        result = await session.execute(
            select(Deal)
            .join(Contact, Contact.id == Deal.contact_id)
            .where(Contact.name == contact_name)
        )
        return list(result.scalars().all())


@pytest.mark.parametrize("status", ["lost", "lead"])
async def test_create_deal_records_lost_at_only_when_lost(async_session_maker, status):
    """AC4, and CRM-TASK-137 AC2: create_deal as lost is still taken without a
    reason and has lost_at now; otherwise all three are empty; the returned deal
    carries the three fields."""
    await seed_people(async_session_maker)
    before = datetime.utcnow()
    async with async_session_maker() as session:
        result = await deal_service.create_deal(session, "c-mine", {"status": status}, "u-rep")
        await session.commit()

    (deal,) = await _deals_of(async_session_maker, "Mine")
    assert (deal.lost_reason, deal.lost_note) == (None, None)
    if status == "lost":
        assert deal.lost_at >= before
    else:
        assert deal.lost_at is None
    assert {k: result[k] for k in ("lost_reason", "lost_note", "lost_at")} == {
        "lost_reason": None,
        "lost_note": None,
        "lost_at": deal.lost_at.isoformat() if deal.lost_at else None,
    }


@pytest.mark.parametrize("status", ["lost", "won"])
async def test_create_contact_initial_deal_records_lost_at_only_when_lost(
    async_session_maker, status
):
    """AC4, and CRM-TASK-137 AC2: the initial deal of a new contact as lost is
    still taken without a reason and has lost_at now; otherwise all three are
    empty."""
    await seed_people(async_session_maker)
    before = datetime.utcnow()
    async with async_session_maker() as session:
        await contact_service.create_contact(
            session, {"name": "Fresh", "initial_status": status}, REP
        )
        await session.commit()

    (deal,) = await _deals_of(async_session_maker, "Fresh")
    assert deal.status == status
    assert (deal.lost_reason, deal.lost_note) == (None, None)
    if status == "lost":
        assert deal.lost_at >= before
    else:
        assert deal.lost_at is None


async def test_example_10_import_records_lost_at_in_both_modes(async_session_maker):
    """AC4, and CRM-TASK-137 AC2 (design example 10): an imported lost row is
    still taken without a reason and gets lost_at at import time, both as a new
    contact and as a deal on an existing one; other rows get none."""
    await seed_people(async_session_maker)
    rows = [
        {"name": "Imported Lost", "status": "lost"},
        {"name": "Imported Lead", "status": "lead"},
        {"id": "c-mine", "status": "lost"},
    ]
    before = datetime.utcnow()
    async with async_session_maker() as session:
        result = await contact_service.import_contacts(session, rows, ADMIN)
        await session.commit()
    assert (result["inserted"], result["deals_added"], result["errors"]) == (2, 1, [])

    for name, lost in (("Imported Lost", True), ("Imported Lead", False), ("Mine", True)):
        (deal,) = await _deals_of(async_session_maker, name)
        assert (deal.lost_reason, deal.lost_note) == (None, None)
        if lost:
            assert deal.lost_at >= before
        else:
            assert deal.lost_at is None


async def test_deal_dict_returns_the_three_fields(async_session_maker):
    """AC4: the deal's dict carries lost_reason, lost_note and lost_at."""
    await _seed_deal(
        async_session_maker, status="lost", lost_reason="budget", lost_note="Q3", lost_at=DEC_1
    )
    async with async_session_maker() as session:
        result = await deal_service.get_deal(session, DEAL_ID)

    assert result["lost_reason"] == "budget"
    assert result["lost_note"] == "Q3"
    assert result["lost_at"] == DEC_1.isoformat()
