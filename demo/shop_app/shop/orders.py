"""Small order total helper for the demo application."""

from collections.abc import Iterable


def order_total(items: Iterable[dict[str, float]], tax_rate: float) -> float:
    """Return item prices after optional fractional discounts and tax."""
    subtotal = sum(
        item["price"] * (1 - item.get("discount", 0.0))
        for item in items
    )
    return round(subtotal * (1 + tax_rate), 2)
