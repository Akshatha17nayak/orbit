from dataclasses import dataclass


@dataclass
class Address:
    city: str


@dataclass
class Customer:
    name: str
    address: Address | None = None


def city_of(customer):
    return customer.address.city


def is_eligible(age):
    return age > 18