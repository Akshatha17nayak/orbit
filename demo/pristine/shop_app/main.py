from shop.customers import Address, Customer, city_of
from shop.pricing import average_price, discount_rate


def main():
    customer = Customer(name="Asha", address=Address(city="Mangaluru"))
    prices = [499.0, 799.0]
    subtotal = sum(prices)
    discount = subtotal * discount_rate("gold")

    print(f"Customer: {customer.name} ({city_of(customer)})")
    print(f"Items: {len(prices)}")
    print(f"Average item price: {average_price(prices):.2f}")
    print(f"Subtotal: {subtotal:.2f}")
    print(f"Gold discount: {discount:.2f}")


if __name__ == "__main__":
    main()