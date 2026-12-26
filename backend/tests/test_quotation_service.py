"""CRM-TASK-148: quotation drafts, business rules.

docs/quotation.md 4.1, 4.2, 4.4 and section 11; the draft parts of examples
1 to 3, 5, 7, 10, 12 and 13. The business functions are called directly; a
session is committed after a refusal as `get_db` does, so a check placed after
a write would show up here. AC numbers follow the task's acceptance criteria:
AC1 calculation, AC2 request models, AC3 `visible_deal`, AC4 returned fields
and the address, AC5 conditional writes.
"""

import json
import logging
from datetime import date, datetime, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import delete, func, select, text

from app.models.activity import Activity
from app.models.contact import Contact
from app.models.deal import Deal
from app.models.quotation import Quotation
from app.models.setting import Setting
from app.schemas.quotation import QuotationCreate, QuotationUpdate
from app.services import access_service, project_service, quotation_service
from app.services.quotation_service import QuotationError, malaysia_today
from tests._people import ADMIN, BOSS, OTHER, REP, seed_people

DEAL_ID = "d-roof"
CONTACT_ID = "c-jason"
TITLE = "仓库屋顶翻新"
ADDRESS = "18 Jalan Kilang, Shah Alam"
COMPANY = "Lee Roofing Sdn Bhd"
TERMS = "50% deposit.\nBalance on completion."
EXAMPLE_2_ITEMS = [
    {"description": "Roof sheet", "quantity": "420.00", "unit": "m2", "unit_price": "18.50"},
    {"description": "Labour", "quantity": "420", "unit": "m2", "unit_price": 62},
    {"description": "Gutter", "quantity": 36, "unit": "m", "unit_price": "85.00"},
]
DICT_KEYS = {
    "id",
    "number",
    "deal_id",
    "status",
    "expired",
    "version",
    "customer_name",
    "customer_company",
    "customer_address",
    "items",
    "subtotal",
    "discount",
    "tax_rate",
    "tax_amount",
    "total",
    "terms",
    "validity_days",
    "issue_date",
    "valid_until",
    "seller",
    "issued_at",
    "created_at",
    "updated_at",
    "deal",
}
DEAL_DICT = {
    "id": DEAL_ID,
    "title": TITLE,
    "status": "negotiating",
    "contact_name": "Jason Lee",
    "amount": "48000.00",
}


async def _seed(
    session_maker,
    *,
    title=TITLE,
    address=ADDRESS,
    company=COMPANY,
    deal_owner="u-rep",
    contact_owner="u-rep",
    profile=True,
) -> None:
    await seed_people(session_maker)
    async with session_maker() as session:
        session.add(
            Contact(
                id=CONTACT_ID,
                name="Jason Lee",
                company=company,
                address=address,
                assigned_to=contact_owner,
            )
        )
        session.add(
            Deal(
                id=DEAL_ID,
                contact_id=CONTACT_ID,
                title=title,
                status="negotiating",
                amount=Decimal("48000.00"),
                assigned_to=deal_owner,
            )
        )
        if profile:
            session.add(
                Setting(
                    key="company_profile",
                    value={"name": "Acuven", "default_tax_rate": "8.00", "default_terms": TERMS},
                )
            )
        await session.commit()


def _create_body(**overrides) -> QuotationCreate:
    return QuotationCreate.model_validate(
        {
            "deal_id": DEAL_ID,
            "customer_name": "Jason Lee",
            "customer_company": COMPANY,
            "customer_address": ADDRESS,
            "items": EXAMPLE_2_ITEMS,
            "discount": "870.00",
            "tax_rate": "8",
            "terms": TERMS,
            **overrides,
        }
    )


def _update_body(version, **overrides) -> QuotationUpdate:
    return QuotationUpdate.model_validate(
        {
            "version": version,
            "customer_name": "Jason Lee",
            "items": [{"description": "Roof sheet", "quantity": "2", "unit_price": "100.00"}],
            **overrides,
        }
    )


async def _run(session_maker, fn, *args):
    async with session_maker() as session:
        result = await fn(session, *args)
        await session.commit()
    return result


async def _code(session_maker, fn, *args) -> str:
    """The error code raised; the session is committed afterwards all the same."""
    async with session_maker() as session:
        with pytest.raises(QuotationError) as raised:
            await fn(session, *args)
        await session.commit()
    return raised.value.code


async def _create(session_maker, user=REP, **overrides) -> dict:
    return await _run(
        session_maker, quotation_service.create_quotation, user, _create_body(**overrides)
    )


async def _rows(session_maker) -> list[dict]:
    async with session_maker() as session:
        result = await session.execute(select(Quotation).order_by(Quotation.id))
        return [
            {c.name: getattr(q, c.name) for c in Quotation.__table__.columns}
            for q in result.scalars().all()
        ]


async def _deal_columns(session_maker) -> dict:
    async with session_maker() as session:
        deal = await session.get(Deal, DEAL_ID)
        return {column.name: getattr(deal, column.name) for column in Deal.__table__.columns}


async def _activity_count(session_maker) -> int:
    async with session_maker() as session:
        return (await session.execute(select(func.count()).select_from(Activity))).scalar()


async def _set_deleted(session_maker, model, record_id) -> None:
    async with session_maker() as session:
        (await session.get(model, record_id)).deleted_at = datetime.utcnow()
        await session.commit()


async def _add_issued(session_maker, valid_until=None, **overrides) -> int:
    """An issued row written directly, as issuing is a later task."""
    today = malaysia_today()
    columns = {"deal_id": DEAL_ID, **overrides}
    async with session_maker() as session:
        row = Quotation(
            status="issued",
            version=2,
            customer_name="Jason Lee",
            customer_company=COMPANY,
            customer_address=ADDRESS,
            items=[
                {
                    "description": "Roof sheet",
                    "quantity": "1.00",
                    "unit": "",
                    "unit_price": "100.00",
                    "amount": "100.00",
                }
            ],
            subtotal=Decimal("100.00"),
            discount=Decimal("0.00"),
            tax_rate=Decimal("8.00"),
            tax_amount=Decimal("8.00"),
            total=Decimal("108.00"),
            terms="",
            validity_days=30,
            issue_date=today,
            valid_until=valid_until or today + timedelta(days=30),
            seller={"name": "Acuven", "address": "", "phone": "", "email": "", "sst_no": ""},
            created_by="u-rep",
            issued_by="u-rep",
            issued_at=datetime.utcnow(),
            **columns,
        )
        session.add(row)
        await session.commit()
        return row.id


# --- Prefill (4.2, section 11 item 4) ---


async def test_example_1_prefill_brings_the_customer_title_and_default_rate(async_session_maker):
    """AC4: customer three fields, first line from the deal title with quantity
    1.00 and empty unit and price, the company's 8% and terms, 30 days, the deal."""
    await _seed(async_session_maker)

    prefill = await _run(async_session_maker, quotation_service.get_prefill, REP, DEAL_ID)

    assert prefill == {
        "deal": DEAL_DICT,
        "customer_name": "Jason Lee",
        "customer_company": COMPANY,
        "customer_address": ADDRESS,
        "items": [{"description": TITLE, "quantity": "1.00", "unit": "", "unit_price": ""}],
        "discount": "0.00",
        "tax_rate": "8.00",
        "terms": TERMS,
        "validity_days": 30,
    }


async def test_prefill_without_title_company_address_or_profile_gives_empty_strings(
    async_session_maker,
):
    """AC4: missing values are empty strings, not null; no profile gives 0.00 and no terms."""
    await _seed(async_session_maker, title=None, company=None, address=None, profile=False)

    prefill = await _run(async_session_maker, quotation_service.get_prefill, REP, DEAL_ID)

    assert prefill["customer_company"] == ""
    assert prefill["customer_address"] == ""
    assert prefill["items"][0]["description"] == ""
    assert (prefill["tax_rate"], prefill["terms"]) == ("0.00", "")
    assert prefill["deal"]["title"] is None


async def test_example_13_long_address_is_one_line_of_300_and_saves(async_session_maker):
    """AC4 and AC2: a 420-character address with newlines becomes one line, the
    first 300 characters, and the prefilled form saves as it is."""
    long_address = "a" * 200 + "\r\n\n" + "b" * 217
    assert len(long_address) == 420
    await _seed(async_session_maker, address=long_address, title="x" * 150 + "\n" + "y" * 200)

    prefill = await _run(async_session_maker, quotation_service.get_prefill, REP, DEAL_ID)
    assert prefill["customer_address"] == "a" * 200 + " " + "b" * 99
    assert len(prefill["items"][0]["description"]) == 300
    assert "\n" not in prefill["items"][0]["description"]

    body = {k: v for k, v in prefill.items() if k != "deal"}
    body["items"] = [{**prefill["items"][0], "unit_price": "1.00"}]
    created = await _run(
        async_session_maker,
        quotation_service.create_quotation,
        REP,
        QuotationCreate.model_validate({**body, "deal_id": DEAL_ID}),
    )
    assert created["customer_address"] == prefill["customer_address"]


async def test_example_10_reassigned_customer_gives_no_address(async_session_maker):
    """AC4: the deal is the rep's, the customer someone else's: name and company
    come, the address is empty; the manager gets none either, an admin gets it."""
    await _seed(async_session_maker, contact_owner="u-other")

    for user in (REP, BOSS):
        prefill = await _run(async_session_maker, quotation_service.get_prefill, user, DEAL_ID)
        assert prefill["customer_address"] == ""
        assert (prefill["customer_name"], prefill["customer_company"]) == ("Jason Lee", COMPANY)

    admin = await _run(async_session_maker, quotation_service.get_prefill, ADMIN, DEAL_ID)
    assert admin["customer_address"] == ADDRESS


# --- Create (4.1, 4.2, section 11 items 1 and 5) ---


async def test_example_2_create_computes_and_stores_every_number(async_session_maker):
    """AC1, AC4 and AC5: example 2 saved: lines 7,770.00, 26,040.00, 3,060.00,
    subtotal 36,870.00, tax 2,880.00, total 38,880.00; the stored columns match;
    the return has exactly the fields of section 11 item 1; deal unchanged, no
    activity."""
    await _seed(async_session_maker)
    deal_before = await _deal_columns(async_session_maker)

    result = await _create(async_session_maker)

    assert set(result) == DICT_KEYS
    assert [i["amount"] for i in result["items"]] == ["7770.00", "26040.00", "3060.00"]
    assert (result["subtotal"], result["discount"], result["tax_amount"], result["total"]) == (
        "36870.00",
        "870.00",
        "2880.00",
        "38880.00",
    )
    assert result["tax_rate"] == "8.00"
    assert (result["status"], result["version"], result["number"], result["expired"]) == (
        "draft",
        1,
        None,
        False,
    )
    assert (result["issue_date"], result["valid_until"], result["seller"]) == (None, None, None)
    assert result["issued_at"] is None
    assert result["deal"] == DEAL_DICT
    assert result["items"][1] == {
        "description": "Labour",
        "quantity": "420.00",
        "unit": "m2",
        "unit_price": "62.00",
        "amount": "26040.00",
    }

    (row,) = await _rows(async_session_maker)
    assert row["id"] == result["id"]
    assert (row["subtotal"], row["discount"], row["tax_amount"], row["total"]) == (
        Decimal("36870.00"),
        Decimal("870.00"),
        Decimal("2880.00"),
        Decimal("38880.00"),
    )
    assert row["tax_rate"] == Decimal("8.00")
    assert row["items"] == result["items"]
    assert (row["created_by"], row["issued_by"], row["validity_days"]) == ("u-rep", None, 30)
    assert (row["terms"], row["customer_address"]) == (TERMS, ADDRESS)
    assert await _deal_columns(async_session_maker) == deal_before
    assert await _activity_count(async_session_maker) == 0


async def test_example_3_create_rounds_each_step(async_session_maker):
    """AC1: example 3 saved: line 0.17, tax 0.01, total 0.18."""
    await _seed(async_session_maker)

    result = await _create(
        async_session_maker,
        items=[{"description": "Bolt", "quantity": "0.33", "unit_price": "0.50"}],
        discount="0",
        tax_rate="6",
    )

    assert result["items"][0]["amount"] == "0.17"
    assert (result["subtotal"], result["tax_amount"], result["total"]) == ("0.17", "0.01", "0.18")
    (row,) = await _rows(async_session_maker)
    assert (row["subtotal"], row["tax_amount"], row["total"]) == (
        Decimal("0.17"),
        Decimal("0.01"),
        Decimal("0.18"),
    )


async def test_json_column_numbers_are_two_decimal_strings(async_session_maker):
    """AC4: quantity, unit price and amount in the stored JSON are strings,
    including for numbers sent as JSON numbers; read raw from the table."""
    await _seed(async_session_maker)
    await _create(async_session_maker)

    async with async_session_maker() as session:
        raw = (await session.execute(text("SELECT items FROM quotations"))).scalar_one()
    items = json.loads(raw) if isinstance(raw, str) else raw
    for item in items:
        for key in ("quantity", "unit_price", "amount"):
            assert isinstance(item[key], str)
    assert [(i["quantity"], i["unit_price"]) for i in items] == [
        ("420.00", "18.50"),
        ("420.00", "62.00"),
        ("36.00", "85.00"),
    ]


async def test_totals_sent_by_the_page_are_not_read(async_session_maker):
    """AC1 and AC2: a subtotal, total and line amount in the body change nothing."""
    await _seed(async_session_maker)
    body = _create_body(
        subtotal="1.00",
        total="1.00",
        tax_amount="1.00",
        items=[{**EXAMPLE_2_ITEMS[0], "amount": "1.00"}],
        discount="0",
    )

    result = await _run(async_session_maker, quotation_service.create_quotation, REP, body)

    assert result["items"][0]["amount"] == "7770.00"
    assert (result["subtotal"], result["total"]) == ("7770.00", "8391.60")


async def test_example_12_discount_over_subtotal_stores_nothing(async_session_maker):
    """AC2 and AC5: example 12, the request model refuses it, so nothing is created."""
    await _seed(async_session_maker)
    with pytest.raises(ValueError):
        _create_body(discount="36870.01")
    assert await _rows(async_session_maker) == []


async def test_customer_details_are_not_logged(async_session_maker, caplog):
    """AC5: creating, reading, replacing and deleting write no customer detail
    to the application's log (the database drivers' own debug output aside)."""
    await _seed(async_session_maker)
    with caplog.at_level(logging.DEBUG):
        created = await _create(async_session_maker)
        await _run(async_session_maker, quotation_service.get_quotation, REP, created["id"])
        await _run(
            async_session_maker,
            quotation_service.update_quotation,
            REP,
            created["id"],
            _update_body(1, customer_address=ADDRESS),
        )
        await _run(async_session_maker, quotation_service.delete_quotation, REP, created["id"])
    logged = " ".join(
        record.getMessage()
        for record in caplog.records
        if not record.name.startswith(("aiosqlite", "sqlalchemy"))
    )
    for secret in ("Jason Lee", ADDRESS, COMPANY):
        assert secret not in logged


# --- List and one (section 11 items 1 to 3) ---


async def test_list_is_newest_first_with_the_row_fields(async_session_maker):
    """AC4: {deal, quotations}, by id descending, each row only id, number,
    status, expired, issue_date, valid_until and total."""
    await _seed(async_session_maker)
    first = await _create(async_session_maker)
    issued_id = await _add_issued(async_session_maker)
    last = await _create(async_session_maker, discount="0")

    listed = await _run(async_session_maker, quotation_service.list_quotations, REP, DEAL_ID)

    assert listed["deal"] == DEAL_DICT
    assert [q["id"] for q in listed["quotations"]] == [last["id"], issued_id, first["id"]]
    for row in listed["quotations"]:
        assert set(row) == {
            "id",
            "number",
            "status",
            "expired",
            "issue_date",
            "valid_until",
            "total",
        }
    issued = listed["quotations"][1]
    assert issued["number"] == f"CQ-{issued_id:05d}"
    assert (issued["status"], issued["total"], issued["expired"]) == ("issued", "108.00", False)
    assert issued["issue_date"] == malaysia_today().isoformat()
    assert listed["quotations"][0] == {
        "id": last["id"],
        "number": None,
        "status": "draft",
        "expired": False,
        "issue_date": None,
        "valid_until": None,
        "total": "39819.60",
    }


async def test_list_is_only_this_deals(async_session_maker):
    """AC4: another deal's quotations are not listed; a deal without any lists none."""
    await _seed(async_session_maker)
    async with async_session_maker() as session:
        session.add(Deal(id="d-other", contact_id=CONTACT_ID, status="lead", assigned_to="u-rep"))
        await session.commit()
    await _create(async_session_maker)

    listed = await _run(async_session_maker, quotation_service.list_quotations, REP, "d-other")
    assert listed["quotations"] == []


async def test_expired_only_for_issued_past_their_last_day(async_session_maker):
    """AC4 (section 11 item 3): issued and valid_until before Malaysia's today
    is expired; on the day itself it is not."""
    await _seed(async_session_maker)
    today = malaysia_today()
    past = await _add_issued(async_session_maker, valid_until=today - timedelta(days=1))
    on_the_day = await _add_issued(async_session_maker, valid_until=today)

    listed = await _run(async_session_maker, quotation_service.list_quotations, REP, DEAL_ID)
    expired = {q["id"]: q["expired"] for q in listed["quotations"]}
    assert expired == {past: True, on_the_day: False}
    one = await _run(async_session_maker, quotation_service.get_quotation, REP, past)
    assert one["expired"] is True


async def test_get_returns_the_whole_quotation_without_who(async_session_maker):
    """AC4: one quotation has the section 11 item 1 fields and the deal; no
    created_by or issued_by; an issued one carries its number, dates and seller."""
    await _seed(async_session_maker)
    created = await _create(async_session_maker)
    issued_id = await _add_issued(async_session_maker)

    draft = await _run(async_session_maker, quotation_service.get_quotation, REP, created["id"])
    assert draft == created

    issued = await _run(async_session_maker, quotation_service.get_quotation, REP, issued_id)
    assert set(issued) == DICT_KEYS
    assert issued["number"] == f"CQ-{issued_id:05d}"
    assert issued["seller"]["name"] == "Acuven"
    assert issued["valid_until"] == (malaysia_today() + timedelta(days=30)).isoformat()
    assert issued["issued_at"] is not None


def test_number_has_at_least_five_digits():
    """AC4: CQ- and the id padded to five digits; longer ids are not cut."""
    assert quotation_service.quotation_number(Quotation(id=12, status="issued")) == "CQ-00012"
    assert quotation_service.quotation_number(Quotation(id=123456, status="issued")) == "CQ-123456"
    assert quotation_service.quotation_number(Quotation(id=12, status="draft")) is None


# --- Replace and delete (4.4) ---


async def test_update_replaces_the_draft_and_bumps_the_version(async_session_maker):
    """AC1, AC4 and AC5: the whole draft is replaced, the version goes 1 -> 2,
    the return is read again (new updated_at), stored columns match the
    computed ones; deal unchanged, no activity."""
    await _seed(async_session_maker)
    created = await _create(async_session_maker)
    async with async_session_maker() as session:
        (await session.get(Quotation, created["id"])).updated_at = datetime(2026, 1, 1)
        await session.commit()
    deal_before = await _deal_columns(async_session_maker)

    result = await _run(
        async_session_maker,
        quotation_service.update_quotation,
        REP,
        created["id"],
        _update_body(1, tax_rate="6", validity_days=14),
    )

    assert set(result) == DICT_KEYS
    assert (result["version"], result["status"]) == (2, "draft")
    assert result["updated_at"] != datetime(2026, 1, 1).isoformat()
    assert result["created_at"] == created["created_at"]
    assert result["items"] == [
        {
            "description": "Roof sheet",
            "quantity": "2.00",
            "unit": "",
            "unit_price": "100.00",
            "amount": "200.00",
        }
    ]
    assert (result["subtotal"], result["tax_amount"], result["total"]) == (
        "200.00",
        "12.00",
        "212.00",
    )
    assert (result["customer_company"], result["customer_address"], result["terms"]) == (
        "",
        "",
        "",
    )
    assert result["validity_days"] == 14

    (row,) = await _rows(async_session_maker)
    assert row["version"] == 2
    assert (row["subtotal"], row["discount"], row["tax_rate"], row["tax_amount"], row["total"]) == (
        Decimal("200.00"),
        Decimal("0.00"),
        Decimal("6.00"),
        Decimal("12.00"),
        Decimal("212.00"),
    )
    assert row["items"] == result["items"]
    assert await _deal_columns(async_session_maker) == deal_before
    assert await _activity_count(async_session_maker) == 0


async def test_example_7_stale_version_is_refused_and_writes_nothing(async_session_maker):
    """AC5: example 7, A saves on version 1; B, still on version 1, is refused
    with QUOTATION_CHANGED and A's content stays."""
    await _seed(async_session_maker)
    created = await _create(async_session_maker)
    await _run(
        async_session_maker,
        quotation_service.update_quotation,
        REP,
        created["id"],
        _update_body(1),
    )
    after_a = await _rows(async_session_maker)

    code = await _code(
        async_session_maker,
        quotation_service.update_quotation,
        BOSS,
        created["id"],
        _update_body(1, items=[{"description": "Other", "quantity": "1", "unit_price": "1"}]),
    )

    assert code == "QUOTATION_CHANGED"
    assert await _rows(async_session_maker) == after_a
    assert after_a[0]["version"] == 2


async def test_example_5_issued_row_cannot_be_changed_or_deleted(async_session_maker):
    """AC5: example 5, an issued row is refused with QUOTATION_CHANGED for
    replacing (with its own version) and deleting; it is unchanged."""
    await _seed(async_session_maker)
    issued_id = await _add_issued(async_session_maker)
    before = await _rows(async_session_maker)

    assert (
        await _code(
            async_session_maker,
            quotation_service.update_quotation,
            REP,
            issued_id,
            _update_body(2),
        )
        == "QUOTATION_CHANGED"
    )
    assert (
        await _code(async_session_maker, quotation_service.delete_quotation, REP, issued_id)
        == "QUOTATION_CHANGED"
    )
    assert await _rows(async_session_maker) == before


async def test_delete_removes_a_draft_whatever_its_version(async_session_maker):
    """AC5: deleting does not look at the version; the row is gone, the others
    stay; afterwards the quotation is NOT_FOUND."""
    await _seed(async_session_maker)
    keep = await _create(async_session_maker)
    gone = await _create(async_session_maker)
    await _run(
        async_session_maker, quotation_service.update_quotation, REP, gone["id"], _update_body(1)
    )

    result = await _run(async_session_maker, quotation_service.delete_quotation, REP, gone["id"])

    assert result is None
    assert [r["id"] for r in await _rows(async_session_maker)] == [keep["id"]]
    assert (
        await _code(async_session_maker, quotation_service.get_quotation, REP, gone["id"])
        == "NOT_FOUND"
    )
    assert (
        await _code(async_session_maker, quotation_service.delete_quotation, REP, gone["id"])
        == "NOT_FOUND"
    )
    assert await _activity_count(async_session_maker) == 0


async def test_draft_deleted_between_the_check_and_the_statement_is_changed(
    async_session_maker, monkeypatch
):
    """AC5 (section 11 item 7): when the row goes after the visibility check,
    replacing and deleting are QUOTATION_CHANGED, not NOT_FOUND."""
    await _seed(async_session_maker)
    created = await _create(async_session_maker)
    real_check = quotation_service._visible_quotation_deal

    async def check_then_delete(db, user, quotation_id):
        found = await real_check(db, user, quotation_id)
        # Stands in for another request deleting it right after the check.
        await db.execute(delete(Quotation).where(Quotation.id == quotation_id))
        return found

    monkeypatch.setattr(quotation_service, "_visible_quotation_deal", check_then_delete)
    assert (
        await _code(
            async_session_maker,
            quotation_service.update_quotation,
            REP,
            created["id"],
            _update_body(1),
        )
        == "QUOTATION_CHANGED"
    )
    assert await _rows(async_session_maker) == []


# --- Who may (4.2) ---


@pytest.mark.parametrize("user", [REP, BOSS, ADMIN])
async def test_owner_manager_and_admin_may_do_everything(async_session_maker, user):
    """AC3: the deal's owner, the owner's manager and an admin prefill, list,
    create, read, replace and delete."""
    await _seed(async_session_maker)

    await _run(async_session_maker, quotation_service.get_prefill, user, DEAL_ID)
    created = await _create(async_session_maker, user)
    assert (await _rows(async_session_maker))[0]["created_by"] == user.id
    listed = await _run(async_session_maker, quotation_service.list_quotations, user, DEAL_ID)
    assert [q["id"] for q in listed["quotations"]] == [created["id"]]
    await _run(async_session_maker, quotation_service.get_quotation, user, created["id"])
    updated = await _run(
        async_session_maker,
        quotation_service.update_quotation,
        user,
        created["id"],
        _update_body(1),
    )
    assert updated["version"] == 2
    await _run(async_session_maker, quotation_service.delete_quotation, user, created["id"])
    assert await _rows(async_session_maker) == []


async def _every_call_is_not_found(session_maker, user, deal_id, quotation_id) -> None:
    calls = [
        (quotation_service.get_prefill, user, deal_id),
        (quotation_service.list_quotations, user, deal_id),
        (quotation_service.create_quotation, user, _create_body(deal_id=deal_id)),
        (quotation_service.get_quotation, user, quotation_id),
        (quotation_service.update_quotation, user, quotation_id, _update_body(1)),
        (quotation_service.delete_quotation, user, quotation_id),
    ]
    for fn, *args in calls:
        assert await _code(session_maker, fn, *args) == "NOT_FOUND", fn.__name__


async def test_rep_who_cannot_see_the_deal_gets_not_found_and_writes_nothing(
    async_session_maker,
):
    """AC3 and AC5: another rep gets NOT_FOUND from all six functions; nothing
    is created, changed or deleted."""
    await _seed(async_session_maker)
    created = await _create(async_session_maker)
    before = await _rows(async_session_maker)

    await _every_call_is_not_found(async_session_maker, OTHER, DEAL_ID, created["id"])

    assert await _rows(async_session_maker) == before


@pytest.mark.parametrize("user", [REP, ADMIN])
@pytest.mark.parametrize("deleted", [Deal, Contact])
async def test_deleted_deal_or_customer_is_not_found_for_admin_too(
    async_session_maker, user, deleted
):
    """AC3 and AC5: with the deal or its customer deleted, every function is
    NOT_FOUND, an admin's too; the quotation stays in the table."""
    await _seed(async_session_maker)
    created = await _create(async_session_maker)
    before = await _rows(async_session_maker)
    await _set_deleted(async_session_maker, deleted, DEAL_ID if deleted is Deal else CONTACT_ID)

    await _every_call_is_not_found(async_session_maker, user, DEAL_ID, created["id"])

    assert await _rows(async_session_maker) == before


async def test_missing_deal_and_quotation_are_not_found_for_admin(async_session_maker):
    """AC3: a deal id or quotation id that does not exist is NOT_FOUND, for an admin too."""
    await _seed(async_session_maker)

    await _every_call_is_not_found(async_session_maker, ADMIN, "d-missing", 999)

    assert await _rows(async_session_maker) == []


async def test_quotation_of_a_deal_that_does_not_exist_is_not_found(async_session_maker):
    """AC3: a row whose deal_id points nowhere opens for nobody, admin included."""
    await _seed(async_session_maker)
    orphan_id = await _add_issued(async_session_maker, deal_id="d-gone")

    for user in (REP, ADMIN):
        assert (
            await _code(async_session_maker, quotation_service.get_quotation, user, orphan_id)
            == "NOT_FOUND"
        )


# --- visible_deal moved to access_service ---


async def test_visible_deal_lives_in_access_service(async_session_maker):
    """AC3: `visible_deal` is in access_service, project_service has no copy,
    and it returns the deal and customer, or None when hidden or deleted."""
    assert not hasattr(project_service, "_visible_deal")
    await _seed(async_session_maker)

    async with async_session_maker() as session:
        deal, contact = await access_service.visible_deal(session, REP, DEAL_ID)
        assert (deal.id, contact.id) == (DEAL_ID, CONTACT_ID)
        assert await access_service.visible_deal(session, OTHER, DEAL_ID) is None
        assert await access_service.visible_deal(session, ADMIN, "d-missing") is None
    await _set_deleted(async_session_maker, Contact, CONTACT_ID)
    async with async_session_maker() as session:
        assert await access_service.visible_deal(session, ADMIN, DEAL_ID) is None


def test_malaysia_today_is_utc_plus_8():
    """AC4: the Malaysian day is UTC+8, so it is today or tomorrow in UTC."""
    utc_today = datetime.utcnow().date()
    assert malaysia_today() in (utc_today, utc_today + timedelta(days=1))
    assert isinstance(malaysia_today(), date)
