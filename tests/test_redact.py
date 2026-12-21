import pytest

from engine.redact import REDACTED, redact


@pytest.mark.parametrize(
    "value",
    [
        "sk_" + "live_" + "x" * 24,
        "sk-" + "a1" * 20,
        "gh" + "p_" + "a1" * 18,
        "AK" + "IA" + "A" * 16,
        "password='" + "p" * 12 + "'",
        "passwd: '" + "d" * 12 + "'",
        'secret: "' + "s" * 12 + '"',
        "api_key=" + "a1" * 12,
        "token: '" + "t" * 12 + "'",
        "Bearer " + "b" * 32,
        "-----BEGIN PRIVATE KEY-----\nfake-key-material\n-----END PRIVATE KEY-----",
        "C" * 16 + "9" * 16,
    ],
)
def test_redacts_secret_patterns(value):
    result = redact(value)

    assert REDACTED in result
    assert result != value


@pytest.mark.parametrize(
    "value",
    [
        "total_price = 42",
        "def average_price(prices):",
        'api_key = os.environ["API_KEY"]',
        "Traceback (most recent call last):",
        r"report_path = C:\work\A123456789012345678901234567890.json",
        "shop/cart.py",
        "a" * 40,
        "7" * 40,
        'message = "invalid token in request"',
    ],
)
def test_preserves_ordinary_text(value):
    assert redact(value) == value
