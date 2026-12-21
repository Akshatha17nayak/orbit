RATES = {"silver": 0.05, "gold": 0.10}


def average_price(prices):
    return sum(prices) / len(prices)


def discount_rate(tier):
    return RATES[tier]