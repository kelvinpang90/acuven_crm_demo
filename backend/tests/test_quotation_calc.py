"""CRM-TASK-148: the quotation calculation and the draft request models.

docs/quotation.md 4.1 and section 11 items 6 and 11; examples 2, 3 and 12. AC1
is the calculation (`quotation_calc.calculate`), AC2 the request models.
"""

from decimal import Decimal

import pytest
from pydantic import ValidationError

from app.schemas.quotation import QuotationCreate, QuotationItemIn, QuotationUpdate
from app.services.quotation_calc import calculate

D = Decimal


def _item(**overrides) -> dict:
    return {"description": "Roof sheet", "quantity": "1", "unit_price": "10.00", **overrides}


def _body(**overrides) -> dict:
    return {"deal_id": "d-roof", "customer_name": "Jason Lee", "items": [_item()], **overrides}


def _create(**overrides) -> QuotationCreate:
    return QuotationCreate.model_validate(_body(**overrides))


def _rejected(**overrides) -> None:
    with pytest.raises(ValidationError):
        _create(**overrides)


# --- The calculation (4.1) ---


def test_example_2_every_number_matches():
    """AC1: example 2, line by line, subtotal, tax on subtotal less discount, total."""
    totals = calculate(
        [(D("420.00"), D("18.50")), (D("420.00"), D("62.00")), (D("36.00"), D("85.00"))],
        D("870.00"),
        D("8.00"),
    )
    assert totals.amounts == (D("7770.00"), D("26040.00"), D("3060.00"))
    assert totals.subtotal == D("36870.00")
    assert totals.discount == D("870.00")
    assert totals.tax_amount == D("2880.00")
    assert totals.total == D("38880.00")


def test_example_3_line_rounds_up_and_tax_rounds_down():
    """AC1: example 3, 0.165 becomes 0.17, the tax 0.0102 becomes 0.01, total 0.18."""
    totals = calculate([(D("0.33"), D("0.50"))], D("0.00"), D("6.00"))
    assert totals.amounts == (D("0.17"),)
    assert totals.subtotal == D("0.17")
    assert totals.tax_amount == D("0.01")
    assert totals.total == D("0.18")


def test_half_a_cent_of_tax_rounds_up():
    """AC1: half up at each step, 0.50 x 1% = 0.005 is 0.01."""
    totals = calculate([(D("1.00"), D("0.50"))], D("0.00"), D("1.00"))
    assert totals.tax_amount == D("0.01")
    assert totals.total == D("0.51")


def test_tax_is_on_the_rounded_subtotal_less_discount():
    """AC1: the tax is taken from the rounded line amounts, after the discount."""
    totals = calculate([(D("0.33"), D("0.50")), (D("0.33"), D("0.50"))], D("0.04"), D("50.00"))
    assert totals.amounts == (D("0.17"), D("0.17"))
    assert totals.subtotal == D("0.34")
    assert totals.tax_amount == D("0.15")
    assert totals.total == D("0.45")


def test_no_tax_and_full_discount_give_zero():
    """AC1: a 0 rate gives no tax; a discount of the whole subtotal gives 0.00, not -0.00."""
    totals = calculate([(D("2.00"), D("5.00"))], D("10.00"), D("0.00"))
    assert (totals.tax_amount, totals.total) == (D("0.00"), D("0.00"))
    assert str(totals.total) == "0.00"


def test_only_decimals_come_out():
    """AC1: every result is a Decimal with two places."""
    totals = calculate([(D("3.00"), D("1.10"))], D("0.00"), D("8.00"))
    values = [*totals.amounts, totals.subtotal, totals.discount, totals.tax_amount, totals.total]
    assert all(isinstance(v, Decimal) and v.as_tuple().exponent == -2 for v in values)


# --- Request models (4.1, section 11 items 6 and 11) ---


def test_defaults_for_what_is_not_sent():
    """AC2: discount and tax 0, 30 days, empty texts and unit; two decimals."""
    body = _create()
    assert (body.discount, body.tax_rate, body.validity_days) == (D("0.00"), D("0.00"), 30)
    assert (body.customer_company, body.customer_address, body.terms) == ("", "", "")
    assert body.items[0].unit == ""
    assert str(body.items[0].quantity) == "1.00"
    assert str(body.items[0].unit_price) == "10.00"


@pytest.mark.parametrize(
    "raw, expected",
    [("420", "420.00"), (420, "420.00"), (18.5, "18.50"), ("18.500", "18.50"), ("1e1", "10.00")],
)
def test_numbers_as_strings_or_numbers_become_two_decimals(raw, expected):
    """AC2: a string or a number is taken and made two decimals."""
    item = QuotationItemIn.model_validate(_item(quantity=raw, unit_price=raw))
    assert str(item.quantity) == expected
    assert str(item.unit_price) == expected


def test_json_numbers_are_taken():
    """AC2: JSON numbers, not only strings."""
    item = QuotationItemIn.model_validate_json(
        '{"description": "x", "quantity": 420, "unit_price": 18.50}'
    )
    assert (str(item.quantity), str(item.unit_price)) == ("420.00", "18.50")


@pytest.mark.parametrize("raw", ["-0.00", "-0", -0.0])
def test_negative_zero_is_zero(raw):
    """AC2 (section 11 item 11): -0.00 is 0.00 for the discount, the rate and the price."""
    body = _create(discount=raw, tax_rate=raw, items=[_item(unit_price=raw)])
    assert [str(v) for v in (body.discount, body.tax_rate, body.items[0].unit_price)] == [
        "0.00",
        "0.00",
        "0.00",
    ]


def test_texts_are_trimmed_and_made_one_line_but_terms_keep_newlines():
    """AC2: trimmed first; the address and descriptions are one line, the terms
    keep their newlines."""
    body = _create(
        customer_name="  Jason Lee \n",
        customer_company="  Lee Roofing  ",
        customer_address=" Lot 7,\n\nJalan   Ampang\r\n KL ",
        terms="  50% deposit.\nBalance on completion.  \n",
        items=[_item(description=" Roof \n sheet ", unit="  pcs ")],
    )
    assert body.customer_name == "Jason Lee"
    assert body.customer_company == "Lee Roofing"
    assert body.customer_address == "Lot 7, Jalan Ampang KL"
    assert body.terms == "50% deposit.\nBalance on completion."
    assert (body.items[0].description, body.items[0].unit) == ("Roof sheet", "pcs")


def test_lengths_count_after_trimming():
    """AC2: limits are counted after trimming and making one line; exactly at the limit is fine."""
    body = _create(
        customer_name=" " + "n" * 100 + " ",
        customer_company="c" * 200,
        customer_address="a" * 150 + "\n\n\n" + "b" * 149,
        terms="t" * 1000,
        items=[_item(description="d" * 300, unit="u" * 20)],
    )
    assert len(body.customer_name) == 100
    assert len(body.customer_address) == 300


@pytest.mark.parametrize(
    "overrides",
    [
        {"customer_name": "n" * 101},
        {"customer_company": "c" * 201},
        {"customer_address": "a" * 301},
        {"terms": "t" * 1001},
        {"items": [_item(description="d" * 301)]},
        {"items": [_item(unit="u" * 21)]},
    ],
)
def test_too_long_texts_are_rejected(overrides):
    """AC2: one character over each limit of 4.1 and 3.1."""
    _rejected(**overrides)


@pytest.mark.parametrize("name", ["", "   ", "\n\t"])
def test_customer_name_is_required(name):
    """AC2: the customer name must have something besides whitespace."""
    _rejected(customer_name=name)


def test_missing_name_or_items_is_rejected():
    """AC2: the customer name and items have no default."""
    body = _body()
    for key in ("customer_name", "items"):
        with pytest.raises(ValidationError):
            QuotationCreate.model_validate({k: v for k, v in body.items() if k != key})


@pytest.mark.parametrize("field", ["terms", "customer_company", "customer_address", "discount"])
def test_null_is_rejected(field):
    """AC2: not sending takes the default; sending null does not."""
    _rejected(**{field: None})


@pytest.mark.parametrize("description", ["", "  ", "\n"])
def test_item_description_is_required(description):
    """AC2: a line needs a description."""
    _rejected(items=[_item(description=description)])


def test_one_to_fifty_lines():
    """AC2: no lines or 51 lines are refused; 1 and 50 are fine."""
    _rejected(items=[])
    _rejected(items=[_item()] * 51)
    assert len(_create(items=[_item()] * 50).items) == 50


@pytest.mark.parametrize(
    "quantity", ["0", "0.00", "-0.00", "-1", "0.001", "1000000", "999999.991", "abc", "NaN", "1e30"]
)
def test_bad_quantities(quantity):
    """AC2: the quantity is more than 0, at most 999,999.99, two decimals, a number."""
    _rejected(items=[_item(quantity=quantity)])


@pytest.mark.parametrize("unit_price", ["-0.01", "10000000", "1.005", "Infinity", "", "1e-3"])
def test_bad_unit_prices(unit_price):
    """AC2: the unit price is 0 to 9,999,999.99 with two decimals."""
    _rejected(items=[_item(unit_price=unit_price)])


def test_quantity_and_price_at_their_limits():
    """AC2: 0.01 and 999,999.99 for the quantity, 0 and 9,999,999.99 for the price."""
    for quantity, unit_price in (("0.01", "0"), ("999999.99", "0.01"), ("1", "9999999.99")):
        _create(items=[_item(quantity=quantity, unit_price=unit_price)])


@pytest.mark.parametrize("tax_rate", ["-0.01", "100.01", "8.125", "NaN"])
def test_bad_tax_rates(tax_rate):
    """AC2: 0 to 100 with two decimals."""
    _rejected(tax_rate=tax_rate)


def test_tax_rate_at_its_limits():
    """AC2: 0 and 100 are taken."""
    assert _create(tax_rate="100").tax_rate == D("100.00")
    assert _create(tax_rate=0).tax_rate == D("0.00")


@pytest.mark.parametrize("days", [0, 366, -1, "abc", 1.5])
def test_bad_validity_days(days):
    """AC2: 1 to 365 whole days."""
    _rejected(validity_days=days)


def test_validity_days_at_its_limits():
    """AC2: 1 and 365 are taken."""
    assert _create(validity_days=1).validity_days == 1
    assert _create(validity_days=365).validity_days == 365


@pytest.mark.parametrize("discount", ["-0.01", "10.01", "1.005", "1e30", "abc"])
def test_example_12_discount_over_the_subtotal_or_bad_is_rejected(discount):
    """AC1 and AC2: example 12, more than the subtotal (10.00 here), negative,
    three places, huge or not a number is refused."""
    _rejected(discount=discount)


def test_discount_up_to_the_subtotal_is_taken():
    """AC1 and AC2: a discount equal to the computed subtotal is fine."""
    body = _create(items=[_item(quantity="0.33", unit_price="0.50")], discount="0.17")
    assert body.discount == D("0.17")


def test_subtotal_limit_uses_the_computed_subtotal():
    """AC1 and AC2: 9,999,999,999.99 is the largest subtotal; one cent more is refused."""
    top = _item(quantity="1000", unit_price="9999999.99")
    _create(items=[top, _item(quantity="1", unit_price="9.99")])
    _rejected(items=[top, _item(quantity="1", unit_price="10.00")])
    _rejected(items=[_item(quantity="999999.99", unit_price="9999999.99")])


def test_totals_sent_along_are_ignored():
    """AC2: subtotal, total, tax and line amounts in the body are not read."""
    body = _create(
        subtotal="1.00",
        tax_amount="1.00",
        total="1.00",
        items=[_item(amount="999.00")],
        discount="10.00",
    )
    assert not hasattr(body, "total")
    assert not hasattr(body.items[0], "amount")


def test_create_needs_deal_id_and_update_needs_version():
    """AC2: creating carries deal_id, replacing carries version."""
    body = _body()
    with pytest.raises(ValidationError):
        QuotationCreate.model_validate({k: v for k, v in body.items() if k != "deal_id"})
    with pytest.raises(ValidationError):
        QuotationUpdate.model_validate({k: v for k, v in body.items() if k != "deal_id"})
    update = QuotationUpdate.model_validate({**body, "version": 3})
    assert update.version == 3
