"""CRM-TASK-149: issuing a quotation, the deal amount, and copying.

docs/quotation.md 4.4 and section 11; examples 4 to 9 and 11. The business
functions are called directly; a session is committed after a refusal as
`get_db` does, so a check placed after a write would show up here. AC numbers
follow the task's acceptance criteria: AC1 the order of issuing and nothing
written on a refusal, AC2 what issuing writes, AC3 the deal amount, AC4
copying, AC5 no activity.
"""

from datetime import date, datetime
from decimal import Decimal

import pytest
from sqlalchemy import delete, func, select

from app.models.activity import Activity
from app.models.contact import Contact
from app.models.deal import Deal
from app.models.quotation import Quotation
from app.models.setting import Setting
from app.schemas.quotation import QuotationCreate, QuotationIssue, QuotationUpdate
from app.services import quotation_service
from app.services.quotation_service import QuotationError
from tests._people import ADMIN, BOSS, OTHER, REP, seed_people

DEAL_ID = "d-roof"
CONTACT_ID = "c-jason"
ADDRESS = "18 Jalan Kilang, Shah Alam"
COMPANY = "Lee Roofing Sdn Bhd"
TERMS = "50% deposit.\nBalance on completion."
PROFILE = {
    "name": "Acuven Sdn Bhd",
    "address": "1 Jalan Ampang, Kuala Lumpur",
    "phone": "03-1234 5678",
    "email": "sales@acuven.example",
    "sst_no": "W10-1234-56789012",
    "default_tax_rate": "8.00",
    "default_terms": TERMS,
}
SELLER = {key: PROFILE[key] for key in ("name", "address", "phone", "email", "sst_no")}
EXAMPLE_2_ITEMS = [
    {"description": "Roof sheet", "quantity": "420.00", "unit": "m2", "unit_price": "18.50"},
    {"description": "Labour", "quantity": "420", "unit": "m2", "unit_price": 62},
    {"description": "Gutter", "quantity": 36, "unit": "m", "unit_price": "85.00"},
]
# Columns issuing sets; every other column must stay as it was.
ISSUE_COLUMNS = {
    "status",
    "version",
    "issued_at",
    "issued_by",
    "issue_date",
    "valid_until",
    "seller",
    "updated_at",
}


async def _seed(session_maker, *, profile=PROFILE, deal_status="negotiating") -> None:
    await seed_people(session_maker)
    async with session_maker() as session:
        session.add(
            Contact(
                id=CONTACT_ID,
                name="Jason Lee",
                company=COMPANY,
                address=ADDRESS,
                assigned_to="u-rep",
            )
        )
        session.add(
            Deal(
                id=DEAL_ID,
                contact_id=CONTACT_ID,
                title="仓库屋顶翻新",
                status=deal_status,
                amount=Decimal("48000.00"),
                assigned_to="u-rep",
                updated_at=datetime(2026, 1, 1),
            )
        )
        if profile is not None:
            session.add(Setting(key="company_profile", value=dict(profile)))
        await session.commit()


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
    body = QuotationCreate.model_validate(
        {
            "deal_id": DEAL_ID,
            "customer_name": "Jason Lee",
            "customer_company": COMPANY,
            "customer_address": ADDRESS,
            "items": EXAMPLE_2_ITEMS,
            "discount": "870.00",
            "tax_rate": "8",
            "terms": TERMS,
            "validity_days": 30,
            **overrides,
        }
    )
    return await _run(session_maker, quotation_service.create_quotation, user, body)


def _issue_body(version, update_deal_amount=None) -> QuotationIssue:
    data = {"version": version}
    if update_deal_amount is not None:
        data["update_deal_amount"] = update_deal_amount
    return QuotationIssue.model_validate(data)


async def _issue(session_maker, quotation_id, version=1, update_deal_amount=None, user=REP):
    return await _run(
        session_maker,
        quotation_service.issue_quotation,
        user,
        quotation_id,
        _issue_body(version, update_deal_amount),
    )


async def _rows(session_maker) -> list[dict]:
    async with session_maker() as session:
        result = await session.execute(select(Quotation).order_by(Quotation.id))
        return [
            {c.name: getattr(q, c.name) for c in Quotation.__table__.columns}
            for q in result.scalars().all()
        ]


async def _row(session_maker, quotation_id) -> dict:
    return next(r for r in await _rows(session_maker) if r["id"] == quotation_id)


async def _deal_columns(session_maker) -> dict:
    async with session_maker() as session:
        deal = await session.get(Deal, DEAL_ID)
        return {column.name: getattr(deal, column.name) for column in Deal.__table__.columns}


async def _activity_count(session_maker) -> int:
    async with session_maker() as session:
        return (await session.execute(select(func.count()).select_from(Activity))).scalar()


def _freeze(monkeypatch, now: datetime) -> None:
    monkeypatch.setattr(quotation_service, "_utcnow", lambda: now)


# --- Issuing (4.4 steps 3 and 4) ---


async def test_example_4_issue_with_deal_amount(async_session_maker, monkeypatch):
    """AC2, AC3 and AC5: example 4, a CQ- number, status issued, version 1 -> 2,
    issued_at/issued_by, issue date, valid_until 30 days on, the five seller
    fields; the deal's amount becomes 36,000.00 (subtotal less discount) with a
    new updated_at; deal_amount_updated is true; no activity."""
    await _seed(async_session_maker)
    created = await _create(async_session_maker)
    now = datetime(2026, 12, 26, 3, 0, 0)
    _freeze(monkeypatch, now)

    result = await _issue(async_session_maker, created["id"], update_deal_amount=True)

    assert result["number"] == f"CQ-{created['id']:05d}"
    assert (result["status"], result["version"]) == ("issued", 2)
    assert (result["issue_date"], result["valid_until"]) == ("2026-12-26", "2027-01-25")
    assert result["seller"] == SELLER
    assert result["issued_at"] == now.isoformat()
    assert result["updated_at"] == now.isoformat()
    assert result["deal_amount_updated"] is True
    assert result["deal"]["amount"] == "36000.00"
    assert "issued_by" not in result

    row = await _row(async_session_maker, created["id"])
    assert (row["issued_by"], row["created_by"]) == ("u-rep", "u-rep")
    assert (row["issue_date"], row["valid_until"]) == (date(2026, 12, 26), date(2027, 1, 25))
    deal = await _deal_columns(async_session_maker)
    assert deal["amount"] == Decimal("36000.00")
    assert deal["updated_at"] == now
    assert await _activity_count(async_session_maker) == 0


async def test_issue_leaves_amounts_and_items_alone(async_session_maker):
    """AC2: only the issuing columns change; items, customer, subtotal,
    discount, rate, tax, total, terms, validity and created_* are as stored."""
    await _seed(async_session_maker)
    created = await _create(async_session_maker)
    before = await _row(async_session_maker, created["id"])

    await _issue(async_session_maker, created["id"])

    after = await _row(async_session_maker, created["id"])
    assert {k: v for k, v in after.items() if k not in ISSUE_COLUMNS} == {
        k: v for k, v in before.items() if k not in ISSUE_COLUMNS
    }
    assert after["items"] == before["items"]
    assert (after["subtotal"], after["discount"], after["tax_amount"], after["total"]) == (
        Decimal("36870.00"),
        Decimal("870.00"),
        Decimal("2880.00"),
        Decimal("38880.00"),
    )


async def test_seller_has_only_the_five_fields(async_session_maker):
    """AC2: seller is name, address, phone, email, sst_no; not the default tax
    rate or terms, and nothing else in the profile row."""
    await _seed(async_session_maker, profile={**PROFILE, "extra": "x"})
    created = await _create(async_session_maker)

    result = await _issue(async_session_maker, created["id"])

    assert result["seller"] == SELLER
    assert (await _row(async_session_maker, created["id"]))["seller"] == SELLER


@pytest.mark.parametrize(
    ("utc", "issue_date", "valid_until"),
    [
        (datetime(2026, 12, 26, 15, 59, 59), date(2026, 12, 26), date(2027, 1, 25)),
        (datetime(2026, 12, 26, 16, 0, 0), date(2026, 12, 27), date(2027, 1, 26)),
    ],
)
async def test_issue_date_is_the_malaysian_day(
    async_session_maker, monkeypatch, utc, issue_date, valid_until
):
    """AC2: the issue date is the UTC+8 day: 15:59:59 UTC is still that day,
    16:00 UTC is the next; valid_until is that day plus validity_days."""
    await _seed(async_session_maker)
    created = await _create(async_session_maker)
    _freeze(monkeypatch, utc)

    result = await _issue(async_session_maker, created["id"])

    assert (result["issue_date"], result["valid_until"]) == (
        issue_date.isoformat(),
        valid_until.isoformat(),
    )
    row = await _row(async_session_maker, created["id"])
    assert (row["issue_date"], row["valid_until"], row["issued_at"]) == (
        issue_date,
        valid_until,
        utc,
    )


async def test_validity_days_set_valid_until(async_session_maker, monkeypatch):
    """AC2: valid_until adds the quotation's own validity days."""
    await _seed(async_session_maker)
    created = await _create(async_session_maker, validity_days=7)
    _freeze(monkeypatch, datetime(2026, 12, 30, 1, 0, 0))

    result = await _issue(async_session_maker, created["id"])

    assert result["valid_until"] == "2027-01-06"


@pytest.mark.parametrize("update_deal_amount", [None, False])
async def test_without_update_the_deal_is_untouched(async_session_maker, update_deal_amount):
    """AC3: not chosen (not sent, or false): deal_amount_updated is None and
    every deal column stays."""
    await _seed(async_session_maker)
    created = await _create(async_session_maker)
    deal_before = await _deal_columns(async_session_maker)

    result = await _issue(async_session_maker, created["id"], update_deal_amount=update_deal_amount)

    assert result["status"] == "issued"
    assert result["deal_amount_updated"] is None
    assert result["deal"]["amount"] == "48000.00"
    assert await _deal_columns(async_session_maker) == deal_before


@pytest.mark.parametrize("status", ["won", "lost"])
async def test_example_8_closed_deal_keeps_its_amount(async_session_maker, status):
    """AC3: example 8, a won or lost deal: the quotation is issued,
    deal_amount_updated is false, the deal is unchanged."""
    await _seed(async_session_maker, deal_status=status)
    created = await _create(async_session_maker)
    deal_before = await _deal_columns(async_session_maker)

    result = await _issue(async_session_maker, created["id"], update_deal_amount=True)

    assert result["status"] == "issued"
    assert result["deal_amount_updated"] is False
    assert await _deal_columns(async_session_maker) == deal_before
    assert (await _row(async_session_maker, created["id"]))["status"] == "issued"


async def test_deal_deleted_after_the_check_keeps_its_amount(async_session_maker, monkeypatch):
    """AC3: a deal deleted between the visibility check and the deal update
    is not changed; the quotation is still issued and deal_amount_updated is
    false."""
    await _seed(async_session_maker)
    created = await _create(async_session_maker)
    real_check = quotation_service._visible_quotation_deal

    async def check_then_delete_deal(db, user, quotation_id):
        found = await real_check(db, user, quotation_id)
        # Stands in for another request deleting the deal right after the check.
        await db.execute(
            Deal.__table__.update()
            .where(Deal.id == DEAL_ID)
            .values(deleted_at=datetime(2026, 12, 1), updated_at=datetime(2026, 1, 1))
        )
        return found

    monkeypatch.setattr(quotation_service, "_visible_quotation_deal", check_then_delete_deal)
    result = await _issue(async_session_maker, created["id"], update_deal_amount=True)

    assert result["deal_amount_updated"] is False
    deal = await _deal_columns(async_session_maker)
    assert deal["amount"] == Decimal("48000.00")
    assert deal["updated_at"] == datetime(2026, 1, 1)
    assert (await _row(async_session_maker, created["id"]))["status"] == "issued"


async def test_issue_and_deal_amount_are_one_transaction(async_session_maker):
    """AC3: both writes are in the caller's session; rolled back, neither the
    quotation nor the deal has changed."""
    await _seed(async_session_maker)
    created = await _create(async_session_maker)
    rows_before = await _rows(async_session_maker)
    deal_before = await _deal_columns(async_session_maker)

    async with async_session_maker() as session:
        result = await quotation_service.issue_quotation(
            session, REP, created["id"], _issue_body(1, True)
        )
        assert result["deal_amount_updated"] is True
        await session.rollback()

    assert await _rows(async_session_maker) == rows_before
    assert await _deal_columns(async_session_maker) == deal_before


# --- Refusals (4.4 steps 1 to 3) ---


async def test_example_5_issued_quotation_cannot_be_changed_deleted_or_issued_again(
    async_session_maker,
):
    """AC1: example 5, after issuing, replacing, deleting and issuing again
    (with its new version, so only the status condition misses) are
    QUOTATION_CHANGED and it stays as issued."""
    await _seed(async_session_maker)
    created = await _create(async_session_maker)
    await _issue(async_session_maker, created["id"])
    before = await _rows(async_session_maker)
    update_body = QuotationUpdate.model_validate(
        {
            "version": 2,
            "customer_name": "Jason Lee",
            "items": [{"description": "x", "quantity": "1", "unit_price": "1"}],
        }
    )

    for fn, *args in [
        (quotation_service.update_quotation, REP, created["id"], update_body),
        (quotation_service.delete_quotation, REP, created["id"]),
        (quotation_service.issue_quotation, REP, created["id"], _issue_body(2, True)),
    ]:
        assert await _code(async_session_maker, fn, *args) == "QUOTATION_CHANGED", fn.__name__

    assert await _rows(async_session_maker) == before


async def test_example_7_stale_version_is_refused_and_deal_amount_stays(async_session_maker):
    """AC1 and AC3: example 7, A saves on version 1; B issues with version 1
    and the deal update chosen: QUOTATION_CHANGED, still a draft with A's
    content, deal amount unchanged; B on version 2 then issues A's content."""
    await _seed(async_session_maker)
    created = await _create(async_session_maker)
    await _run(
        async_session_maker,
        quotation_service.update_quotation,
        REP,
        created["id"],
        QuotationUpdate.model_validate(
            {
                "version": 1,
                "customer_name": "Jason Lee",
                "items": [{"description": "Roof sheet", "quantity": "2", "unit_price": "99"}],
            }
        ),
    )
    after_a = await _rows(async_session_maker)
    deal_before = await _deal_columns(async_session_maker)

    code = await _code(
        async_session_maker,
        quotation_service.issue_quotation,
        BOSS,
        created["id"],
        _issue_body(1, True),
    )

    assert code == "QUOTATION_CHANGED"
    assert await _rows(async_session_maker) == after_a
    assert after_a[0]["status"] == "draft"
    assert await _deal_columns(async_session_maker) == deal_before

    result = await _issue(
        async_session_maker, created["id"], version=2, update_deal_amount=True, user=BOSS
    )
    assert result["items"][0]["unit_price"] == "99.00"
    assert result["deal"]["amount"] == "198.00"


async def test_save_landing_after_the_visibility_check_is_refused(async_session_maker, monkeypatch):
    """AC1: another save landing after the visibility check, while issuing is
    under way: QUOTATION_CHANGED, the other save stays, nothing is issued and
    the deal is unchanged."""
    await _seed(async_session_maker)
    created = await _create(async_session_maker)
    deal_before = await _deal_columns(async_session_maker)
    real_seller = quotation_service.get_seller

    async def seller_then_bump(db):
        seller = await real_seller(db)
        # Stands in for another save right before the issuing statement.
        await db.execute(
            Quotation.__table__.update()
            .where(Quotation.id == created["id"])
            .values(version=Quotation.version + 1)
        )
        return seller

    monkeypatch.setattr(quotation_service, "get_seller", seller_then_bump)
    code = await _code(
        async_session_maker,
        quotation_service.issue_quotation,
        REP,
        created["id"],
        _issue_body(1, True),
    )

    assert code == "QUOTATION_CHANGED"
    row = await _row(async_session_maker, created["id"])
    assert (row["status"], row["version"], row["seller"], row["issue_date"]) == (
        "draft",
        2,
        None,
        None,
    )
    assert await _deal_columns(async_session_maker) == deal_before


async def test_draft_deleted_after_the_check_is_changed(async_session_maker, monkeypatch):
    """AC1 (section 11 item 7): the draft gone after the visibility check is
    QUOTATION_CHANGED, not NOT_FOUND; the deal is unchanged."""
    await _seed(async_session_maker)
    created = await _create(async_session_maker)
    deal_before = await _deal_columns(async_session_maker)
    real_check = quotation_service._visible_quotation_deal

    async def check_then_delete(db, user, quotation_id):
        found = await real_check(db, user, quotation_id)
        await db.execute(delete(Quotation).where(Quotation.id == quotation_id))
        return found

    monkeypatch.setattr(quotation_service, "_visible_quotation_deal", check_then_delete)
    code = await _code(
        async_session_maker,
        quotation_service.issue_quotation,
        REP,
        created["id"],
        _issue_body(1, True),
    )

    assert code == "QUOTATION_CHANGED"
    assert await _deal_columns(async_session_maker) == deal_before


@pytest.mark.parametrize("profile", [None, {**PROFILE, "name": ""}])
async def test_example_11_no_company_name_is_refused(async_session_maker, profile):
    """AC1: example 11, no profile or no name: COMPANY_PROFILE_MISSING, still a
    draft, nothing written, deal unchanged."""
    await _seed(async_session_maker, profile=profile)
    created = await _create(async_session_maker)
    before = await _rows(async_session_maker)
    deal_before = await _deal_columns(async_session_maker)

    code = await _code(
        async_session_maker,
        quotation_service.issue_quotation,
        REP,
        created["id"],
        _issue_body(1, True),
    )

    assert code == "COMPANY_PROFILE_MISSING"
    assert await _rows(async_session_maker) == before
    assert before[0]["status"] == "draft"
    assert await _deal_columns(async_session_maker) == deal_before


async def test_order_not_found_then_profile_then_changed(async_session_maker):
    """AC1: without a profile, a user who cannot see the deal gets NOT_FOUND,
    and a stale version gets COMPANY_PROFILE_MISSING, not QUOTATION_CHANGED."""
    await _seed(async_session_maker, profile=None)
    created = await _create(async_session_maker)
    before = await _rows(async_session_maker)

    assert (
        await _code(
            async_session_maker,
            quotation_service.issue_quotation,
            OTHER,
            created["id"],
            _issue_body(1),
        )
        == "NOT_FOUND"
    )
    assert (
        await _code(
            async_session_maker,
            quotation_service.issue_quotation,
            REP,
            created["id"],
            _issue_body(9),
        )
        == "COMPANY_PROFILE_MISSING"
    )
    assert await _rows(async_session_maker) == before


@pytest.mark.parametrize("deleted", [Deal, Contact, None])
async def test_issue_and_copy_not_found(async_session_maker, deleted):
    """AC1 and AC4: another rep, a deleted deal or customer (admin too), or a
    missing id is NOT_FOUND for issuing and copying; nothing is written."""
    await _seed(async_session_maker)
    created = await _create(async_session_maker)
    if deleted is not None:
        async with async_session_maker() as session:
            record_id = DEAL_ID if deleted is Deal else CONTACT_ID
            (await session.get(deleted, record_id)).deleted_at = datetime.utcnow()
            await session.commit()
    before = await _rows(async_session_maker)
    deal_before = await _deal_columns(async_session_maker)

    users = (OTHER,) if deleted is None else (REP, ADMIN)
    for user in users:
        for quotation_id in (created["id"], 999):
            assert (
                await _code(
                    async_session_maker,
                    quotation_service.issue_quotation,
                    user,
                    quotation_id,
                    _issue_body(1, True),
                )
                == "NOT_FOUND"
            )
            assert (
                await _code(
                    async_session_maker, quotation_service.copy_quotation, user, quotation_id
                )
                == "NOT_FOUND"
            )

    assert await _rows(async_session_maker) == before
    assert await _deal_columns(async_session_maker) == deal_before


def test_issue_body_defaults_and_ignores_extra_keys():
    """AC3 (section 11 item 6): update_deal_amount not sent is false; extra
    keys are ignored; version is required."""
    body = QuotationIssue.model_validate({"version": 3, "total": "1.00"})
    assert (body.version, body.update_deal_amount) == (3, False)
    with pytest.raises(ValueError):
        QuotationIssue.model_validate({"update_deal_amount": True})


# --- Copies taken at issuing (example 9) ---


async def test_example_9_later_profile_and_customer_changes_do_not_reach_it(
    async_session_maker,
):
    """AC2: example 9, after issuing, the company address and the customer
    change; the issued quotation keeps its seller and customer copies, and one
    issued afterwards takes the new address."""
    await _seed(async_session_maker)
    first = await _create(async_session_maker)
    await _issue(async_session_maker, first["id"])

    async with async_session_maker() as session:
        (await session.get(Setting, "company_profile")).value = {
            **PROFILE,
            "address": "99 Jalan Baru, Penang",
        }
        contact = await session.get(Contact, CONTACT_ID)
        contact.name, contact.company, contact.address = "J. Lee", "New Co", "Elsewhere"
        await session.commit()

    kept = await _run(async_session_maker, quotation_service.get_quotation, REP, first["id"])
    assert kept["seller"] == SELLER
    assert (kept["customer_name"], kept["customer_company"], kept["customer_address"]) == (
        "Jason Lee",
        COMPANY,
        ADDRESS,
    )

    second = await _create(async_session_maker)
    issued = await _issue(async_session_maker, second["id"])
    assert issued["seller"] == {**SELLER, "address": "99 Jalan Baru, Penang"}
    assert (await _row(async_session_maker, first["id"]))["seller"] == SELLER


# --- Copying (4.4) ---


@pytest.mark.parametrize("issue_first", [False, True])
async def test_copy_makes_a_new_draft_of_the_same_deal(async_session_maker, issue_first):
    """AC4 and AC5: a draft or an issued quotation copies into a new draft of
    the same deal: customer three fields, items, discount, rate, terms,
    validity and totals; no number, dates or seller; version 1; created_by is
    whoever copied; the original row is unchanged; no activity; deal unchanged."""
    await _seed(async_session_maker)
    created = await _create(async_session_maker, validity_days=14)
    if issue_first:
        await _issue(async_session_maker, created["id"])
    original = await _row(async_session_maker, created["id"])
    deal_before = await _deal_columns(async_session_maker)

    copy = await _run(async_session_maker, quotation_service.copy_quotation, BOSS, created["id"])

    assert copy["id"] != created["id"]
    assert (copy["deal_id"], copy["status"], copy["version"], copy["number"]) == (
        DEAL_ID,
        "draft",
        1,
        None,
    )
    assert (copy["issue_date"], copy["valid_until"], copy["seller"], copy["issued_at"]) == (
        None,
        None,
        None,
        None,
    )
    for key in (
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
    ):
        assert copy[key] == created[key], key

    row = await _row(async_session_maker, copy["id"])
    assert (row["created_by"], row["issued_by"]) == ("u-boss", None)
    assert await _row(async_session_maker, created["id"]) == original
    assert await _deal_columns(async_session_maker) == deal_before
    assert await _activity_count(async_session_maker) == 0


async def test_example_6_copy_change_and_issue_keeps_the_first(async_session_maker):
    """AC4: example 6, the issued CQ is copied, the copy's price changed and
    issued: a new number; the first quotation is exactly as it was."""
    await _seed(async_session_maker)
    created = await _create(async_session_maker)
    first = await _issue(async_session_maker, created["id"], update_deal_amount=True)
    first_row = await _row(async_session_maker, created["id"])

    copy = await _run(async_session_maker, quotation_service.copy_quotation, REP, created["id"])
    items = [dict(item) for item in copy["items"]]
    for item in items:
        item.pop("amount")
    items[0]["unit_price"] = "15.00"
    await _run(
        async_session_maker,
        quotation_service.update_quotation,
        REP,
        copy["id"],
        QuotationUpdate.model_validate(
            {"version": 1, "customer_name": "Jason Lee", "items": items, "discount": "870.00"}
        ),
    )
    second = await _issue(async_session_maker, copy["id"], version=2, update_deal_amount=True)

    assert second["number"] == f"CQ-{copy['id']:05d}"
    assert second["number"] != first["number"]
    assert second["subtotal"] == "35400.00"
    assert second["deal"]["amount"] == "34530.00"
    assert await _row(async_session_maker, created["id"]) == first_row


async def test_copy_and_original_do_not_affect_each_other(async_session_maker):
    """AC4: after copying a draft, replacing the copy leaves the original and
    replacing or deleting the original leaves the copy."""
    await _seed(async_session_maker)
    created = await _create(async_session_maker)
    copy = await _run(async_session_maker, quotation_service.copy_quotation, REP, created["id"])
    copy_row = await _row(async_session_maker, copy["id"])
    original_row = await _row(async_session_maker, created["id"])

    replaced = QuotationUpdate.model_validate(
        {
            "version": 1,
            "customer_name": "Someone",
            "items": [{"description": "Other", "quantity": "1", "unit_price": "5"}],
        }
    )
    await _run(async_session_maker, quotation_service.update_quotation, REP, copy["id"], replaced)
    assert await _row(async_session_maker, created["id"]) == original_row

    await _run(
        async_session_maker, quotation_service.update_quotation, REP, created["id"], replaced
    )
    await _run(async_session_maker, quotation_service.delete_quotation, REP, created["id"])
    copy_after = await _row(async_session_maker, copy["id"])
    assert copy_after["items"] == [
        {
            "description": "Other",
            "quantity": "1.00",
            "unit": "",
            "unit_price": "5.00",
            "amount": "5.00",
        }
    ]
    assert copy_after["created_at"] == copy_row["created_at"]
    assert [r["id"] for r in await _rows(async_session_maker)] == [copy["id"]]
