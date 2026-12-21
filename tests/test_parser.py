from pathlib import Path

from engine.parser import parse_junit

FIXTURES = Path(__file__).parent / "fixtures"


def test_parse_zero_division(tmp_path: Path):
    (tmp_path / "shop").mkdir()
    (tmp_path / "shop" / "pricing.py").write_text(
        "def average_price(prices):\n    return sum(prices) / len(prices)\n",
        encoding="utf-8",
    )
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_pricing.py").write_text(
        "from shop.pricing import average_price\n"
        "def test_average_price_empty_cart():\n"
        "    assert average_price([]) == 0.0\n",
        encoding="utf-8",
    )

    bugs = parse_junit(str(FIXTURES / "zero_division.xml"), str(tmp_path))
    assert len(bugs) == 1
    bug = bugs[0]
    assert bug.category == "ZeroDivisionError"
    assert bug.severity == "high"
    assert bug.file == "shop/pricing.py"
    assert bug.line == 3
    assert bug.function == "average_price"
    assert bug.test_id == "tests/test_pricing.py::test_average_price_empty_cart"
    assert bug.status == "reproduced"
    assert "shop/pricing.py" in bug.related_files


def test_parse_assertion_uses_test_frame_and_imports(tmp_path: Path):
    (tmp_path / "shop").mkdir()
    (tmp_path / "shop" / "customers.py").write_text(
        "def is_eligible(age):\n    return age > 18\n",
        encoding="utf-8",
    )
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_customers.py").write_text(
        "from shop.customers import is_eligible\n"
        "def test_eligible_at_18():\n"
        "    assert is_eligible(18) is True\n",
        encoding="utf-8",
    )

    bugs = parse_junit(str(FIXTURES / "assertion_failure.xml"), str(tmp_path))
    assert len(bugs) == 1
    bug = bugs[0]
    assert bug.category == "AssertionError"
    assert bug.severity == "medium"
    assert bug.file == "tests/test_customers.py"
    assert bug.line == 6
    assert bug.function == "test_eligible_at_18"
    assert "shop/customers.py" in bug.related_files


def test_parse_all_passing(tmp_path: Path):
    bugs = parse_junit(str(FIXTURES / "all_passing.xml"), str(tmp_path))
    assert bugs == []
