"""GET and PUT /api/company-profile, its request model, `utils/money.py` and
`utils/text.one_line`.

docs/quotation.md 3.2, 4.1 to 4.3 and section 11. Every request goes through
`committing_client`, which commits like the real `get_db` even when the router
answers with an error, so anything written before a refusal would be stored and
show up here. AC numbers are those of CRM-TASK-147.
"""

from decimal import Decimal

import pytest
import pytest_asyncio
from sqlalchemy import func, select

from app.database import get_db
from app.main import app
from app.models.setting import Setting
from app.services import company_profile_service
from app.utils.money import money_str, round_money
from app.utils.text import one_line
from tests._people import ADMIN, BOSS, REP, logged_in_as, seed_people

URL = "/api/company-profile"
BLANK = {
    "name": "",
    "address": "",
    "phone": "",
    "email": "",
    "sst_no": "",
    "default_tax_rate": "0.00",
    "default_terms": "",
}
FULL = {
    "name": "Acuven Roofing Sdn Bhd",
    "address": "12 Jalan Ampang, Kuala Lumpur",
    "phone": "+60 3-1234 5678",
    "email": "sales@acuven.example",
    "sst_no": "W10-1234-56789012",
    "default_tax_rate": "8.00",
    "default_terms": "Payment within 30 days.\nPrices in RM.",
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


async def _get(client, user=REP):
    with logged_in_as(user):
        return await client.get(URL)


async def _put(client, body, user=ADMIN):
    with logged_in_as(user):
        return await client.put(URL, json=body)


async def _put_raw(client, raw: bytes, user=ADMIN):
    with logged_in_as(user):
        return await client.put(URL, content=raw, headers={"Content-Type": "application/json"})


async def _stored(session_maker):
    """The JSON stored under the key, or None without a row."""
    async with session_maker() as session:
        row = await session.get(Setting, company_profile_service.COMPANY_PROFILE_KEY)
        return None if row is None else row.value


async def _row_count(session_maker) -> int:
    async with session_maker() as session:
        return (await session.execute(select(func.count(Setting.key)))).scalar_one()


def _data(resp) -> dict:
    payload = resp.json()
    assert payload["success"] is True
    assert payload["message"] == "OK"
    return payload["data"]


# --- Reading and writing ---


@pytest.mark.parametrize("user", [ADMIN, BOSS, REP])
async def test_never_filled_in_reads_blank_for_everyone(
    committing_client, async_session_maker, user
):
    """AC1: logged in with any role, GET before anything is saved is 200 in the
    success envelope, every text an empty string and the tax rate 0.00; reading
    does not create the row."""
    await seed_people(async_session_maker)

    resp = await _get(committing_client, user)

    assert resp.status_code == 200, resp.text
    assert _data(resp) == BLANK
    assert await _stored(async_session_maker) is None


async def test_put_then_read_back(committing_client, async_session_maker):
    """AC1 and AC3: an admin's PUT returns what was stored in the success
    envelope; every role reads the same back; the JSON column holds the tax rate
    as a string."""
    await seed_people(async_session_maker)

    resp = await _put(committing_client, FULL)

    assert resp.status_code == 200, resp.text
    assert _data(resp) == FULL
    assert await _stored(async_session_maker) == FULL
    for user in (ADMIN, BOSS, REP):
        assert _data(await _get(committing_client, user)) == FULL


async def test_second_put_replaces_the_whole_profile(committing_client, async_session_maker):
    """AC1: PUT replaces the whole profile: fields left out of the second one go
    back to empty and 0.00, and there is still one row."""
    await seed_people(async_session_maker)
    assert (await _put(committing_client, FULL)).status_code == 200

    resp = await _put(committing_client, {"name": "  New Name  "})

    assert resp.status_code == 200, resp.text
    expected = {**BLANK, "name": "New Name"}
    assert _data(resp) == expected
    assert _data(await _get(committing_client)) == expected
    assert await _stored(async_session_maker) == expected
    assert await _row_count(async_session_maker) == 1


async def test_name_only_stores_empty_strings_and_a_string_rate(
    committing_client, async_session_maker
):
    """AC2 and AC3: with only the name, the other texts are empty strings and the
    tax rate 0.00; the JSON column stores the rate as the string "0.00"."""
    await seed_people(async_session_maker)

    resp = await _put(committing_client, {"name": "Only Name"})

    assert resp.status_code == 200, resp.text
    stored = await _stored(async_session_maker)
    assert stored == {**BLANK, "name": "Only Name"}
    assert isinstance(stored["default_tax_rate"], str)
    assert stored["default_tax_rate"] == "0.00"


async def test_unknown_keys_are_ignored(committing_client, async_session_maker):
    """AC2: keys the model does not know are not stored."""
    await seed_people(async_session_maker)

    resp = await _put(committing_client, {"name": "A", "logo": "x.png"})

    assert resp.status_code == 200, resp.text
    assert set(await _stored(async_session_maker)) == set(BLANK)


# --- Who may read and write ---


@pytest.mark.parametrize("user", [BOSS, REP])
async def test_put_by_manager_or_sales_is_the_existing_403(
    committing_client, async_session_maker, user
):
    """AC1: a manager or a sales rep gets the existing role 403 and nothing is
    stored, neither the first time nor over an existing profile."""
    await seed_people(async_session_maker)

    resp = await _put(committing_client, FULL, user)

    assert resp.status_code == 403
    assert resp.json() == {"detail": "Permission denied"}
    assert await _stored(async_session_maker) is None

    assert (await _put(committing_client, {"name": "Kept"})).status_code == 200
    resp = await _put(committing_client, FULL, user)
    assert resp.status_code == 403
    assert (await _stored(async_session_maker))["name"] == "Kept"


async def test_not_logged_in_is_refused_by_the_existing_login_check(
    committing_client, async_session_maker
):
    """AC1: without a token GET and PUT are 403, with an invalid one 401, as the
    existing login check answers; nothing is stored."""
    await seed_people(async_session_maker)

    assert (await committing_client.get(URL)).status_code == 403
    assert (await committing_client.put(URL, json=FULL)).status_code == 403
    bad = {"Authorization": "Bearer not-a-token"}
    assert (await committing_client.get(URL, headers=bad)).status_code == 401
    assert (await committing_client.put(URL, json=FULL, headers=bad)).status_code == 401
    assert await _stored(async_session_maker) is None


# --- The request model ---


@pytest.mark.parametrize(
    "rate",
    [
        "18.505",
        18.505,
        "-1",
        -0.01,
        "100.01",
        101,
        "1e3",
        "abc",
        "",
        None,
        "NaN",
        "Infinity",
    ],
)
async def test_bad_tax_rate_is_a_422(committing_client, async_session_maker, rate):
    """AC2: the tax rate is 0 to 100 with at most two decimals; three decimals,
    a negative, over 100, not a number, empty or null is the framework's 422 and
    nothing is stored."""
    await seed_people(async_session_maker)

    resp = await _put(committing_client, {"name": "A", "default_tax_rate": rate})

    assert resp.status_code == 422
    assert await _stored(async_session_maker) is None


@pytest.mark.parametrize(
    "rate, stored",
    [
        ("8", "8.00"),
        (8, "8.00"),
        (6.5, "6.50"),
        ("0", "0.00"),
        ("100", "100.00"),
        ("100.00", "100.00"),
        ("10.500", "10.50"),
        ("7.25", "7.25"),
        ("1e1", "10.00"),
        ("-0.00", "0.00"),
        (-0.0, "0.00"),
    ],
)
async def test_tax_rate_accepted_as_string_or_number(
    committing_client, async_session_maker, rate, stored
):
    """AC2 and AC3: a string or a number in range is accepted; "1e1" is stored
    as 10.00 and "-0.00" as 0.00, in the JSON column and the response alike."""
    await seed_people(async_session_maker)

    resp = await _put(committing_client, {"name": "A", "default_tax_rate": rate})

    assert resp.status_code == 200, resp.text
    assert _data(resp)["default_tax_rate"] == stored
    assert (await _stored(async_session_maker))["default_tax_rate"] == stored


@pytest.mark.parametrize("raw, stored", [(b"1e1", "10.00"), (b"-0.00", "0.00"), (b"-0", "0.00")])
async def test_tax_rate_as_a_json_number_literal(
    committing_client, async_session_maker, raw, stored
):
    """AC2 and AC3: the JSON numbers 1e1 and -0.00 (sent as written, not
    re-encoded by the test client) are stored as 10.00 and 0.00."""
    await seed_people(async_session_maker)

    resp = await _put_raw(committing_client, b'{"name": "A", "default_tax_rate": ' + raw + b"}")

    assert resp.status_code == 200, resp.text
    assert (await _stored(async_session_maker))["default_tax_rate"] == stored


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"name": ""},
        {"name": "   "},
        {"name": " \n\t "},
        {"name": None},
        {"name": 5},
        {"name": "A", "address": None},
        {"name": "A", "phone": None},
        {"name": "A", "email": None},
        {"name": "A", "sst_no": None},
        {"name": "A", "default_terms": None},
    ],
)
async def test_missing_blank_or_null_is_a_422(committing_client, async_session_maker, body):
    """AC2: the name is required and only whitespace counts as empty; null for
    any field is a 422; nothing is stored."""
    await seed_people(async_session_maker)

    resp = await _put(committing_client, body)

    assert resp.status_code == 422
    assert await _stored(async_session_maker) is None


@pytest.mark.parametrize(
    "field, limit",
    [
        ("name", 100),
        ("address", 300),
        ("phone", 50),
        ("email", 100),
        ("sst_no", 50),
        ("default_terms", 1000),
    ],
)
async def test_lengths_are_counted_after_trimming(
    committing_client, async_session_maker, field, limit
):
    """AC2: one character over the 3.2 limit is a 422 and nothing is stored;
    exactly the limit with whitespace around it fits and is stored trimmed."""
    await seed_people(async_session_maker)
    body = {"name": "A"}

    too_long = await _put(committing_client, {**body, field: "字" * (limit + 1)})
    assert too_long.status_code == 422
    assert await _stored(async_session_maker) is None

    fits = await _put(committing_client, {**body, field: "  " + "字" * limit + " \n "})
    assert fits.status_code == 200, fits.text
    assert (await _stored(async_session_maker))[field] == "字" * limit


async def test_address_is_one_line_and_terms_keep_newlines(committing_client, async_session_maker):
    """AC2: newlines and runs of whitespace in the address become one space;
    the terms are only trimmed and keep their newlines; other text is trimmed."""
    await seed_people(async_session_maker)
    body = {
        "name": "  Acuven \n Roofing  ",
        "address": "  12 Jalan Ampang,\r\n\n  50450   Kuala Lumpur \t ",
        "phone": "  +60 3-1234 5678 ",
        "email": " sales@acuven.example ",
        "sst_no": " W10 ",
        "default_terms": "\n  1. Payment within 30 days.\n\n2.  Prices in RM.  \n",
    }

    resp = await _put(committing_client, body)

    assert resp.status_code == 200, resp.text
    stored = await _stored(async_session_maker)
    assert stored["name"] == "Acuven \n Roofing"
    assert stored["address"] == "12 Jalan Ampang, 50450 Kuala Lumpur"
    assert stored["phone"] == "+60 3-1234 5678"
    assert stored["email"] == "sales@acuven.example"
    assert stored["sst_no"] == "W10"
    assert stored["default_terms"] == "1. Payment within 30 days.\n\n2.  Prices in RM."
    assert _data(resp) == stored


async def test_address_length_is_counted_after_making_it_one_line(
    committing_client, async_session_maker
):
    """AC2: the address is made one line before its length is checked: 300
    characters once the run of whitespace is one space fit, 301 do not."""
    await seed_people(async_session_maker)

    fits = await _put(committing_client, {"name": "A", "address": "a" * 149 + "\n \n" + "b" * 150})
    assert fits.status_code == 200, fits.text
    assert (await _stored(async_session_maker))["address"] == "a" * 149 + " " + "b" * 150

    too_long = await _put(
        committing_client, {"name": "B", "address": "a" * 150 + "\n \n" + "b" * 150}
    )
    assert too_long.status_code == 422
    assert (await _stored(async_session_maker))["name"] == "A"


# --- The service's two readers ---


async def test_service_reads_the_profile_and_the_seller_fields(
    committing_client, async_session_maker
):
    """AC5: the service reads the whole profile and the five fields an issued
    quotation copies (name, address, phone, email, sst_no, not the tax rate or
    terms), blank before anything is saved."""
    await seed_people(async_session_maker)
    async with async_session_maker() as session:
        assert await company_profile_service.get_company_profile(session) == BLANK
        assert await company_profile_service.get_seller(session) == {
            "name": "",
            "address": "",
            "phone": "",
            "email": "",
            "sst_no": "",
        }

    assert (await _put(committing_client, FULL)).status_code == 200

    async with async_session_maker() as session:
        assert await company_profile_service.get_company_profile(session) == FULL
        assert await company_profile_service.get_seller(session) == {
            "name": FULL["name"],
            "address": FULL["address"],
            "phone": FULL["phone"],
            "email": FULL["email"],
            "sst_no": FULL["sst_no"],
        }


async def test_other_settings_keys_are_left_alone(committing_client, async_session_maker):
    """AC1: writing the profile touches only its own key."""
    await seed_people(async_session_maker)
    async with async_session_maker() as session:
        session.add(Setting(key="other", value={"keep": True}))
        await session.commit()

    assert (await _put(committing_client, FULL)).status_code == 200

    async with async_session_maker() as session:
        assert (await session.get(Setting, "other")).value == {"keep": True}
    assert await _row_count(async_session_maker) == 2


# --- utils/money.py ---


@pytest.mark.parametrize(
    "value, rounded",
    [
        ("0.005", "0.01"),
        ("0.004", "0.00"),
        ("0.165", "0.17"),
        ("2.675", "2.68"),
        ("-1.005", "-1.01"),
        ("-0.004", "0.00"),
        ("-0.005", "-0.01"),
        ("-0", "0.00"),
        ("-0.00", "0.00"),
        ("1E+1", "10.00"),
        ("1E-7", "0.00"),
        ("12", "12.00"),
        ("9999999999.995", "10000000000.00"),
    ],
)
def test_round_money(value, rounded):
    """AC3: half up to two decimals, a negative zero becomes 0.00."""
    result = round_money(Decimal(value))
    assert result == Decimal(rounded)
    assert result.as_tuple().exponent == -2
    assert not (result == 0 and result.is_signed())


@pytest.mark.parametrize(
    "value, text",
    [
        ("1E+1", "10.00"),
        ("1E+10", "10000000000.00"),
        ("1E-7", "0.00"),
        ("-0.00", "0.00"),
        ("-0.001", "0.00"),
        ("18.505", "18.51"),
        ("12345678901.234", "12345678901.23"),
        ("8", "8.00"),
    ],
)
def test_money_str(value, text):
    """AC3: a two-decimal string, never scientific notation or "-0.00"."""
    assert money_str(Decimal(value)) == text


# --- utils/text.one_line ---


@pytest.mark.parametrize(
    "text, limit, expected",
    [
        (None, None, ""),
        ("", None, ""),
        ("   \n\t ", None, ""),
        ("  a\n\n b\t\tc  ", None, "a b c"),
        ("x" * 1000, None, "x" * 1000),
        ("ab cd", 3, "ab"),
        ("ab cd", 2, "ab"),
        ("ab cd", 5, "ab cd"),
        ("ab cd", 50, "ab cd"),
        ("ab\n\ncd", 4, "ab c"),
        ("abc", 0, ""),
        (None, 10, ""),
    ],
)
def test_one_line(text, limit, expected):
    """AC4: whitespace runs become one space and the ends are trimmed; the limit
    is optional, and with one no trailing space is left after cutting."""
    if limit is None:
        assert one_line(text) == expected
    assert one_line(text, limit) == expected
