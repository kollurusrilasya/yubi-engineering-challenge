import math

import pytest
from hypothesis import given
from hypothesis import strategies as st

from apms.domain.money import (
    InvalidPriceError,
    notional_paise,
    qty_for_notional,
    rupees_to_paise,
)

prices = st.floats(min_value=1e-3, max_value=1e6, allow_nan=False, allow_infinity=False)
budgets = st.integers(min_value=0, max_value=10**13)


def test_known_values():
    assert notional_paise(1_000_000, 100.0) == 10_000          # 1 unit @ ₹100 = 10,000 paise
    assert notional_paise(2_500_000, 12.34) == 3_085           # 2.5 × 12.34 = ₹30.85
    assert qty_for_notional(10_000, 100.0) == 1_000_000


def test_round_half_even():
    assert rupees_to_paise("0.015") == 2   # 1.5 paise -> 2
    assert rupees_to_paise("0.025") == 2   # 2.5 paise -> 2 (banker's rounding)
    assert notional_paise(5, 1.0) == 0     # 0.0005 paise -> 0


@given(budgets, prices)
def test_buy_never_exceeds_budget(budget, price):
    q = qty_for_notional(budget, price)
    assert q >= 0
    assert notional_paise(q, price) <= budget


@given(budgets, prices)
def test_qty_is_maximal(budget, price):
    q = qty_for_notional(budget, price)
    # one more micro-unit must cost strictly more than the budget in exact arithmetic
    assert (q + 1) * price / 10_000 > budget - 1e-6 * max(1, budget)


@given(st.integers(min_value=0, max_value=10**12), st.integers(min_value=0, max_value=10**12), prices)
def test_notional_monotone(q1, q2, price):
    a, b = sorted((q1, q2))
    assert notional_paise(a, price) <= notional_paise(b, price)


@pytest.mark.parametrize("bad", [0.0, -1.0, math.nan, math.inf, -math.inf, True, "1"])
def test_invalid_prices_rejected(bad):
    with pytest.raises((InvalidPriceError, TypeError)):
        notional_paise(1, bad)


def test_type_safety():
    with pytest.raises(TypeError):
        notional_paise(1.5, 10.0)  # quantities must be integers
    with pytest.raises(ValueError):
        qty_for_notional(-1, 10.0)
