"""The one calculation of a quotation's amounts (docs/quotation.md 4.1).

Only `Decimal`, each step rounded half up to the cent:

1. each line's amount = quantity x unit price;
2. subtotal = the line amounts added up;
3. tax = (subtotal - discount) x tax rate / 100;
4. total = subtotal - discount + tax.

The request models call it to check the subtotal limit and the discount, the
business functions to get what is stored. Totals sent by the page are never
read. The inputs are expected already checked and made two decimals.
"""

from dataclasses import dataclass
from decimal import Decimal
from typing import Iterable

from app.utils.money import round_money

_HUNDRED = Decimal("100")


@dataclass(frozen=True)
class QuotationTotals:
    amounts: tuple[Decimal, ...]
    subtotal: Decimal
    discount: Decimal
    tax_amount: Decimal
    total: Decimal


def calculate(
    lines: Iterable[tuple[Decimal, Decimal]], discount: Decimal, tax_rate: Decimal
) -> QuotationTotals:
    """`lines` are (quantity, unit price) pairs; `tax_rate` is a percentage."""
    amounts = tuple(round_money(quantity * unit_price) for quantity, unit_price in lines)
    subtotal = round_money(sum(amounts, Decimal("0")))
    discount = round_money(discount)
    tax_amount = round_money((subtotal - discount) * tax_rate / _HUNDRED)
    total = round_money(subtotal - discount + tax_amount)
    return QuotationTotals(
        amounts=amounts,
        subtotal=subtotal,
        discount=discount,
        tax_amount=tax_amount,
        total=total,
    )
