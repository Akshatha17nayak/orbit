import pytest

from shop.orders import order_total
from shop.settings import TAX_RATE


def test_order_total_applies_tax():
    assert order_total([{"price": 100.0}, {"price": 50.0}], TAX_RATE) == pytest.approx(177.0)


def test_empty_order_total_is_zero():
    assert order_total([], TAX_RATE) == 0.0


def test_order_total_applies_discount_before_tax():
    assert order_total([{"price": 100.0, "discount": 0.1}], TAX_RATE) == pytest.approx(106.2)
