from io import StringIO

from shop.shipping import estimate


def test_estimate_known_pincode():
    assert estimate("560001") == 49


def test_estimate_reads_matching_rate(monkeypatch):
    monkeypatch.setattr(
        "builtins.open",
        lambda *args, **kwargs: StringIO("pincode,price\n560001,49\n"),
    )

    assert estimate("560001") == 49