"""Two-decimal money values (docs/quotation.md 4.1).

`utils/response.py` turns a `Decimal` into a float and a JSON column cannot hold
one at all, so amounts, quantities and rates are stored and returned as the
strings made here.
"""

from decimal import ROUND_HALF_UP, Decimal

_CENT = Decimal("0.01")
_ZERO = Decimal("0.00")


def round_money(value: Decimal) -> Decimal:
    """`value` rounded half up to two decimals; a negative zero becomes 0.00."""
    rounded = value.quantize(_CENT, rounding=ROUND_HALF_UP)
    if rounded == 0:
        return _ZERO
    return rounded


def money_str(value: Decimal) -> str:
    """`value` as a two-decimal string, never in scientific notation."""
    return format(round_money(value), "f")
