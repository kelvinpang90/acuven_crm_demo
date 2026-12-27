"""CRM-TASK-156: search, filters, per-column limit and owners on GET /api/pipeline.

docs/pipeline-filter.md section 4. AC numbers are this task's acceptance
criteria: AC1 the five parameters and their 422s, AC2 what search looks in and
how, AC3 role scope first and the owner/source `none` values, AC4 count,
total_value, limit, order, hidden customers and card fields, AC5 `owners`.

Cast (see tests/_people.py): REP reports to BOSS, and so does GONE, who is
deactivated; OTHER is on nobody's team. `u-missing` owns a deal but has no user
row.
"""

from datetime import datetime
from decimal import Decimal

from app.models.contact import Contact
from app.models.deal import Deal
from app.models.user import User
from tests._people import ADMIN, BOSS, REP, logged_in_as, seed_people

STAGES = ["lead", "following", "negotiating", "won", "lost"]

CARD_FIELDS = {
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


def _deal(deal_id, contact_id, title, status, amount, priority, source, assigned_to, **extra):
    return Deal(
        id=deal_id,
        contact_id=contact_id,
        title=title,
        status=status,
        amount=Decimal(amount),
        priority=priority,
        source=source,
        assigned_to=assigned_to,
        **extra,
    )


async def _seed(session_maker) -> None:
    await seed_people(session_maker)
    now = datetime.utcnow()
    async with session_maker() as session:
        session.add_all(
            [
                User(
                    id="u-gone",
                    name="Gone",
                    email="gone@example.com",
                    password_hash="x",
                    role="sales",
                    manager_id="u-boss",
                    is_active=False,
                ),
                Contact(
                    id="c-acme",
                    name="Jason Lee",
                    company="Acme Roofing",
                    phone="60199999999",
                    email="jason@sample.com",
                    assigned_to="u-rep",
                ),
                Contact(id="c-archived", name="Roof Archived", is_archived=1),
                Contact(id="c-deleted", name="Roof Deleted", deleted_at=now),
                _deal(
                    "d-fence", "c-acme", "Fence repair", "lead", "500", "high", "retail", "u-rep"
                ),
                _deal("d-roof", "c-mine", "Roof 50% off", "following", "300", "mid", None, "u-rep"),
                _deal("d-500", "c-mine", "Plan 500", "following", "290", "mid", "retail", "u-rep"),
                _deal("d-ab", "c-mine", "a_b plan", "lead", "200", "low", "saas", "u-gone"),
                _deal("d-axb", "c-mine", "axb plan", "lead", "190", "low", "saas", "u-gone"),
                _deal("d-path", "c-mine", "path/to", "negotiating", "100", "mid", "saas", "u-boss"),
                _deal("d-pathto", "c-mine", "pathto", "negotiating", "90", "mid", "saas", "u-boss"),
                _deal("d-other", "c-theirs", "Other roof", "won", "80", "high", "food", "u-other"),
                _deal("d-unowned", "c-orphan", "Unowned", "won", "50", "high", None, None),
                _deal("d-ghost", "c-theirs", "Ghost", "lost", "70", "low", "banking", "u-missing"),
                _deal("d-arch", "c-archived", "Roof", "lead", "999", "high", "retail", "u-rep"),
                _deal("d-cdel", "c-deleted", "Roof", "lead", "999", "high", "retail", "u-rep"),
                _deal(
                    "d-del",
                    "c-mine",
                    "Roof",
                    "lead",
                    "999",
                    "high",
                    "retail",
                    "u-rep",
                    deleted_at=now,
                ),
            ]
        )
        await session.commit()


async def _get(client, user, **params):
    with logged_in_as(user):
        return await client.get("/api/pipeline", params=params)


async def _data(client, user, **params) -> dict:
    resp = await _get(client, user, **params)
    assert resp.status_code == 200, resp.text
    return resp.json()["data"]


async def _ids(client, user, **params) -> set[str]:
    data = await _data(client, user, **params)
    return {deal["id"] for stage in data["stages"] for deal in stage["deals"]}


ADMIN_ALL = {
    "d-fence",
    "d-roof",
    "d-500",
    "d-ab",
    "d-axb",
    "d-path",
    "d-pathto",
    "d-other",
    "d-unowned",
    "d-ghost",
}
BOSS_ALL = {"d-fence", "d-roof", "d-500", "d-ab", "d-axb", "d-path", "d-pathto"}
REP_ALL = {"d-fence", "d-roof", "d-500"}


# --- No parameters ---


async def test_no_parameters_answers_as_before(client, async_session_maker):
    """AC4 and 4.1 (no parameter: same as before plus owners): five columns in
    order, whole-column count and total, amount high to low, archived and
    deleted customers and deleted deals left out, the card fields unchanged."""
    await _seed(async_session_maker)
    data = await _data(client, ADMIN)

    assert set(data) == {"stages", "owners"}
    assert [s["status"] for s in data["stages"]] == STAGES
    assert [
        (s["count"], s["total_value"], [d["id"] for d in s["deals"]]) for s in data["stages"]
    ] == [
        (3, 890.0, ["d-fence", "d-ab", "d-axb"]),
        (2, 590.0, ["d-roof", "d-500"]),
        (2, 190.0, ["d-path", "d-pathto"]),
        (2, 130.0, ["d-other", "d-unowned"]),
        (1, 70.0, ["d-ghost"]),
    ]
    cards = [deal for stage in data["stages"] for deal in stage["deals"]]
    assert all(set(card) == CARD_FIELDS for card in cards)
    fence = next(card for card in cards if card["id"] == "d-fence")
    assert (fence["contact_name"], fence["contact_company"], fence["assigned_to_name"]) == (
        "Jason Lee",
        "Acme Roofing",
        "Rep",
    )
    assert fence["project_id"] is None


async def test_each_role_keeps_its_scope(client, async_session_maker):
    """AC3: with no condition admin sees every deal, the manager their own and
    their team's (including a deactivated member), the rep only their own."""
    await _seed(async_session_maker)
    assert await _ids(client, ADMIN) == ADMIN_ALL
    assert await _ids(client, BOSS) == BOSS_ALL
    assert await _ids(client, REP) == REP_ALL


# --- search ---


async def test_search_matches_title_contact_name_or_company_ignoring_case(
    client, async_session_maker
):
    """AC2: a deal matches when its title, its customer's name or company
    contains the text, in any case."""
    await _seed(async_session_maker)
    assert await _ids(client, ADMIN, search="ROOF") == {"d-roof", "d-other", "d-fence"}
    assert await _ids(client, ADMIN, search="fence") == {"d-fence"}
    assert await _ids(client, ADMIN, search="jason") == {"d-fence"}
    assert await _ids(client, ADMIN, search="aCmE") == {"d-fence"}
    assert await _ids(client, ADMIN, search="theirs") == {"d-other", "d-ghost"}
    assert await _ids(client, ADMIN, search="nobody here") == set()


async def test_search_takes_percent_underscore_and_slash_literally(client, async_session_maker):
    """AC2 and design example 9: %, _ and / are matched as themselves, not as
    wildcards or an escape character."""
    await _seed(async_session_maker)
    assert await _ids(client, ADMIN, search="50%") == {"d-roof"}
    assert await _ids(client, ADMIN, search="%") == {"d-roof"}
    assert await _ids(client, ADMIN, search="a_b") == {"d-ab"}
    assert await _ids(client, ADMIN, search="_") == {"d-ab"}
    assert await _ids(client, ADMIN, search="path/to") == {"d-path"}
    assert await _ids(client, ADMIN, search="/") == {"d-path"}


async def test_search_does_not_look_at_phone_or_email(client, async_session_maker):
    """AC2 and section 7: the customer's phone and email are not searched."""
    await _seed(async_session_maker)
    assert await _ids(client, ADMIN, search="60199999999") == set()
    assert await _ids(client, ADMIN, search="9999") == set()
    assert await _ids(client, ADMIN, search="jason@sample.com") == set()
    assert await _ids(client, ADMIN, search="sample") == set()


async def test_blank_search_is_no_search_and_edges_are_trimmed(client, async_session_maker):
    """AC1: an empty or all-blank search is the same as none; the text is
    trimmed before matching."""
    await _seed(async_session_maker)
    plain = await _data(client, ADMIN)
    assert await _data(client, ADMIN, search="") == plain
    assert await _data(client, ADMIN, search="   ") == plain
    assert await _ids(client, ADMIN, search="  fence  ") == {"d-fence"}


async def test_search_never_widens_the_role_scope(client, async_session_maker):
    """AC3: search only narrows what the role already sees."""
    await _seed(async_session_maker)
    assert await _ids(client, REP, search="roof") == {"d-roof", "d-fence"}
    assert await _ids(client, BOSS, search="roof") == {"d-roof", "d-fence"}
    assert await _ids(client, REP, search="theirs") == set()


# --- owner, source, priority ---


async def test_owner_filter(client, async_session_maker):
    """AC3: owner keeps that person's deals; for admin, none is the deals with
    no owner."""
    await _seed(async_session_maker)
    assert await _ids(client, ADMIN, owner="u-rep") == REP_ALL
    assert await _ids(client, ADMIN, owner="u-missing") == {"d-ghost"}
    assert await _ids(client, ADMIN, owner="none") == {"d-unowned"}
    assert await _ids(client, BOSS, owner="u-gone") == {"d-ab", "d-axb"}
    assert await _ids(client, REP, owner="u-rep") == REP_ALL


async def test_owner_outside_scope_is_empty_like_an_unknown_id(client, async_session_maker):
    """AC3 and design example 11: for a rep or a manager, an owner outside
    their scope answers exactly like an id that does not exist: no deals; a
    manager's none is empty too, unowned deals being outside their scope."""
    await _seed(async_session_maker)
    for user, outside in ((REP, "u-other"), (REP, "u-boss"), (BOSS, "u-other")):
        out_of_scope = await _data(client, user, owner=outside)
        unknown = await _data(client, user, owner="u-nobody")
        assert out_of_scope == unknown
        assert [(s["count"], s["total_value"], s["deals"]) for s in unknown["stages"]] == [
            (0, 0.0, [])
        ] * 5
    assert await _ids(client, BOSS, owner="none") == set()
    assert await _ids(client, REP, owner="none") == set()


async def test_source_filter(client, async_session_maker):
    """AC3: source keeps one source; none is the deals with no source."""
    await _seed(async_session_maker)
    assert await _ids(client, ADMIN, source="saas") == {"d-ab", "d-axb", "d-path", "d-pathto"}
    assert await _ids(client, ADMIN, source="retail") == {"d-fence", "d-500"}
    assert await _ids(client, ADMIN, source="none") == {"d-roof", "d-unowned"}
    assert await _ids(client, ADMIN, source="hotel") == set()
    assert await _ids(client, REP, source="none") == {"d-roof"}


async def test_priority_filter(client, async_session_maker):
    """AC1: priority keeps one of high, mid and low."""
    await _seed(async_session_maker)
    assert await _ids(client, ADMIN, priority="high") == {"d-fence", "d-other", "d-unowned"}
    assert await _ids(client, ADMIN, priority="mid") == {"d-roof", "d-500", "d-path", "d-pathto"}
    assert await _ids(client, ADMIN, priority="low") == {"d-ab", "d-axb", "d-ghost"}


async def test_conditions_together_must_all_hold(client, async_session_maker):
    """AC1: several conditions at once keep only the deals matching every one."""
    await _seed(async_session_maker)
    assert await _ids(client, ADMIN, search="plan") == {"d-500", "d-ab", "d-axb"}
    assert await _ids(client, ADMIN, search="plan", owner="u-rep") == {"d-500"}
    assert await _ids(client, ADMIN, search="plan", source="saas") == {"d-ab", "d-axb"}
    assert await _ids(client, ADMIN, search="plan", priority="mid") == {"d-500"}
    assert await _ids(
        client, ADMIN, search="plan", owner="u-rep", source="retail", priority="mid", limit=200
    ) == {"d-500"}
    assert (
        await _ids(client, ADMIN, search="plan", owner="u-rep", source="retail", priority="low")
        == set()
    )
    assert await _ids(client, BOSS, owner="u-gone", search="a_b", source="saas") == {"d-ab"}


async def test_count_and_total_follow_the_conditions(client, async_session_maker):
    """AC4: each column's count and total_value cover only matching deals."""
    await _seed(async_session_maker)
    data = await _data(client, ADMIN, source="saas")
    assert [(s["count"], s["total_value"]) for s in data["stages"]] == [
        (2, 390.0),
        (0, 0.0),
        (2, 190.0),
        (0, 0.0),
        (0, 0.0),
    ]


# --- Invalid values ---


async def test_invalid_values_are_422(client, async_session_maker):
    """AC1: limit 99 or 501, a 101-character search, an unknown source or
    priority and an owner over 36 characters are refused by the framework."""
    await _seed(async_session_maker)
    for params in (
        {"limit": 99},
        {"limit": 501},
        {"limit": "abc"},
        {"search": "x" * 101},
        {"source": "casino"},
        {"source": "None"},
        {"priority": "urgent"},
        {"priority": "HIGH"},
        {"owner": "u" * 37},
    ):
        assert (await _get(client, ADMIN, **params)).status_code == 422, params


async def test_empty_strings_other_than_search_are_422(client, async_session_maker):
    """AC1: an empty owner, source, priority or limit is refused, unlike search."""
    await _seed(async_session_maker)
    for name in ("owner", "source", "priority", "limit"):
        assert (await _get(client, ADMIN, **{name: ""})).status_code == 422, name
    assert (await _get(client, ADMIN, search="")).status_code == 200


async def test_values_at_the_bounds_are_accepted(client, async_session_maker):
    """AC1: limit 100 and 500, a 100-character search and a 36-character owner
    are valid."""
    await _seed(async_session_maker)
    for params in (
        {"limit": 100},
        {"limit": 500},
        {"search": "x" * 100},
        {"owner": "u" * 36},
        {"owner": "u"},
    ):
        assert (await _get(client, ADMIN, **params)).status_code == 200, params


# --- limit, count and order in a long column ---


async def _seed_long_column(session_maker) -> list[tuple[Decimal, str]]:
    """120 lead deals for REP with many equal amounts, inserted in reverse id
    order so that the database's natural order is not the expected one."""
    await seed_people(session_maker)
    rows = [
        (Decimal((i % 3) * 100 + 100), f"d-{i:03d}", "high" if i % 2 else "low") for i in range(120)
    ]
    async with session_maker() as session:
        session.add_all(
            [
                _deal(deal_id, "c-mine", f"Deal {deal_id}", "lead", amount, priority, None, "u-rep")
                for amount, deal_id, priority in reversed(rows)
            ]
        )
        await session.commit()
    return rows


async def test_long_column_counts_the_whole_column_and_limit_returns_more(
    client, async_session_maker
):
    """AC4 and design examples 5 and 6: with 120 deals, 100 cards come back by
    default but count and total_value are the whole column; limit=200 returns
    all 120 with the same count and total."""
    rows = await _seed_long_column(async_session_maker)
    total = float(sum(amount for amount, _, _ in rows))

    lead = (await _data(client, REP))["stages"][0]
    assert (lead["count"], lead["total_value"], len(lead["deals"])) == (120, total, 100)

    lead = (await _data(client, REP, limit=200))["stages"][0]
    assert (lead["count"], lead["total_value"], len(lead["deals"])) == (120, total, 120)


async def test_long_column_orders_by_amount_then_id(client, async_session_maker):
    """AC4: cards run from the highest amount down, equal amounts by id, so the
    first 100 are the same on every call."""
    rows = await _seed_long_column(async_session_maker)
    expected = [deal_id for _, deal_id in sorted((-amount, deal_id) for amount, deal_id, _ in rows)]

    first = [d["id"] for d in (await _data(client, REP))["stages"][0]["deals"]]
    again = [d["id"] for d in (await _data(client, REP))["stages"][0]["deals"]]
    more = [d["id"] for d in (await _data(client, REP, limit=500))["stages"][0]["deals"]]
    assert first == again == expected[:100]
    assert more == expected


async def test_filtered_count_is_not_cut_by_limit(client, async_session_maker):
    """AC4: under a condition, count and total_value cover every matching deal
    while the cards stop at limit."""
    rows = await _seed_long_column(async_session_maker)
    low = [(amount, deal_id) for amount, deal_id, priority in rows if priority == "low"]

    lead = (await _data(client, REP, priority="low"))["stages"][0]
    assert (lead["count"], lead["total_value"]) == (60, float(sum(a for a, _ in low)))
    assert [d["id"] for d in lead["deals"]] == [
        deal_id for _, deal_id in sorted((-a, deal_id) for a, deal_id in low)
    ]


# --- owners ---


async def test_owners_per_role_with_deactivated_and_without_unknown(client, async_session_maker):
    """AC5: owners are the people owning deals in the caller's scope, one entry
    each with id, name and is_active, by name; a deactivated owner is in, the
    unowned deal and the owner with no user row are not."""
    await _seed(async_session_maker)

    assert (await _data(client, ADMIN))["owners"] == [
        {"id": "u-boss", "name": "Boss", "is_active": True},
        {"id": "u-gone", "name": "Gone", "is_active": False},
        {"id": "u-other", "name": "Other", "is_active": True},
        {"id": "u-rep", "name": "Rep", "is_active": True},
    ]
    assert (await _data(client, BOSS))["owners"] == [
        {"id": "u-boss", "name": "Boss", "is_active": True},
        {"id": "u-gone", "name": "Gone", "is_active": False},
        {"id": "u-rep", "name": "Rep", "is_active": True},
    ]
    assert (await _data(client, REP))["owners"] == [
        {"id": "u-rep", "name": "Rep", "is_active": True}
    ]


async def test_owners_ignore_every_condition(client, async_session_maker):
    """AC5: search, owner, source, priority and limit leave owners as they are,
    even when no card matches."""
    await _seed(async_session_maker)
    for user in (ADMIN, BOSS, REP):
        plain = (await _data(client, user))["owners"]
        for params in (
            {"search": "nobody here"},
            {"owner": "u-nobody"},
            {"owner": "none"},
            {"source": "hotel"},
            {"priority": "low"},
            {"limit": 500},
            {"search": "plan", "owner": "u-rep", "source": "retail", "priority": "mid"},
        ):
            assert (await _data(client, user, **params))["owners"] == plain, (user.id, params)


async def test_owners_sort_equal_names_by_id_and_skip_hidden_deals(client, async_session_maker):
    """AC5: equal names are ordered by id; someone whose only deals are on an
    archived or deleted customer, or are deleted, is not an owner."""
    await _seed(async_session_maker)
    now = datetime.utcnow()
    async with async_session_maker() as session:
        session.add_all(
            [
                User(id="u-a-rep", name="Rep", email="rep2@example.com", password_hash="x"),
                User(id="u-hidden", name="Hidden", email="hidden@example.com", password_hash="x"),
                _deal("d-rep2", "c-mine", "Second rep", "lead", "10", "mid", None, "u-a-rep"),
                _deal("d-h1", "c-archived", "H", "lead", "10", "mid", None, "u-hidden"),
                _deal("d-h2", "c-deleted", "H", "lead", "10", "mid", None, "u-hidden"),
                _deal("d-h3", "c-mine", "H", "lead", "10", "mid", None, "u-hidden", deleted_at=now),
            ]
        )
        await session.commit()

    assert [o["id"] for o in (await _data(client, ADMIN))["owners"]] == [
        "u-boss",
        "u-gone",
        "u-other",
        "u-a-rep",
        "u-rep",
    ]
