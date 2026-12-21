from shop.pricing import average_price, discount_rate


def test_average_price_empty_cart():
    assert average_price([]) == 0.0


def test_average_price_with_items():
    assert average_price([2.0, 4.0, 6.0]) == 4.0


def test_discount_unknown_tier():
    assert discount_rate("new") == 0.0


def test_discount_gold_tier():
    assert discount_rate("gold") == 0.10