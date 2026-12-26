"""CRM-TASK-141: projects from won deals, business rules.

docs/won-deal-to-project.md 4.1 to 4.5 and the rule parts of section 6,
examples 2 and 4 to 12. The business functions are called directly; a session
is committed after a refusal as `get_db` does, so a check placed after a write
would show up here.
"""

from datetime import datetime
from decimal import Decimal

import pytest
from sqlalchemy import event, func, select
from sqlalchemy.exc import IntegrityError

from app.models.activity import Activity
from app.models.contact import Contact
from app.models.deal import Deal
from app.models.project import Project, ProjectStepHistory
from app.services import deal_service, project_service
from app.services.project_service import ProjectFromDealError
from tests._people import ADMIN, BOSS, OTHER, REP, seed_people

DEAL_ID = "d-roof"
CONTACT_ID = "c-jason"
ADDRESS = "18 Jalan Kilang, Shah Alam"
TITLE = "仓库屋顶翻新"
FORM = {
    "customer_name": "Jason Lee",
    "address": ADDRESS,
    "service_type": TITLE,
    "project_manager": "Alwin Tan",
    "current_step": 5,
}


async def _seed(
    session_maker,
    *,
    status="won",
    title=TITLE,
    address=ADDRESS,
    deal_owner="u-rep",
    contact_owner="u-rep",
) -> None:
    await seed_people(session_maker)
    async with session_maker() as session:
        session.add(
            Contact(id=CONTACT_ID, name="Jason Lee", address=address, assigned_to=contact_owner)
        )
        session.add(
            Deal(
                id=DEAL_ID,
                contact_id=CONTACT_ID,
                title=title,
                status=status,
                amount=Decimal("48000.00"),
                assigned_to=deal_owner,
            )
        )
        await session.commit()


async def _prefill(session_maker, user, deal_id=DEAL_ID) -> dict:
    async with session_maker() as session:
        result = await project_service.get_deal_prefill(session, user, deal_id)
        await session.commit()
    return result


async def _create(session_maker, user, data=None, deal_id=DEAL_ID) -> dict:
    async with session_maker() as session:
        result = await project_service.create_project_from_deal(
            session, user, deal_id, dict(FORM if data is None else data)
        )
        await session.commit()
    return result


async def _refused(session_maker, call, user, deal_id=DEAL_ID) -> ProjectFromDealError:
    """The error raised; the session is committed afterwards all the same."""
    async with session_maker() as session:
        with pytest.raises(ProjectFromDealError) as raised:
            if call == "prefill":
                await project_service.get_deal_prefill(session, user, deal_id)
            else:
                await project_service.create_project_from_deal(session, user, deal_id, dict(FORM))
        await session.commit()
    return raised.value


async def _projects(session_maker) -> list[Project]:
    async with session_maker() as session:
        result = await session.execute(select(Project).order_by(Project.created_at))
        return list(result.scalars().all())


async def _history(session_maker, project_id) -> list[ProjectStepHistory]:
    async with session_maker() as session:
        result = await session.execute(
            select(ProjectStepHistory)
            .where(ProjectStepHistory.project_id == project_id)
            .order_by(ProjectStepHistory.step_no)
        )
        return list(result.scalars().all())


async def _deal_columns(session_maker) -> dict:
    async with session_maker() as session:
        deal = await session.get(Deal, DEAL_ID)
        return {column.name: getattr(deal, column.name) for column in Deal.__table__.columns}


async def _activity_count(session_maker) -> int:
    async with session_maker() as session:
        return (await session.execute(select(func.count()).select_from(Activity))).scalar()


async def _source(session_maker, user, project_id):
    async with session_maker() as session:
        return await project_service.get_project_deal(session, user, project_id)


async def _deal_dict(session_maker) -> dict:
    async with session_maker() as session:
        return await deal_service.get_deal(session, DEAL_ID)


async def _set_deleted(session_maker, model, record_id) -> None:
    async with session_maker() as session:
        (await session.get(model, record_id)).deleted_at = datetime.utcnow()
        await session.commit()


# --- Creating from a deal (4.2) ---


async def test_example_2_creates_the_project_with_its_deal_and_one_history_row(
    async_session_maker,
):
    """AC2 (built with deal_id, history only the picked step without photos, deal
    unchanged, no activity) and AC4 (no deal_id in the returned project); AC5
    (the source shows title, status and the customer the rep may open)."""
    await _seed(async_session_maker)
    deal_before = await _deal_columns(async_session_maker)

    result = await _create(async_session_maker, REP)

    (project,) = await _projects(async_session_maker)
    assert project.deal_id == DEAL_ID
    assert result["id"] == project.id
    assert "deal_id" not in result
    assert (result["customer_name"], result["address"], result["service_type"]) == (
        "Jason Lee",
        ADDRESS,
        TITLE,
    )
    assert (result["project_manager"], result["current_step"]) == ("Alwin Tan", 5)
    assert [(h["step_no"], h["photos"]) for h in result["history"]] == [(5, [])]
    assert [(h.step_no, h.photos) for h in await _history(async_session_maker, project.id)] == [
        (5, [])
    ]
    assert await _deal_columns(async_session_maker) == deal_before
    assert await _activity_count(async_session_maker) == 0

    source = await _source(async_session_maker, REP, project.id)
    assert source == {
        "title": TITLE,
        "status": "won",
        "contact_id": CONTACT_ID,
        "contact_name": "Jason Lee",
    }


async def test_current_step_defaults_to_5(async_session_maker):
    """AC2: without a step the project starts at step 5 with that one history row."""
    await _seed(async_session_maker)
    data = {k: v for k, v in FORM.items() if k != "current_step"}
    result = await _create(async_session_maker, REP, data)

    assert result["current_step"] == 5
    assert [h["step_no"] for h in result["history"]] == [5]


@pytest.mark.parametrize("step", [3, 10])
async def test_steps_3_and_10_carry_no_sample_photos(async_session_maker, step):
    """AC2 and AC7: picking step 3 or 10 writes that one row with no sample photo names."""
    await _seed(async_session_maker)
    result = await _create(async_session_maker, REP, {**FORM, "current_step": step})

    rows = await _history(async_session_maker, result["id"])
    assert [(h.step_no, h.photos) for h in rows] == [(step, [])]


async def test_example_3_deal_and_prefill_point_at_the_project(async_session_maker):
    """AC1 and AC6: after building, the deal returns the project's id and the
    prefill returns it too."""
    await _seed(async_session_maker)
    result = await _create(async_session_maker, REP)

    assert (await _deal_dict(async_session_maker))["project_id"] == result["id"]
    assert (await _prefill(async_session_maker, REP))["project_id"] == result["id"]


async def test_example_4_losing_the_race_rolls_back_and_reports_the_winner(
    async_session_maker, monkeypatch
):
    """AC3: the check misses the project another request has just written, the
    insert hits the unique index, the transaction is rolled back and the same
    PROJECT_EXISTS is raised with the existing project's id; one project only."""
    await _seed(async_session_maker)
    async with async_session_maker() as session:
        session.add(
            Project(id="p-first", customer_name="Jason Lee", current_step=5, deal_id=DEAL_ID)
        )
        await session.commit()

    real_lookup = project_service._live_project_id
    calls = []

    async def first_misses(db, deal_id):
        calls.append(deal_id)
        if len(calls) == 1:
            return None
        return await real_lookup(db, deal_id)

    monkeypatch.setattr(project_service, "_live_project_id", first_misses)

    async with async_session_maker() as session:
        with pytest.raises(ProjectFromDealError) as raised:
            await project_service.create_project_from_deal(session, REP, DEAL_ID, dict(FORM))
        await session.commit()

    assert raised.value.code == "PROJECT_EXISTS"
    assert raised.value.fields == {"project_id": "p-first"}
    assert len(calls) == 2
    assert [p.id for p in await _projects(async_session_maker)] == ["p-first"]
    assert await _history(async_session_maker, "p-first") == []


async def test_race_lost_to_a_project_deleted_again_raises_the_original_error(
    async_session_maker, monkeypatch
):
    """AC3: when the second look finds no project either, the unique index error
    is raised as it was."""
    await _seed(async_session_maker)
    async with async_session_maker() as session:
        session.add(
            Project(id="p-first", customer_name="Jason Lee", current_step=5, deal_id=DEAL_ID)
        )
        await session.commit()

    async def always_misses(db, deal_id):
        return None

    monkeypatch.setattr(project_service, "_live_project_id", always_misses)

    async with async_session_maker() as session:
        with pytest.raises(IntegrityError):
            await project_service.create_project_from_deal(session, REP, DEAL_ID, dict(FORM))

    assert [p.id for p in await _projects(async_session_maker)] == ["p-first"]


async def test_example_5_reopened_deal_keeps_its_project(async_session_maker):
    """AC1, AC2 and AC5: moved back to negotiating, the prefill still returns the
    project's id, building again is PROJECT_EXISTS (checked before DEAL_NOT_WON)
    and the source shows the current status."""
    await _seed(async_session_maker)
    result = await _create(async_session_maker, REP)
    async with async_session_maker() as session:
        await deal_service.update_deal(session, DEAL_ID, {"status": "negotiating"}, "u-rep")
        await session.commit()

    assert (await _prefill(async_session_maker, REP))["project_id"] == result["id"]
    error = await _refused(async_session_maker, "create", REP)
    assert (error.code, error.fields) == ("PROJECT_EXISTS", {"project_id": result["id"]})
    assert (await _source(async_session_maker, REP, result["id"]))["status"] == "negotiating"
    assert (await _deal_dict(async_session_maker))["project_id"] == result["id"]
    assert len(await _projects(async_session_maker)) == 1


async def test_example_6_deleting_the_project_frees_the_deal(async_session_maker):
    """AC4 (delete_project clears deal_id) and AC1, AC2, AC6: the deal has no
    project again, and building again makes a new one from scratch."""
    await _seed(async_session_maker)
    first = await _create(async_session_maker, REP)
    async with async_session_maker() as session:
        assert await project_service.delete_project(session, first["id"]) is True
        await session.commit()

    (deleted,) = await _projects(async_session_maker)
    assert deleted.deleted_at is not None
    assert deleted.deal_id is None
    assert (await _deal_dict(async_session_maker))["project_id"] is None
    assert (await _prefill(async_session_maker, REP))["project_id"] is None

    second = await _create(async_session_maker, REP)
    assert second["id"] != first["id"]
    assert [h["step_no"] for h in second["history"]] == [5]
    assert (await _deal_dict(async_session_maker))["project_id"] == second["id"]


async def test_example_7_deleted_customer_hides_the_source(async_session_maker):
    """AC1, AC2 and AC5: with the customer deleted the project stays, the source
    is None and the prefill and building are NOT_FOUND."""
    await _seed(async_session_maker)
    result = await _create(async_session_maker, REP)
    await _set_deleted(async_session_maker, Contact, CONTACT_ID)

    assert await _source(async_session_maker, REP, result["id"]) is None
    assert (await _refused(async_session_maker, "prefill", REP)).code == "NOT_FOUND"
    assert (await _refused(async_session_maker, "create", REP)).code == "NOT_FOUND"
    (project,) = await _projects(async_session_maker)
    assert project.deleted_at is None


async def test_deleted_deal_hides_the_source(async_session_maker):
    """AC5: with the deal deleted the source is None, for an admin too."""
    await _seed(async_session_maker)
    result = await _create(async_session_maker, REP)
    await _set_deleted(async_session_maker, Deal, DEAL_ID)

    assert await _source(async_session_maker, REP, result["id"]) is None
    assert await _source(async_session_maker, ADMIN, result["id"]) is None


async def test_example_8_rep_who_cannot_see_the_deal_gets_no_source(async_session_maker):
    """AC5 and AC4: another rep gets no source and no project return has deal_id;
    the prefill and building are NOT_FOUND for them."""
    await _seed(async_session_maker)
    result = await _create(async_session_maker, REP)

    assert await _source(async_session_maker, OTHER, result["id"]) is None
    async with async_session_maker() as session:
        detail = await project_service.get_project(session, result["id"])
        listed = await project_service.list_projects(session)
    assert detail["customer_name"] == "Jason Lee"
    assert "deal_id" not in detail
    assert all("deal_id" not in p for p in listed)
    assert (await _refused(async_session_maker, "prefill", OTHER)).code == "NOT_FOUND"
    assert (await _refused(async_session_maker, "create", OTHER)).code == "NOT_FOUND"


async def test_project_without_a_deal_has_no_source(async_session_maker):
    """AC5: a project built by hand has no source, for an admin too."""
    await seed_people(async_session_maker)
    async with async_session_maker() as session:
        result = await project_service.create_project(session, {"customer_name": "Walk-in"})
        await session.commit()

    assert await _source(async_session_maker, ADMIN, result["id"]) is None


@pytest.mark.parametrize("status", ["lead", "following", "negotiating", "lost"])
async def test_example_9_deal_not_won_builds_nothing(async_session_maker, status):
    """AC1 and AC2: a deal that is not won and has no project is DEAL_NOT_WON for
    the prefill and for building; nothing is written."""
    await _seed(async_session_maker, status=status)
    deal_before = await _deal_columns(async_session_maker)

    assert (await _refused(async_session_maker, "prefill", REP)).code == "DEAL_NOT_WON"
    assert (await _refused(async_session_maker, "create", REP)).code == "DEAL_NOT_WON"
    assert await _projects(async_session_maker) == []
    assert await _deal_columns(async_session_maker) == deal_before
    assert await _activity_count(async_session_maker) == 0


async def test_example_10_no_address_and_no_title_prefill_empty(async_session_maker):
    """AC1: no address and no title give empty strings; building with them empty works."""
    await _seed(async_session_maker, title=None, address=None)

    prefill = await _prefill(async_session_maker, REP)
    assert prefill == {
        "project_id": None,
        "deal_title": None,
        "contact_name": "Jason Lee",
        "customer_name": "Jason Lee",
        "address": "",
        "service_type": "",
    }

    result = await _create(async_session_maker, REP, {**FORM, "address": "", "service_type": ""})
    assert (result["address"], result["service_type"]) == ("", "")


async def test_example_11_long_address_becomes_one_trimmed_line(async_session_maker):
    """AC1: newlines and runs of whitespace become one space, the ends are
    trimmed, then the first 300 (address) and 100 (service type) characters are
    kept without a trailing space."""
    long_address = "  \n" + "a" * 299 + "\r\n\t  " + "b" * 117
    long_title = "\t" + "x" * 99 + "  \n y" + "z" * 50
    assert len(long_address) == 424
    await _seed(async_session_maker, address=long_address, title=long_title)

    prefill = await _prefill(async_session_maker, REP)
    assert prefill["address"] == "a" * 299
    assert prefill["service_type"] == "x" * 99
    assert prefill["deal_title"] == long_title


async def test_whitespace_runs_inside_become_one_space(async_session_maker):
    """AC1: inside the limit every run of whitespace, newlines included, is one space."""
    await _seed(
        async_session_maker,
        address="Lot 7,\n\nJalan   Ampang\r\n 50450  KL ",
        title=" Roof \n repair ",
    )

    prefill = await _prefill(async_session_maker, REP)
    assert prefill["address"] == "Lot 7, Jalan Ampang 50450 KL"
    assert prefill["service_type"] == "Roof repair"


async def test_example_12_reassigned_customer_gets_no_address_or_link(async_session_maker):
    """AC1 (no address when the rep may not open the customer) and AC5
    (contact_id empty then, no amount in the source)."""
    await _seed(async_session_maker, contact_owner="u-other")

    prefill = await _prefill(async_session_maker, REP)
    assert prefill["address"] == ""
    assert (prefill["customer_name"], prefill["service_type"]) == ("Jason Lee", TITLE)

    result = await _create(async_session_maker, REP, {**FORM, "address": ""})
    source = await _source(async_session_maker, REP, result["id"])
    assert source == {
        "title": TITLE,
        "status": "won",
        "contact_id": None,
        "contact_name": "Jason Lee",
    }
    assert "amount" not in source


async def test_manager_of_the_deal_owner_gets_the_prefill(async_session_maker):
    """AC1: a manager whose report owns the deal and the customer gets the address."""
    await _seed(async_session_maker)
    assert (await _prefill(async_session_maker, BOSS))["address"] == ADDRESS


@pytest.mark.parametrize("call", ["prefill", "create"])
async def test_admin_gets_not_found_for_missing_and_deleted_deals(async_session_maker, call):
    """AC1 and AC2: an admin, whom may_access_deal passes without a lookup, gets
    NOT_FOUND for a deal that does not exist and for a deleted one; nothing is
    written."""
    await _seed(async_session_maker)
    assert (await _refused(async_session_maker, call, ADMIN, "d-missing")).code == "NOT_FOUND"

    await _set_deleted(async_session_maker, Deal, DEAL_ID)
    assert (await _refused(async_session_maker, call, ADMIN)).code == "NOT_FOUND"
    assert await _projects(async_session_maker) == []


# --- Unchanged project behaviour (4.5) ---


async def test_manual_create_and_seed_keep_their_history_and_no_deal(async_session_maker):
    """AC4: a manual project still backfills steps 1..n with the sample photos
    and has no deal_id; the demo seed has none either; returns carry no deal_id."""
    async with async_session_maker() as session:
        result = await project_service.create_project(
            session, {"customer_name": "Walk-in", "current_step": 3}
        )
        await session.commit()
    assert [h["step_no"] for h in result["history"]] == [1, 2, 3]
    assert result["history"][2]["photos"] == [
        "inspection-01.jpg",
        "inspection-02.jpg",
        "inspection-03.jpg",
    ]
    assert "deal_id" not in result

    async with async_session_maker() as session:
        await project_service.seed_demo(session)
        await session.commit()
    assert all(p.deal_id is None for p in await _projects(async_session_maker))


# --- Project ids by deal and the deal's project_id (4.3) ---


async def test_project_ids_by_deal_returns_only_projects_not_deleted(async_session_maker):
    """AC5: one call maps each deal to its project that is not deleted; deals
    without one are left out; no ids give an empty map."""
    async with async_session_maker() as session:
        session.add_all(
            [
                Project(id="p-a", customer_name="A", deal_id="d-a"),
                Project(id="p-b", customer_name="B", deal_id="d-b", deleted_at=datetime.utcnow()),
                Project(id="p-manual", customer_name="M"),
            ]
        )
        await session.commit()

    async with async_session_maker() as session:
        assert await project_service.project_ids_by_deal(session, ["d-a", "d-b", "d-c"]) == {
            "d-a": "p-a"
        }
        assert await project_service.project_ids_by_deal(session, []) == {}


async def test_deal_list_reads_project_ids_in_one_query(async_session_maker):
    """AC6: the deal list carries each deal's project_id, read with one query on
    projects for all deals rather than one per deal."""
    await seed_people(async_session_maker)
    async with async_session_maker() as session:
        for n in range(3):
            session.add(Deal(id=f"d-{n}", contact_id="c-mine", status="won", assigned_to="u-rep"))
        session.add(Project(id="p-0", customer_name="Mine", deal_id="d-0"))
        session.add(Project(id="p-2", customer_name="Mine", deal_id="d-2"))
        await session.commit()

    statements = []

    def record(conn, cursor, statement, parameters, context, executemany):
        statements.append(statement)

    async with async_session_maker() as session:
        engine = session.get_bind()
        event.listen(engine, "before_cursor_execute", record)
        try:
            deals = await deal_service.list_deals(session, REP)
        finally:
            event.remove(engine, "before_cursor_execute", record)

    assert {d["id"]: d["project_id"] for d in deals} == {"d-0": "p-0", "d-1": None, "d-2": "p-2"}
    assert len([s for s in statements if "FROM projects" in s]) == 1


async def test_create_and_update_deal_return_project_id(async_session_maker):
    """AC6: creating and updating a deal return project_id too."""
    await seed_people(async_session_maker)
    async with async_session_maker() as session:
        created = await deal_service.create_deal(session, "c-mine", {"status": "won"}, "u-rep")
        await session.commit()
    assert created["project_id"] is None

    async with async_session_maker() as session:
        session.add(Project(id="p-new", customer_name="Mine", deal_id=created["id"]))
        await session.commit()
    async with async_session_maker() as session:
        updated = await deal_service.update_deal(
            session, created["id"], {"title": "Renamed"}, "u-rep"
        )
        await session.commit()
    assert updated["project_id"] == "p-new"
