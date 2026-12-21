from shop.cart import last_item


def test_last_item():
    assert last_item([1, 2, 3]) == 3