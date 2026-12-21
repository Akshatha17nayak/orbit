from shop.customers import Address, Customer, city_of, is_eligible


def test_city_without_address():
    assert city_of(Customer(name="A")) == "Unknown"


def test_city_with_address():
    assert city_of(Customer(name="A", address=Address(city="Mangaluru"))) == "Mangaluru"


def test_eligible_at_18():
    assert is_eligible(18) is True


def test_eligible_at_30():
    assert is_eligible(30) is True