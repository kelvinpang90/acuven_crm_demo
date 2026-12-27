"""CRM-TASK-142: the from-deal endpoints, the project detail's source, the
pipeline's project_id and the length checks on the project bodies.

docs/won-deal-to-project.md 4.1 to 4.4 and 4.6, design examples 2 to 9 and 12
through the API. Every request goes through `committing_client`, which commits
like the real `get_db` even when the router answers with an error, so anything
written before a refusal would be stored and show up here.

AC numbers are this task's acceptance criteria: AC1 the two endpoints, AC2 the
from-deal body, AC3 the lengths on ProjectCreate and ProjectUpdate, AC4 the
detail's `deal` and no `deal_id` anywhere, AC5 the pipeline's project_id and
DealResponse.
"""

from datetime import datetime
from decimal import Decimal

import pytest
import pytest_asyncio
from sqlalchemy import event, func, select

from app.database import get_db
from app.main import app
from app.models.activity import Activity
from app.models.contact import Contact
from app.models.deal import Deal
from app.models.project import Project, ProjectStepHistory
from app.schemas.deal import DealResponse
from app.services import project_service
from tests._people import ADMIN, BOSS, OTHER, REP, logged_in_as, seed_people

DEAL_ID = "d-roof"
CONTACT_ID = "c-jason"
ADDRESS = "18 Jalan Kilang, Shah Alam"
TITLE = "仓库屋顶翻新"
FROM_DEAL = f"/api/projects/from-deal/{DEAL_ID}"
BODY = {
    "customer_name": "Jason Lee",
    "address": ADDRESS,
    "service_type": TITLE,
    "project_manager": "Alwin Tan",
}
PREFILL_KEYS = {
    "project_id",
    "deal_title",
    "contact_name",
    "customer_name",
    "address",
    "service_type",
}


@pytest_asyncio.fixture
async def committing_client(client, async_session_maker):
    """`client`, but each request commits like the real `get_db`."""

    async def _get_db_committing():
        async with async_session_maker() as session:
            yield session
            await session.commit()

    app.dependency_overrides[get_db] = _get_db_committing
    yield client


async def _seed(
    session_maker,
    *,
    status="won",
    deal_owner="u-rep",
    contact_owner="u-rep",
) -> None:
    await seed_people(session_maker)
    async with session_maker() as session:
        session.add(
            Contact(
                id=CONTACT_ID,
                name="Jason Lee",
                phone="60144444444",
                address=ADDRESS,
                assigned_to=contact_owner,
            )
        )
        session.add(
            Deal(
                id=DEAL_ID,
                contact_id=CONTACT_ID,
                title=TITLE,
                status=status,
                amount=Decimal("48000.00"),
                assigned_to=deal_owner,
            )
        )
        await session.commit()


async def _get_prefill(client, user, deal_id=DEAL_ID):
    with logged_in_as(user):
        return await client.get(f"/api/projects/from-deal/{deal_id}")


async def _post(client, user, body=None, deal_id=DEAL_ID):
    with logged_in_as(user):
        return await client.post(
            f"/api/projects/from-deal/{deal_id}", json=BODY if body is None else body
        )


async def _detail(client, user, project_id):
    with logged_in_as(user):
        return await client.get(f"/api/projects/{project_id}")


async def _projects(session_maker) -> list[Project]:
    async with session_maker() as session:
        result = await session.execute(select(Project).order_by(Project.created_at))
        return list(result.scalars().all())


async def _history_count(session_maker) -> int:
    async with session_maker() as session:
        return (
            await session.execute(select(func.count()).select_from(ProjectStepHistory))
        ).scalar_one()


async def _activity_count(session_maker) -> int:
    async with session_maker() as session:
        return (await session.execute(select(func.count()).select_from(Activity))).scalar_one()


async def _deal_columns(session_maker) -> dict:
    async with session_maker() as session:
        deal = await session.get(Deal, DEAL_ID)
        return {column.name: getattr(deal, column.name) for column in Deal.__table__.columns}


async def _assert_nothing_built(session_maker) -> None:
    assert await _projects(session_maker) == []
    assert await _history_count(session_maker) == 0
    assert await _activity_count(session_maker) == 0


def _error(resp) -> dict:
    payload = resp.json()
    assert payload["success"] is False
    assert set(payload["error"]) == {"code", "message", "fields"}
    return payload["error"]


async def _pipeline_cards(client, user) -> dict[str, dict]:
    with logged_in_as(user):
        resp = await client.get("/api/pipeline")
    assert resp.status_code == 200, resp.text
    return {deal["id"]: deal for stage in resp.json()["data"]["stages"] for deal in stage["deals"]}


# --- Design examples through the API ---


async def test_example_2_builds_the_project_and_the_detail_names_the_deal(
    committing_client, async_session_maker
):
    """AC1 (201 and the project, step 5 by default) and AC4 (the detail carries
    deal, the create response neither deal nor deal_id); the deal is unchanged
    and no follow-up record is written."""
    await _seed(async_session_maker)
    deal_before = await _deal_columns(async_session_maker)

    resp = await _post(committing_client, REP)

    assert resp.status_code == 201, resp.text
    data = resp.json()["data"]
    assert (data["customer_name"], data["address"], data["service_type"]) == (
        "Jason Lee",
        ADDRESS,
        TITLE,
    )
    assert (data["project_manager"], data["current_step"]) == ("Alwin Tan", 5)
    assert [(h["step_no"], h["photos"]) for h in data["history"]] == [(5, [])]
    assert "deal" not in data and "deal_id" not in data
    (project,) = await _projects(async_session_maker)
    assert (project.id, project.deal_id) == (data["id"], DEAL_ID)
    assert await _deal_columns(async_session_maker) == deal_before
    assert await _activity_count(async_session_maker) == 0

    detail = await _detail(committing_client, REP, data["id"])
    assert detail.status_code == 200
    assert detail.json()["data"]["deal"] == {
        "title": TITLE,
        "status": "won",
        "contact_id": CONTACT_ID,
        "contact_name": "Jason Lee",
    }
    assert "deal_id" not in detail.json()["data"]


async def test_example_3_pipeline_prefill_and_deal_list_point_at_the_project(
    committing_client, async_session_maker
):
    """AC5 (the card carries project_id) and AC1 (the prefill returns 200 with
    project_id and the other fields); the deal list carries it too."""
    await _seed(async_session_maker)
    project_id = (await _post(committing_client, REP)).json()["data"]["id"]

    assert (await _pipeline_cards(committing_client, REP))[DEAL_ID]["project_id"] == project_id
    prefill = await _get_prefill(committing_client, REP)
    assert prefill.status_code == 200
    assert prefill.json()["data"]["project_id"] == project_id
    with logged_in_as(REP):
        listed = await committing_client.get("/api/deals")
    assert {d["id"]: d["project_id"] for d in listed.json()["data"]} == {DEAL_ID: project_id}


async def test_example_4_second_post_is_a_409_with_the_project_id(
    committing_client, async_session_maker
):
    """AC1: once the deal has a project, POST is 409 PROJECT_EXISTS in the
    failure envelope with fields.project_id; still one project and one history row."""
    await _seed(async_session_maker)
    first = (await _post(committing_client, REP)).json()["data"]["id"]

    resp = await _post(committing_client, BOSS)

    assert resp.status_code == 409
    error = _error(resp)
    assert (error["code"], error["fields"]) == ("PROJECT_EXISTS", {"project_id": first})
    assert [p.id for p in await _projects(async_session_maker)] == [first]
    assert await _history_count(async_session_maker) == 1


async def test_example_4_losing_the_race_is_the_same_409(
    committing_client, async_session_maker, monkeypatch
):
    """AC1: when the check misses a project written meanwhile and the insert hits
    the unique index, the answer is the same 409 with that project's id and
    nothing of the losing request is stored."""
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

    resp = await _post(committing_client, REP)

    assert resp.status_code == 409
    error = _error(resp)
    assert (error["code"], error["fields"]) == ("PROJECT_EXISTS", {"project_id": "p-first"})
    assert [p.id for p in await _projects(async_session_maker)] == ["p-first"]
    assert await _history_count(async_session_maker) == 0


async def test_example_5_reopened_deal_keeps_its_project(committing_client, async_session_maker):
    """AC1 (whatever the deal's status, GET is 200 with project_id and POST is
    409, not DEAL_NOT_WON), AC4 (the source shows the current status) and AC5
    (the card in its new column still carries project_id)."""
    await _seed(async_session_maker)
    project_id = (await _post(committing_client, REP)).json()["data"]["id"]
    with logged_in_as(REP):
        moved = await committing_client.put(f"/api/deals/{DEAL_ID}", json={"status": "negotiating"})
    assert moved.status_code == 200, moved.text

    prefill = await _get_prefill(committing_client, REP)
    assert prefill.status_code == 200
    data = prefill.json()["data"]
    assert set(data) == PREFILL_KEYS
    assert data["project_id"] == project_id
    assert (data["customer_name"], data["address"], data["service_type"]) == (
        "Jason Lee",
        ADDRESS,
        TITLE,
    )

    again = await _post(committing_client, REP)
    assert again.status_code == 409
    assert _error(again)["fields"] == {"project_id": project_id}

    detail = (await _detail(committing_client, REP, project_id)).json()["data"]
    assert detail["deal"]["status"] == "negotiating"
    card = (await _pipeline_cards(committing_client, REP))[DEAL_ID]
    assert (card["status"], card["project_id"]) == ("negotiating", project_id)
    assert len(await _projects(async_session_maker)) == 1


async def test_example_6_deleting_the_project_frees_the_deal(
    committing_client, async_session_maker
):
    """AC1 and AC5: after DELETE the prefill and the card have no project_id, and
    POST builds a new project from scratch."""
    await _seed(async_session_maker)
    first = (await _post(committing_client, REP)).json()["data"]["id"]
    with logged_in_as(REP):
        deleted = await committing_client.delete(f"/api/projects/{first}")
    assert deleted.status_code == 200

    assert (await _pipeline_cards(committing_client, REP))[DEAL_ID]["project_id"] is None
    assert (await _get_prefill(committing_client, REP)).json()["data"]["project_id"] is None

    second = await _post(committing_client, REP)
    assert second.status_code == 201, second.text
    data = second.json()["data"]
    assert data["id"] != first
    assert [h["step_no"] for h in data["history"]] == [5]
    assert (await _pipeline_cards(committing_client, REP))[DEAL_ID]["project_id"] == data["id"]


async def test_example_7_deleted_customer_hides_the_source(committing_client, async_session_maker):
    """AC4 (the project stays, its detail's deal is null) and AC1 (GET and POST
    are 404 NOT_FOUND once the customer and its deal are deleted)."""
    await _seed(async_session_maker)
    project_id = (await _post(committing_client, REP)).json()["data"]["id"]
    now = datetime.utcnow()
    async with async_session_maker() as session:
        (await session.get(Contact, CONTACT_ID)).deleted_at = now
        (await session.get(Deal, DEAL_ID)).deleted_at = now
        await session.commit()

    detail = await _detail(committing_client, REP, project_id)
    assert detail.status_code == 200
    assert detail.json()["data"]["customer_name"] == "Jason Lee"
    assert detail.json()["data"]["deal"] is None
    for resp in (
        await _get_prefill(committing_client, ADMIN),
        await _post(committing_client, ADMIN),
    ):
        assert resp.status_code == 404
        assert _error(resp)["code"] == "NOT_FOUND"
    assert len(await _projects(async_session_maker)) == 1


async def test_example_8_rep_who_cannot_see_the_deal(committing_client, async_session_maker):
    """AC4: another rep opens the project and gets its fields with deal null and
    no deal_id; AC1: for them GET and POST are the same 404 as a missing deal,
    and nothing more is built."""
    await _seed(async_session_maker)
    project_id = (await _post(committing_client, REP)).json()["data"]["id"]

    detail = await _detail(committing_client, OTHER, project_id)
    assert detail.status_code == 200
    data = detail.json()["data"]
    assert (data["customer_name"], data["address"]) == ("Jason Lee", ADDRESS)
    assert data["deal"] is None
    assert "deal_id" not in data

    hidden = [await _get_prefill(committing_client, OTHER), await _post(committing_client, OTHER)]
    missing = [
        await _get_prefill(committing_client, OTHER, "d-missing"),
        await _post(committing_client, OTHER, deal_id="d-missing"),
    ]
    for resp in hidden + missing:
        assert resp.status_code == 404
        assert _error(resp)["code"] == "NOT_FOUND"
    assert [_error(r)["message"] for r in hidden] == [_error(r)["message"] for r in missing]
    assert len(await _projects(async_session_maker)) == 1


@pytest.mark.parametrize("status", ["lead", "following", "negotiating", "lost"])
async def test_example_9_deal_not_won_builds_nothing(
    committing_client, async_session_maker, status
):
    """AC1: without a project and not won, GET and POST are 400 DEAL_NOT_WON in
    the failure envelope, and nothing is built."""
    await _seed(async_session_maker, status=status)
    deal_before = await _deal_columns(async_session_maker)

    for resp in (await _get_prefill(committing_client, REP), await _post(committing_client, REP)):
        assert resp.status_code == 400
        assert _error(resp)["code"] == "DEAL_NOT_WON"
    await _assert_nothing_built(async_session_maker)
    assert await _deal_columns(async_session_maker) == deal_before


async def test_example_12_reassigned_customer_gets_no_address_or_link(
    committing_client, async_session_maker
):
    """AC1 (the prefill has the name and service type but no address) and AC4
    (the detail's deal has contact_id null when the rep may not open the customer)."""
    await _seed(async_session_maker, contact_owner="u-other")

    prefill = await _get_prefill(committing_client, REP)
    assert prefill.status_code == 200
    assert prefill.json()["data"] == {
        "project_id": None,
        "deal_title": TITLE,
        "contact_name": "Jason Lee",
        "customer_name": "Jason Lee",
        "address": "",
        "service_type": TITLE,
    }

    created = await _post(committing_client, REP, {**BODY, "address": ""})
    assert created.status_code == 201, created.text
    detail = (await _detail(committing_client, REP, created.json()["data"]["id"])).json()["data"]
    assert detail["deal"] == {
        "title": TITLE,
        "status": "won",
        "contact_id": None,
        "contact_name": "Jason Lee",
    }


# --- Login, roles and missing deals ---


@pytest.mark.parametrize("method", ["get", "post"])
async def test_both_endpoints_need_a_login(committing_client, async_session_maker, method):
    """AC1: without a valid login both endpoints are 401 and nothing is built."""
    await _seed(async_session_maker)
    resp = await committing_client.request(
        method.upper(),
        FROM_DEAL,
        json=BODY if method == "post" else None,
        headers={"Authorization": "Bearer not-a-valid-token"},
    )
    assert resp.status_code == 401
    await _assert_nothing_built(async_session_maker)


@pytest.mark.parametrize("user", [REP, BOSS, ADMIN], ids=["sales", "manager", "admin"])
async def test_the_three_roles_get_the_prefill_and_build(
    committing_client, async_session_maker, user
):
    """AC1: the deal's own rep, their manager and an admin get 200 with an empty
    project_id and the prefill, then 201 on POST."""
    await _seed(async_session_maker)

    prefill = await _get_prefill(committing_client, user)
    assert prefill.status_code == 200, prefill.text
    data = prefill.json()["data"]
    assert set(data) == PREFILL_KEYS
    assert (data["project_id"], data["address"]) == (None, ADDRESS)

    created = await _post(committing_client, user)
    assert created.status_code == 201, created.text
    assert len(await _projects(async_session_maker)) == 1


@pytest.mark.parametrize("user", [OTHER, ADMIN], ids=["sales", "admin"])
async def test_missing_deal_is_404_and_builds_nothing(committing_client, async_session_maker, user):
    """AC1: a deal that does not exist is 404 NOT_FOUND for GET and POST, an
    admin included, and nothing is built."""
    await _seed(async_session_maker)
    for resp in (
        await _get_prefill(committing_client, user, "d-missing"),
        await _post(committing_client, user, deal_id="d-missing"),
    ):
        assert resp.status_code == 404
        assert _error(resp)["code"] == "NOT_FOUND"
    await _assert_nothing_built(async_session_maker)


async def test_deal_id_named_advance_reaches_the_from_deal_endpoint(
    committing_client, async_session_maker
):
    """AC1: POST /from-deal/advance is the from-deal endpoint (404 NOT_FOUND for
    a missing deal), not a project's advance."""
    await _seed(async_session_maker)
    resp = await _post(committing_client, ADMIN, deal_id="advance")
    assert resp.status_code == 404
    assert _error(resp)["code"] == "NOT_FOUND"
    await _assert_nothing_built(async_session_maker)


# --- The from-deal body ---


BAD_BODIES = [
    {k: v for k, v in BODY.items() if k != "customer_name"},
    {**BODY, "customer_name": None},
    {**BODY, "customer_name": ""},
    {**BODY, "customer_name": "   "},
    {**BODY, "customer_name": "\n\t "},
    {**BODY, "customer_name": 123},
    {**BODY, "customer_name": "a" * 201},
    {**BODY, "address": "a" * 301},
    {**BODY, "address": None},
    {**BODY, "service_type": "a" * 101},
    {**BODY, "project_manager": "a" * 101},
    {**BODY, "current_step": 0},
    {**BODY, "current_step": 12},
    {**BODY, "current_step": -1},
    {**BODY, "current_step": "five"},
    {**BODY, "current_step": None},
]


@pytest.mark.parametrize("body", BAD_BODIES)
async def test_bad_bodies_are_the_frameworks_422(committing_client, async_session_maker, body):
    """AC2: a missing, empty or blank customer name, a non-string, text over 200,
    300, 100 or 100 characters and a step outside 1 to 11 are the framework's
    422, and nothing is built."""
    await _seed(async_session_maker)
    resp = await _post(committing_client, REP, body)
    assert resp.status_code == 422
    assert "detail" in resp.json()
    await _assert_nothing_built(async_session_maker)


async def test_text_is_trimmed_before_the_length_check(committing_client, async_session_maker):
    """AC2: surrounding whitespace is trimmed first, so text at each limit plus
    padding fits and is stored trimmed."""
    await _seed(async_session_maker)
    body = {
        "customer_name": "  " + "n" * 200 + "\n",
        "address": "\t" + "a" * 300 + "  ",
        "service_type": " " + "s" * 100 + " ",
        "project_manager": "  " + "m" * 100,
    }

    resp = await _post(committing_client, REP, body)

    assert resp.status_code == 201, resp.text
    (project,) = await _projects(async_session_maker)
    assert (
        project.customer_name,
        project.address,
        project.service_type,
        project.project_manager,
    ) == (
        "n" * 200,
        "a" * 300,
        "s" * 100,
        "m" * 100,
    )


@pytest.mark.parametrize("step", [1, 3, 10, 11])
async def test_steps_1_to_11_are_accepted(committing_client, async_session_maker, step):
    """AC2: every step from 1 to 11 goes through and is the one history row."""
    await _seed(async_session_maker)
    resp = await _post(committing_client, REP, {**BODY, "current_step": step})
    assert resp.status_code == 201, resp.text
    data = resp.json()["data"]
    assert data["current_step"] == step
    assert [(h["step_no"], h["photos"]) for h in data["history"]] == [(step, [])]


async def test_only_the_customer_name_is_required(committing_client, async_session_maker):
    """AC2: with only a customer name the other text is empty and the step is 5."""
    await _seed(async_session_maker)
    resp = await _post(committing_client, REP, {"customer_name": " Jason Lee "})
    assert resp.status_code == 201, resp.text
    data = resp.json()["data"]
    assert (data["customer_name"], data["address"], data["service_type"]) == ("Jason Lee", "", "")
    assert (data["project_manager"], data["current_step"]) == ("", 5)


# --- The detail's deal, and no deal_id anywhere ---


async def test_only_the_detail_returns_deal_and_nothing_returns_deal_id(
    committing_client, async_session_maker
):
    """AC4: the list, create, update and advance responses carry neither deal nor
    deal_id; the detail carries deal and no deal_id."""
    await _seed(async_session_maker)
    project_id = (await _post(committing_client, REP)).json()["data"]["id"]

    with logged_in_as(REP):
        listed = await committing_client.get("/api/projects")
        created = await committing_client.post("/api/projects", json={"customer_name": "Walk-in"})
        updated = await committing_client.put(
            f"/api/projects/{project_id}", json={"address": "New"}
        )
        advanced = await committing_client.post(f"/api/projects/{project_id}/advance", json={})
        detail = await committing_client.get(f"/api/projects/{project_id}")

    for resp in (listed, created, updated, advanced, detail):
        assert resp.status_code in (200, 201), resp.text
    projects = listed.json()["data"] + [r.json()["data"] for r in (created, updated, advanced)]
    for project in projects:
        assert "deal" not in project
        assert "deal_id" not in project
    assert "deal_id" not in detail.json()["data"]
    assert detail.json()["data"]["deal"]["title"] == TITLE


async def test_manual_project_detail_has_deal_null(committing_client, async_session_maker):
    """AC4: a project built by hand has deal null in its detail, for an admin too."""
    await seed_people(async_session_maker)
    with logged_in_as(ADMIN):
        created = await committing_client.post("/api/projects", json={"customer_name": "Walk-in"})
    project_id = created.json()["data"]["id"]

    for user in (ADMIN, REP):
        detail = await _detail(committing_client, user, project_id)
        assert detail.status_code == 200
        assert detail.json()["data"]["deal"] is None


@pytest.mark.parametrize("user", [BOSS, ADMIN], ids=["manager", "admin"])
async def test_detail_deal_follows_the_callers_own_access(
    committing_client, async_session_maker, user
):
    """AC4: the rep's manager and an admin see the source with the customer link."""
    await _seed(async_session_maker)
    project_id = (await _post(committing_client, REP)).json()["data"]["id"]
    deal = (await _detail(committing_client, user, project_id)).json()["data"]["deal"]
    assert deal == {
        "title": TITLE,
        "status": "won",
        "contact_id": CONTACT_ID,
        "contact_name": "Jason Lee",
    }
    assert "amount" not in deal


async def test_missing_project_detail_is_still_404(committing_client, async_session_maker):
    """AC4: the detail of a project that does not exist is still 404 NOT_FOUND."""
    await seed_people(async_session_maker)
    resp = await _detail(committing_client, REP, "p-missing")
    assert resp.status_code == 404
    assert _error(resp)["code"] == "NOT_FOUND"


# --- The pipeline's project_id and DealResponse ---


async def _seed_pipeline(session_maker) -> None:
    await seed_people(session_maker)
    async with session_maker() as session:
        session.add_all(
            [
                Deal(
                    id="d-won-big",
                    contact_id="c-mine",
                    status="won",
                    amount=Decimal("900.00"),
                    assigned_to="u-rep",
                ),
                Deal(
                    id="d-won-small",
                    contact_id="c-mine",
                    status="won",
                    amount=Decimal("100.00"),
                    assigned_to="u-rep",
                ),
                Deal(
                    id="d-open",
                    contact_id="c-mine",
                    status="negotiating",
                    amount=Decimal("500.00"),
                    assigned_to="u-rep",
                ),
                Deal(
                    id="d-gone",
                    contact_id="c-mine",
                    status="won",
                    amount=Decimal("50.00"),
                    assigned_to="u-rep",
                ),
                Deal(
                    id="d-theirs",
                    contact_id="c-theirs",
                    status="won",
                    amount=Decimal("700.00"),
                    assigned_to="u-other",
                ),
                Project(id="p-big", customer_name="Mine", deal_id="d-won-big"),
                Project(id="p-open", customer_name="Mine", deal_id="d-open"),
                # A deleted project is not the deal's project, even with deal_id still set.
                Project(
                    id="p-gone",
                    customer_name="Mine",
                    deal_id="d-gone",
                    deleted_at=datetime.utcnow(),
                ),
                Project(id="p-theirs", customer_name="Theirs", deal_id="d-theirs"),
            ]
        )
        await session.commit()


async def test_pipeline_cards_carry_project_id_with_one_extra_query(
    committing_client, async_session_maker
):
    """AC5: each card carries its project's id or null, in any column; projects
    are read with one query for all columns; stages, order, counts, totals and
    the rep's scope are unchanged."""
    await _seed_pipeline(async_session_maker)
    statements = []

    def record(conn, cursor, statement, parameters, context, executemany):
        statements.append(statement)

    async with async_session_maker() as session:
        engine = session.get_bind()
    event.listen(engine, "before_cursor_execute", record)
    try:
        with logged_in_as(REP):
            resp = await committing_client.get("/api/pipeline")
    finally:
        event.remove(engine, "before_cursor_execute", record)

    assert resp.status_code == 200, resp.text
    stages = resp.json()["data"]["stages"]
    assert [s["status"] for s in stages] == ["lead", "following", "negotiating", "won", "lost"]
    by_status = {s["status"]: s for s in stages}
    won = by_status["won"]
    assert (won["count"], won["total_value"]) == (3, 1050.0)
    assert [(d["id"], d["project_id"]) for d in won["deals"]] == [
        ("d-won-big", "p-big"),
        ("d-won-small", None),
        ("d-gone", None),
    ]
    assert [(d["id"], d["project_id"]) for d in by_status["negotiating"]["deals"]] == [
        ("d-open", "p-open")
    ]
    assert len([s for s in statements if "FROM projects" in s]) == 1


async def test_pipeline_card_keeps_its_other_fields(committing_client, async_session_maker):
    """AC5: a card has exactly the fields it had plus project_id."""
    await _seed_pipeline(async_session_maker)
    card = (await _pipeline_cards(committing_client, REP))["d-won-big"]
    assert set(card) == {
        "id",
        "contact_id",
        "contact_name",
        "contact_company",
        "title",
        "amount",
        "source",
        "priority",
        "status",
        "assigned_to",
        "assigned_to_name",
        "lost_reason",
        "lost_note",
        "lost_at",
        "expected_close_date",
        "updated_at",
        "project_id",
    }


async def test_empty_pipeline_still_answers(committing_client, async_session_maker):
    """AC5: with no deals at all the pipeline answers the five empty columns."""
    await seed_people(async_session_maker)
    with logged_in_as(REP):
        resp = await committing_client.get("/api/pipeline")
    assert resp.status_code == 200
    assert [(s["count"], s["deals"]) for s in resp.json()["data"]["stages"]] == [(0, [])] * 5


async def test_deal_list_and_deal_response_carry_project_id(committing_client, async_session_maker):
    """AC5: the deal list returns project_id and DealResponse keeps it."""
    await _seed_pipeline(async_session_maker)
    with logged_in_as(ADMIN):
        listed = await committing_client.get("/api/deals")
    deals = {d["id"]: d for d in listed.json()["data"]}
    assert {i: d["project_id"] for i, d in deals.items()} == {
        "d-won-big": "p-big",
        "d-won-small": None,
        "d-open": "p-open",
        "d-gone": None,
        "d-theirs": "p-theirs",
    }
    assert DealResponse.model_validate(deals["d-won-big"]).project_id == "p-big"
    assert DealResponse.model_validate(deals["d-won-small"]).project_id is None


# --- Lengths on the existing create and update (4.6) ---


TOO_LONG = [
    {"customer_name": "a" * 201},
    {"address": "a" * 301},
    {"service_type": "a" * 101},
    {"project_manager": "a" * 101},
]


@pytest.mark.parametrize("extra", TOO_LONG)
async def test_create_over_the_limits_is_a_422(committing_client, async_session_maker, extra):
    """AC3: ProjectCreate refuses text over 200, 300, 100 or 100 characters with
    a 422, and nothing is built."""
    await seed_people(async_session_maker)
    with logged_in_as(REP):
        resp = await committing_client.post(
            "/api/projects", json={"customer_name": "Walk-in", **extra}
        )
    assert resp.status_code == 422
    assert await _projects(async_session_maker) == []


@pytest.mark.parametrize("extra", TOO_LONG)
async def test_update_over_the_limits_is_a_422(committing_client, async_session_maker, extra):
    """AC3: ProjectUpdate refuses the same lengths with a 422 and the project is unchanged."""
    await seed_people(async_session_maker)
    with logged_in_as(REP):
        created = await committing_client.post("/api/projects", json={"customer_name": "Walk-in"})
        project_id = created.json()["data"]["id"]
        resp = await committing_client.put(f"/api/projects/{project_id}", json=extra)
    assert resp.status_code == 422
    (project,) = await _projects(async_session_maker)
    assert (
        project.customer_name,
        project.address,
        project.service_type,
        project.project_manager,
    ) == (
        "Walk-in",
        "",
        "",
        "",
    )


async def test_create_and_update_take_the_limits_and_do_not_trim(
    committing_client, async_session_maker
):
    """AC3: text at the limits goes through; nothing is trimmed, so padding that
    takes the text over the limit is a 422 and padding within it is kept."""
    await seed_people(async_session_maker)
    at_limits = {
        "customer_name": "n" * 200,
        "address": "a" * 300,
        "service_type": "s" * 100,
        "project_manager": "m" * 100,
    }
    with logged_in_as(REP):
        created = await committing_client.post("/api/projects", json=at_limits)
        padded_over = await committing_client.post(
            "/api/projects", json={"customer_name": " " + "n" * 200}
        )
        project_id = created.json()["data"]["id"]
        updated = await committing_client.put(
            f"/api/projects/{project_id}", json={"address": " Kept "}
        )
        cleared = await committing_client.put(
            f"/api/projects/{project_id}", json={"customer_name": None}
        )

    assert created.status_code == 201, created.text
    assert padded_over.status_code == 422
    assert updated.status_code == 200, updated.text
    assert updated.json()["data"]["address"] == " Kept "
    assert cleared.status_code == 200, cleared.text
    assert cleared.json()["data"]["customer_name"] == "n" * 200
    assert [h["step_no"] for h in created.json()["data"]["history"]] == [1]
