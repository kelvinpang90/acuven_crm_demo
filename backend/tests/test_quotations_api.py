"""CRM-TASK-151: the quotation endpoints under /api/quotations.

docs/quotation.md 4.3, 4.4 and section 11; examples 1 to 14 of section 7 go
through the endpoints. Every request goes through `committing_client`, which
commits like the real `get_db` even when the router answers with an error, so
anything written before a refusal would be stored and show up in `_snapshot`.
AC numbers follow the task's acceptance criteria: AC1 the routes, their fields
and status codes, login on every one and `/prefill` before `/{id}`; AC2 the
failure envelope, the 422 and routes that commit; AC3 amounts, quantities and
rates as two-decimal strings; AC4 the PDF download.
"""

import threading
from datetime import datetime, timedelta
from decimal import Decimal
from io import BytesIO

import pytest
import pytest_asyncio
from pypdf import PdfReader
from sqlalchemy import select, update

from app.database import get_db
from app.main import app
from app.models.contact import Contact
from app.models.deal import Deal
from app.models.quotation import Quotation
from app.models.setting import Setting
from app.routers import quotations as quotations_router
from app.services import quotation_service
from app.utils.text import one_line
from tests._people import ADMIN, BOSS, OTHER, REP, logged_in_as, seed_people

URL = "/api/quotations"
DEAL_ID = "d-roof"
CONTACT_ID = "c-jason"
TITLE = "仓库屋顶翻新"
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
DEAL = {
    "id": DEAL_ID,
    "title": TITLE,
    "status": "negotiating",
    "contact_name": "Jason Lee",
    "amount": "48000.00",
}
# Section 11 item 1; no created_by or issued_by.
QUOTATION_KEYS = {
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
LIST_ROW_KEYS = {"id", "number", "status", "expired", "issue_date", "valid_until", "total"}
NOT_FOUND_BODY = {
    "success": False,
    "error": {"code": "NOT_FOUND", "message": "Quotation not found", "fields": None},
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


@pytest.fixture
def fixed_now(monkeypatch):
    """Issuing uses this naive UTC time, so the expected dates cannot cross a
    Malaysian midnight during the test."""
    now = datetime.utcnow()
    monkeypatch.setattr(quotation_service, "_utcnow", lambda: now)
    return now


async def _seed(
    session_maker,
    *,
    profile=PROFILE,
    deal_status="negotiating",
    contact_owner="u-rep",
    address=ADDRESS,
) -> None:
    await seed_people(session_maker)
    async with session_maker() as session:
        session.add(
            Contact(
                id=CONTACT_ID,
                name="Jason Lee",
                company=COMPANY,
                address=address,
                phone="60177777777",
                assigned_to=contact_owner,
            )
        )
        session.add(
            Deal(
                id=DEAL_ID,
                contact_id=CONTACT_ID,
                title=TITLE,
                status=deal_status,
                amount=Decimal("48000.00"),
                assigned_to="u-rep",
                updated_at=datetime(2026, 1, 1),
            )
        )
        if profile is not None:
            session.add(Setting(key="company_profile", value=dict(profile)))
        await session.commit()


def _create_body(**overrides) -> dict:
    return {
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


def _update_body(version: int, **overrides) -> dict:
    body = _create_body(**overrides)
    body.pop("deal_id")
    return {**body, "version": version}


async def _req(client, method, path, user=REP, **kwargs):
    with logged_in_as(user):
        return await client.request(method, path, **kwargs)


async def _create(client, user=REP, **overrides) -> dict:
    resp = await _req(client, "POST", URL, user, json=_create_body(**overrides))
    assert resp.status_code == 201, resp.text
    return _data(resp)


async def _issue(client, quotation_id, version, update_deal_amount=None, user=REP):
    body = {"version": version}
    if update_deal_amount is not None:
        body["update_deal_amount"] = update_deal_amount
    return await _req(client, "POST", f"{URL}/{quotation_id}/issue", user, json=body)


async def _get(client, quotation_id, user=REP) -> dict:
    resp = await _req(client, "GET", f"{URL}/{quotation_id}", user)
    assert resp.status_code == 200, resp.text
    return _data(resp)


def _data(resp):
    payload = resp.json()
    assert payload["success"] is True, payload
    return payload["data"]


def _error(resp, status_code: int, code: str) -> None:
    assert resp.status_code == status_code, resp.text
    payload = resp.json()
    assert payload["success"] is False
    assert payload["error"]["code"] == code


async def _snapshot(session_maker):
    """Every quotation row, every deal and every setting, read in a new session."""
    async with session_maker() as session:
        quotations = [
            {c.name: getattr(q, c.name) for c in Quotation.__table__.columns}
            for q in (await session.execute(select(Quotation).order_by(Quotation.id))).scalars()
        ]
        deals = [
            {c.name: getattr(d, c.name) for c in Deal.__table__.columns}
            for d in (await session.execute(select(Deal).order_by(Deal.id))).scalars()
        ]
        settings_rows = [
            (s.key, s.value)
            for s in (await session.execute(select(Setting).order_by(Setting.key))).scalars()
        ]
    return quotations, deals, settings_rows


async def _deal_amount(session_maker) -> Decimal:
    async with session_maker() as session:
        return (await session.execute(select(Deal.amount).where(Deal.id == DEAL_ID))).scalar_one()


def _endpoints(quotation_id, deal_id=DEAL_ID):
    """All nine endpoints, each with a body that passes the request model."""
    return [
        ("GET", URL, {"params": {"deal_id": deal_id}}),
        ("GET", f"{URL}/prefill", {"params": {"deal_id": deal_id}}),
        ("POST", URL, {"json": _create_body(deal_id=deal_id)}),
        ("GET", f"{URL}/{quotation_id}", {}),
        ("PUT", f"{URL}/{quotation_id}", {"json": _update_body(1)}),
        ("DELETE", f"{URL}/{quotation_id}", {}),
        (
            "POST",
            f"{URL}/{quotation_id}/issue",
            {"json": {"version": 1, "update_deal_amount": True}},
        ),
        ("POST", f"{URL}/{quotation_id}/copy", {}),
        ("GET", f"{URL}/{quotation_id}/pdf", {}),
    ]


def _assert_no_floats(value) -> None:
    """No number in the payload is a JSON float; amounts come as strings."""
    assert not isinstance(value, float), value
    if isinstance(value, dict):
        for item in value.values():
            _assert_no_floats(item)
    elif isinstance(value, list):
        for item in value:
            _assert_no_floats(item)


def _pdf_text(content: bytes) -> str:
    return "\n".join(page.extract_text() for page in PdfReader(BytesIO(content)).pages)


# --- Examples 1 to 14 ---


async def test_example_1_prefill(committing_client, async_session_maker):
    """AC1 and AC3, example 1: the prefill carries the customer's three fields,
    one line titled after the deal with quantity 1.00 and empty unit and price,
    the company's default rate and terms, and the deal; nothing is written."""
    await _seed(async_session_maker)
    before = await _snapshot(async_session_maker)

    resp = await _req(committing_client, "GET", f"{URL}/prefill", params={"deal_id": DEAL_ID})

    assert resp.status_code == 200, resp.text
    assert _data(resp) == {
        "deal": DEAL,
        "customer_name": "Jason Lee",
        "customer_company": COMPANY,
        "customer_address": ADDRESS,
        "items": [{"description": TITLE, "quantity": "1.00", "unit": "", "unit_price": ""}],
        "discount": "0.00",
        "tax_rate": "8.00",
        "terms": TERMS,
        "validity_days": 30,
    }
    assert await _snapshot(async_session_maker) == before


async def test_example_2_create_read_and_list(committing_client, async_session_maker):
    """AC1, AC2 and AC3, example 2: POST is 201 with the whole quotation and the
    deal, computed by the backend; GET returns the same; the list has the deal
    and rows of seven fields; the row is committed."""
    await _seed(async_session_maker)

    created = await _create(committing_client)

    assert set(created) == QUOTATION_KEYS
    assert created["number"] is None
    assert created["status"] == "draft"
    assert created["expired"] is False
    assert created["version"] == 1
    assert [item["amount"] for item in created["items"]] == ["7770.00", "26040.00", "3060.00"]
    assert created["items"][1] == {
        "description": "Labour",
        "quantity": "420.00",
        "unit": "m2",
        "unit_price": "62.00",
        "amount": "26040.00",
    }
    assert created["subtotal"] == "36870.00"
    assert created["discount"] == "870.00"
    assert created["tax_rate"] == "8.00"
    assert created["tax_amount"] == "2880.00"
    assert created["total"] == "38880.00"
    assert created["issue_date"] is None and created["valid_until"] is None
    assert created["seller"] is None
    assert created["deal"] == DEAL
    _assert_no_floats(created)

    assert await _get(committing_client, created["id"]) == created

    listed = _data(await _req(committing_client, "GET", URL, params={"deal_id": DEAL_ID}))
    assert listed["deal"] == DEAL
    assert len(listed["quotations"]) == 1
    row = listed["quotations"][0]
    assert set(row) == LIST_ROW_KEYS
    assert row == {
        "id": created["id"],
        "number": None,
        "status": "draft",
        "expired": False,
        "issue_date": None,
        "valid_until": None,
        "total": "38880.00",
    }

    rows, _, _ = await _snapshot(async_session_maker)
    assert len(rows) == 1 and rows[0]["created_by"] == REP.id


async def test_example_3_rounding_and_defaults(committing_client, async_session_maker):
    """AC1 and AC3, example 3, section 11 item 6: 0.33 x 0.50 is 0.17, the 6%
    tax 0.0102 is 0.01 and the total 0.18; left-out discount, terms, unit,
    company and address are 0.00 and empty strings, validity 30."""
    await _seed(async_session_maker)
    body = {
        "deal_id": DEAL_ID,
        "customer_name": "Jason Lee",
        "items": [{"description": "Sample", "quantity": "0.33", "unit_price": "0.50"}],
        "tax_rate": "6",
    }

    resp = await _req(committing_client, "POST", URL, json=body)

    assert resp.status_code == 201, resp.text
    data = _data(resp)
    assert data["items"] == [
        {
            "description": "Sample",
            "quantity": "0.33",
            "unit": "",
            "unit_price": "0.50",
            "amount": "0.17",
        }
    ]
    assert (data["subtotal"], data["discount"], data["tax_rate"]) == ("0.17", "0.00", "6.00")
    assert (data["tax_amount"], data["total"]) == ("0.01", "0.18")
    assert (data["customer_company"], data["customer_address"], data["terms"]) == ("", "", "")
    assert data["validity_days"] == 30


async def test_example_4_issue_and_update_the_deal_amount(
    committing_client, async_session_maker, fixed_now
):
    """AC1, AC3 and AC4, example 4: issuing is 200 with the whole quotation,
    number CQ-00012, the seller copied, Malaysian dates, `deal_amount_updated`
    true and the deal at 36000.00 untaxed; the PDF downloads under its number."""
    await _seed(async_session_maker)
    async with async_session_maker() as session:
        # An earlier row, so the next id and number are 12 as in the example.
        session.add(
            Quotation(
                id=11,
                deal_id="d-elsewhere",
                status="draft",
                version=1,
                customer_name="Earlier",
                items=[],
                subtotal=Decimal("0"),
                discount=Decimal("0"),
                tax_rate=Decimal("0"),
                tax_amount=Decimal("0"),
                total=Decimal("0"),
                created_by="u-admin",
            )
        )
        await session.commit()
    created = await _create(committing_client)
    assert created["id"] == 12

    resp = await _issue(committing_client, 12, 1, update_deal_amount=True)

    assert resp.status_code == 200, resp.text
    data = _data(resp)
    assert set(data) == QUOTATION_KEYS | {"deal_amount_updated"}
    issue_date = quotation_service.malaysia_date(fixed_now)
    assert data["number"] == "CQ-00012"
    assert data["status"] == "issued"
    assert data["version"] == 2
    assert data["issue_date"] == issue_date.isoformat()
    assert data["valid_until"] == (issue_date + timedelta(days=30)).isoformat()
    assert data["seller"] == SELLER
    assert data["expired"] is False
    assert data["deal_amount_updated"] is True
    assert data["deal"] == {**DEAL, "amount": "36000.00"}
    assert data["total"] == "38880.00"
    _assert_no_floats(data)
    assert await _deal_amount(async_session_maker) == Decimal("36000.00")

    read = await _get(committing_client, 12)
    assert "deal_amount_updated" not in read
    assert read["number"] == "CQ-00012"
    listed = _data(await _req(committing_client, "GET", URL, params={"deal_id": DEAL_ID}))
    assert listed["quotations"][0]["number"] == "CQ-00012"
    assert listed["quotations"][0]["issue_date"] == issue_date.isoformat()

    pdf = await _req(committing_client, "GET", f"{URL}/12/pdf")
    assert pdf.status_code == 200
    assert pdf.headers["content-disposition"] == 'attachment; filename="CQ-00012.pdf"'


async def test_example_5_issued_cannot_be_changed_or_deleted(
    committing_client, async_session_maker
):
    """AC2, example 5: after issuing, PUT, DELETE and a second issue with the
    current version are each 409 QUOTATION_CHANGED and nothing changes."""
    await _seed(async_session_maker)
    created = await _create(committing_client)
    assert (await _issue(committing_client, created["id"], 1)).status_code == 200
    before = await _snapshot(async_session_maker)
    path = f"{URL}/{created['id']}"

    put = await _req(
        committing_client, "PUT", path, json=_update_body(2, discount="0", customer_name="Changed")
    )
    delete = await _req(committing_client, "DELETE", path)
    again = await _issue(committing_client, created["id"], 2, update_deal_amount=True)

    for resp in (put, delete, again):
        _error(resp, 409, "QUOTATION_CHANGED")
    assert await _snapshot(async_session_maker) == before


async def test_example_6_copy_then_issue(committing_client, async_session_maker):
    """AC1, example 6: copying an issued quotation is 201, a new version-1 draft
    of the same deal without number, dates or seller; changed and issued it gets
    the next number while the original stays as it was."""
    await _seed(async_session_maker)
    original = await _create(committing_client)
    issued = _data(await _issue(committing_client, original["id"], 1))
    rows_before, _, _ = await _snapshot(async_session_maker)

    resp = await _req(committing_client, "POST", f"{URL}/{original['id']}/copy")

    assert resp.status_code == 201, resp.text
    copy = _data(resp)
    assert set(copy) == QUOTATION_KEYS
    assert copy["id"] != original["id"]
    assert (copy["status"], copy["number"], copy["version"]) == ("draft", None, 1)
    assert (copy["issue_date"], copy["valid_until"], copy["seller"]) == (None, None, None)
    assert copy["items"] == issued["items"]
    assert copy["total"] == issued["total"]
    assert copy["deal_id"] == DEAL_ID

    cheaper = [{**EXAMPLE_2_ITEMS[0], "unit_price": "17.00"}, *EXAMPLE_2_ITEMS[1:]]
    changed = await _req(
        committing_client, "PUT", f"{URL}/{copy['id']}", json=_update_body(1, items=cheaper)
    )
    assert changed.status_code == 200, changed.text
    assert _data(changed)["version"] == 2
    second = _data(await _issue(committing_client, copy["id"], 2))
    assert second["number"] == f"CQ-{copy['id']:05d}"
    assert second["items"][0]["amount"] == "7140.00"

    assert await _get(committing_client, original["id"]) == {
        key: value for key, value in issued.items() if key != "deal_amount_updated"
    }
    rows_after, _, _ = await _snapshot(async_session_maker)
    assert rows_after[0] == rows_before[0]
    listed = _data(await _req(committing_client, "GET", URL, params={"deal_id": DEAL_ID}))
    assert [row["id"] for row in listed["quotations"]] == [copy["id"], original["id"]]


async def test_example_7_stale_version_is_refused(committing_client, async_session_maker):
    """AC2, example 7: after A saves a new price, B's issue and B's save with the
    old version are 409 and nothing is written; B reloads, sees the new price
    and can issue with the new version."""
    await _seed(async_session_maker)
    created = await _create(committing_client)
    path = f"{URL}/{created['id']}"
    new_price = [{**EXAMPLE_2_ITEMS[0], "unit_price": "20.00"}, *EXAMPLE_2_ITEMS[1:]]
    saved = await _req(committing_client, "PUT", path, json=_update_body(1, items=new_price))
    assert saved.status_code == 200, saved.text
    assert _data(saved)["version"] == 2
    before = await _snapshot(async_session_maker)

    b_issue = await _issue(committing_client, created["id"], 1, update_deal_amount=True, user=BOSS)
    b_save = await _req(committing_client, "PUT", path, BOSS, json=_update_body(1, discount="0"))

    _error(b_issue, 409, "QUOTATION_CHANGED")
    _error(b_save, 409, "QUOTATION_CHANGED")
    assert await _snapshot(async_session_maker) == before
    reloaded = await _get(committing_client, created["id"], BOSS)
    assert reloaded["version"] == 2
    assert reloaded["items"][0]["unit_price"] == "20.00"
    issued = await _issue(committing_client, created["id"], 2, user=BOSS)
    assert issued.status_code == 200, issued.text
    assert _data(issued)["items"][0]["amount"] == "8400.00"


async def test_example_8_won_deal_keeps_its_amount(committing_client, async_session_maker):
    """AC1, example 8: on a won deal a quotation is issued; asked to update the
    amount, `deal_amount_updated` is false and the amount stays; not asked, it is
    null."""
    await _seed(async_session_maker, deal_status="won")
    first = await _create(committing_client)
    second = await _create(committing_client)

    asked = await _issue(committing_client, first["id"], 1, update_deal_amount=True)
    not_asked = await _issue(committing_client, second["id"], 1)

    assert asked.status_code == 200, asked.text
    assert _data(asked)["status"] == "issued"
    assert _data(asked)["deal_amount_updated"] is False
    assert _data(asked)["deal"]["amount"] == "48000.00"
    assert not_asked.status_code == 200, not_asked.text
    assert _data(not_asked)["deal_amount_updated"] is None
    assert await _deal_amount(async_session_maker) == Decimal("48000.00")


async def test_example_9_issued_keeps_the_old_company_address(
    committing_client, async_session_maker
):
    """AC1 and AC4, example 9: after the admin changes the company address, the
    issued quotation's seller and PDF keep the old one; the next one issued
    takes the new one."""
    await _seed(async_session_maker)
    first = await _create(committing_client)
    assert (await _issue(committing_client, first["id"], 1)).status_code == 200
    new_address = "99 Jalan Baru, George Town"
    with logged_in_as(ADMIN):
        changed = await committing_client.put(
            "/api/company-profile", json={**PROFILE, "address": new_address}
        )
    assert changed.status_code == 200, changed.text
    second = await _create(committing_client)
    assert (await _issue(committing_client, second["id"], 1)).status_code == 200

    assert (await _get(committing_client, first["id"]))["seller"] == SELLER
    assert (await _get(committing_client, second["id"]))["seller"] == {
        **SELLER,
        "address": new_address,
    }
    old_pdf = _pdf_text((await _req(committing_client, "GET", f"{URL}/{first['id']}/pdf")).content)
    new_pdf = _pdf_text((await _req(committing_client, "GET", f"{URL}/{second['id']}/pdf")).content)
    assert PROFILE["address"] in old_pdf and new_address not in old_pdf
    assert new_address in new_pdf


async def test_example_10_reassigned_customer_has_no_address(
    committing_client, async_session_maker
):
    """AC1, example 10: the customer is reassigned to another rep, the deal stays
    with REP; REP's prefill has the name and company and an empty address, an
    admin's has the address."""
    await _seed(async_session_maker, contact_owner="u-other")

    rep = _data(await _req(committing_client, "GET", f"{URL}/prefill", params={"deal_id": DEAL_ID}))
    admin = _data(
        await _req(committing_client, "GET", f"{URL}/prefill", ADMIN, params={"deal_id": DEAL_ID})
    )

    assert (rep["customer_name"], rep["customer_company"]) == ("Jason Lee", COMPANY)
    assert rep["customer_address"] == ""
    assert admin["customer_address"] == ADDRESS


async def test_example_11_issue_without_company_profile(committing_client, async_session_maker):
    """AC2 and AC4, example 11: without a company profile, issuing is 400
    COMPANY_PROFILE_MISSING, nothing is written and it stays a draft; its draft
    PDF downloads as quotation-draft.pdf."""
    await _seed(async_session_maker, profile=None)
    created = await _create(committing_client)
    assert created["tax_rate"] == "8.00"
    before = await _snapshot(async_session_maker)

    resp = await _issue(committing_client, created["id"], 1, update_deal_amount=True)

    _error(resp, 400, "COMPANY_PROFILE_MISSING")
    assert await _snapshot(async_session_maker) == before
    assert (await _get(committing_client, created["id"]))["status"] == "draft"
    pdf = await _req(committing_client, "GET", f"{URL}/{created['id']}/pdf")
    assert pdf.status_code == 200
    assert pdf.headers["content-disposition"] == 'attachment; filename="quotation-draft.pdf"'
    assert pdf.content.startswith(b"%PDF-")


async def test_example_12_discount_over_the_subtotal_is_a_422(
    committing_client, async_session_maker
):
    """AC2, example 12: a discount over the subtotal is the framework's 422 on
    POST and PUT, and nothing is stored or changed."""
    await _seed(async_session_maker)

    created = await _req(committing_client, "POST", URL, json=_create_body(discount="36870.01"))
    assert created.status_code == 422
    assert "detail" in created.json()
    assert (await _snapshot(async_session_maker))[0] == []

    draft = await _create(committing_client)
    before = await _snapshot(async_session_maker)
    replaced = await _req(
        committing_client, "PUT", f"{URL}/{draft['id']}", json=_update_body(1, discount="40000")
    )
    assert replaced.status_code == 422
    assert await _snapshot(async_session_maker) == before


async def test_example_13_long_address_is_one_line_of_300(committing_client, async_session_maker):
    """AC1, example 13: a 420-character address with newlines is prefilled as
    one line of its first 300 characters and can be saved as it is."""
    raw = ("a" * 100 + "\n") * 4 + "b" * 16
    assert len(raw) == 420
    await _seed(async_session_maker, address=raw)

    prefill = _data(
        await _req(committing_client, "GET", f"{URL}/prefill", params={"deal_id": DEAL_ID})
    )

    address = prefill["customer_address"]
    assert address == ("a" * 100 + " ") * 2 + "a" * 98
    assert address == one_line(raw, 300)
    assert len(address) == 300 and "\n" not in address
    item = {**prefill["items"][0], "unit_price": "100"}
    body = {
        "deal_id": DEAL_ID,
        "customer_name": prefill["customer_name"],
        "customer_company": prefill["customer_company"],
        "customer_address": address,
        "items": [item],
        "discount": prefill["discount"],
        "tax_rate": prefill["tax_rate"],
        "terms": prefill["terms"],
        "validity_days": prefill["validity_days"],
    }
    resp = await _req(committing_client, "POST", URL, json=body)
    assert resp.status_code == 201, resp.text
    assert _data(resp)["customer_address"] == address


async def test_example_14_deleted_customer_hides_its_quotations(
    committing_client, async_session_maker
):
    """AC1 and AC2, example 14: once the customer is deleted (its deal with it),
    every endpoint is the same 404 for the rep and the admin, and the
    quotations are still in the database."""
    await _seed(async_session_maker)
    issued = await _create(committing_client)
    assert (await _issue(committing_client, issued["id"], 1)).status_code == 200
    draft = await _create(committing_client)
    with logged_in_as(ADMIN):
        deleted = await committing_client.delete(f"/api/contacts/{CONTACT_ID}")
    assert deleted.status_code == 200, deleted.text
    before = await _snapshot(async_session_maker)

    for user in (REP, ADMIN):
        for quotation_id in (issued["id"], draft["id"]):
            for method, path, kwargs in _endpoints(quotation_id):
                resp = await _req(committing_client, method, path, user, **kwargs)
                assert resp.status_code == 404, (user.id, method, path, resp.text)
                assert resp.json() == NOT_FOUND_BODY

    rows, _, _ = await _snapshot(async_session_maker)
    assert [row["id"] for row in rows] == [issued["id"], draft["id"]]
    assert await _snapshot(async_session_maker) == before


# --- Deleting a draft ---


async def test_delete_draft_is_200_without_content(committing_client, async_session_maker):
    """AC1 and AC2, section 11 item 5: deleting a draft is 200 with no data and
    the row is gone, committed by the route."""
    await _seed(async_session_maker)
    created = await _create(committing_client)

    resp = await _req(committing_client, "DELETE", f"{URL}/{created['id']}")

    assert resp.status_code == 200, resp.text
    assert resp.json() == {"success": True, "data": None, "message": "Deleted successfully"}
    assert (await _snapshot(async_session_maker))[0] == []


# --- The same 404 for whoever may not see it ---


async def test_one_404_for_every_endpoint_when_not_visible(committing_client, async_session_maker):
    """AC1 and AC2: a logged-in rep who may not see the deal, an unknown
    quotation or deal, and a deleted deal get the same 404 NOT_FOUND body from
    all nine endpoints, and nothing is written; the rep's manager may see it."""
    await _seed(async_session_maker)
    created = await _create(committing_client)
    before = await _snapshot(async_session_maker)

    cases = [(OTHER, created["id"], DEAL_ID), (REP, 999, "d-missing"), (ADMIN, 999, "d-missing")]
    for user, quotation_id, deal_id in cases:
        for method, path, kwargs in _endpoints(quotation_id, deal_id):
            resp = await _req(committing_client, method, path, user, **kwargs)
            assert resp.status_code == 404, (user.id, method, path, resp.text)
            assert resp.json() == NOT_FOUND_BODY
    assert await _snapshot(async_session_maker) == before

    assert (await _get(committing_client, created["id"], BOSS))["id"] == created["id"]

    async with async_session_maker() as session:
        await session.execute(
            update(Deal).where(Deal.id == DEAL_ID).values(deleted_at=datetime.utcnow())
        )
        await session.commit()
    before = await _snapshot(async_session_maker)
    for user in (REP, ADMIN):
        for method, path, kwargs in _endpoints(created["id"]):
            resp = await _req(committing_client, method, path, user, **kwargs)
            assert resp.status_code == 404, (user.id, method, path, resp.text)
            assert resp.json() == NOT_FOUND_BODY
    assert await _snapshot(async_session_maker) == before


# --- Login ---


async def test_not_logged_in_is_refused_by_the_existing_login_check(
    committing_client, async_session_maker
):
    """AC1: without a token every endpoint is the existing 403, with an invalid
    token 401, before any quotation is looked up; nothing is written."""
    await _seed(async_session_maker)
    created = await _create(committing_client)
    before = await _snapshot(async_session_maker)
    bad = {"Authorization": "Bearer not-a-token"}

    for method, path, kwargs in _endpoints(created["id"]):
        missing = await committing_client.request(method, path, **kwargs)
        assert missing.status_code == 403, (method, path, missing.text)
        invalid = await committing_client.request(method, path, headers=bad, **kwargs)
        assert invalid.status_code == 401, (method, path, invalid.text)
    assert await _snapshot(async_session_maker) == before


# --- /prefill is not an id ---


async def test_prefill_is_not_read_as_a_quotation_id(committing_client, async_session_maker):
    """AC1: /prefill is matched before /{id}: it answers with the prefill, not a
    422 for a non-numeric id; without deal_id the 422 is about the query, not
    the path."""
    await _seed(async_session_maker)

    resp = await _req(committing_client, "GET", f"{URL}/prefill", params={"deal_id": DEAL_ID})
    assert resp.status_code == 200, resp.text
    assert "customer_name" in _data(resp) and "id" not in _data(resp)

    missing = await _req(committing_client, "GET", f"{URL}/prefill")
    assert missing.status_code == 422
    assert [error["loc"] for error in missing.json()["detail"]] == [["query", "deal_id"]]


# --- Request bodies ---


@pytest.mark.parametrize(
    "path_suffix, body",
    [
        ("/issue", {}),
        ("/issue", {"version": "x"}),
        ("", {"customer_name": "Jason Lee", "items": EXAMPLE_2_ITEMS}),
    ],
)
async def test_bad_bodies_are_the_framework_422(
    committing_client, async_session_maker, path_suffix, body
):
    """AC2: an issue without a version and a PUT without a version are the
    framework's 422 and nothing is written."""
    await _seed(async_session_maker)
    created = await _create(committing_client)
    before = await _snapshot(async_session_maker)
    method = "POST" if path_suffix else "PUT"

    resp = await _req(committing_client, method, f"{URL}/{created['id']}{path_suffix}", json=body)

    assert resp.status_code == 422
    assert "detail" in resp.json()
    assert await _snapshot(async_session_maker) == before


# --- Two-decimal strings ---


async def test_amounts_quantities_and_rates_are_two_decimal_strings(
    committing_client, async_session_maker
):
    """AC3: in the prefill, a created, read, listed, issued and copied
    quotation, every amount, quantity and rate is a two-decimal string and no
    value is a float, the deal's amount included."""
    await _seed(async_session_maker)
    body = _create_body(
        items=[{"description": "Sheet", "quantity": 2.5, "unit_price": 10}],
        discount=0,
        tax_rate=6.5,
    )
    created = _data(await _req(committing_client, "POST", URL, json=body))
    prefill = _data(
        await _req(committing_client, "GET", f"{URL}/prefill", params={"deal_id": DEAL_ID})
    )
    read = await _get(committing_client, created["id"])
    copied = _data(await _req(committing_client, "POST", f"{URL}/{created['id']}/copy"))
    issued = _data(await _issue(committing_client, created["id"], 1, update_deal_amount=True))
    listed = _data(await _req(committing_client, "GET", URL, params={"deal_id": DEAL_ID}))

    for payload in (created, prefill, read, copied, issued, listed):
        _assert_no_floats(payload)
        assert isinstance(payload["deal"]["amount"], str)
    assert prefill["deal"]["amount"] == "48000.00"
    assert issued["deal"]["amount"] == "25.00"
    for payload in (created, read, copied, issued):
        assert payload["items"][0]["quantity"] == "2.50"
        assert payload["items"][0]["unit_price"] == "10.00"
        assert payload["items"][0]["amount"] == "25.00"
        assert payload["tax_rate"] == "6.50"
        assert payload["discount"] == "0.00"
        assert payload["tax_amount"] == "1.63"
        assert payload["total"] == "26.63"
    assert all(isinstance(row["total"], str) for row in listed["quotations"])


# --- The PDF ---


async def test_pdf_headers_and_content(committing_client, async_session_maker, monkeypatch):
    """AC4: the PDF is application/pdf, an attachment named quotation-draft.pdf
    for a draft and by its number once issued, Cache-Control no-store, starts
    with %PDF-, and is drawn in a worker thread, not on the event loop's."""
    await _seed(async_session_maker)
    created = await _create(committing_client)
    threads = []
    real_build = quotations_router.build_quotation_pdf

    def _spy(content):
        threads.append(threading.get_ident())
        return real_build(content)

    monkeypatch.setattr(quotations_router, "build_quotation_pdf", _spy)
    before = await _snapshot(async_session_maker)

    draft = await _req(committing_client, "GET", f"{URL}/{created['id']}/pdf")

    assert draft.status_code == 200
    assert draft.headers["content-type"] == "application/pdf"
    assert draft.headers["content-disposition"] == 'attachment; filename="quotation-draft.pdf"'
    assert draft.headers["cache-control"] == "no-store"
    assert draft.content.startswith(b"%PDF-")
    assert "草稿 DRAFT" in _pdf_text(draft.content)
    assert await _snapshot(async_session_maker) == before

    assert (await _issue(committing_client, created["id"], 1)).status_code == 200
    issued = await _req(committing_client, "GET", f"{URL}/{created['id']}/pdf")

    number = f"CQ-{created['id']:05d}"
    assert issued.status_code == 200
    assert issued.headers["content-type"] == "application/pdf"
    assert issued.headers["content-disposition"] == f'attachment; filename="{number}.pdf"'
    assert issued.headers["cache-control"] == "no-store"
    assert issued.content.startswith(b"%PDF-")
    assert number in _pdf_text(issued.content)

    assert len(threads) == 2
    assert threading.get_ident() not in threads
