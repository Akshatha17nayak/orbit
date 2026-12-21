import json
from pathlib import Path

import pytest

import engine.fixer as fixer_mod
from engine.fixer import FixError, propose_fix
from engine.models import Bug


def _make_project(tmp_path: Path) -> Bug:
    (tmp_path / "shop").mkdir()
    (tmp_path / "shop" / "pricing.py").write_text(
        "def average_price(prices):\n    return sum(prices) / len(prices)\n",
        encoding="utf-8",
    )
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_pricing.py").write_text(
        "from shop.pricing import average_price\n"
        "def test_avg():\n"
        "    assert average_price([]) == 0.0\n",
        encoding="utf-8",
    )
    return Bug(
        category="ZeroDivisionError",
        severity="high",
        file="shop/pricing.py",
        line=2,
        function="average_price",
        test_id="tests/test_pricing.py::test_avg",
        message="division by zero",
        trace="shop/pricing.py:2: in average_price\nE   ZeroDivisionError",
        related_files=["shop/pricing.py"],
        status="reproduced",
    )


def test_valid_reply(monkeypatch, tmp_path: Path):
    bug = _make_project(tmp_path)
    payload = json.dumps(
        {
            "root_cause": "empty list",
            "severity": "high",
            "confidence": 0.9,
            "edits": [
                {
                    "file": "shop/pricing.py",
                    "old": "return sum(prices) / len(prices)",
                    "new": "return 0.0 if not prices else sum(prices) / len(prices)",
                }
            ],
            "design_note": "safe default",
        }
    )
    monkeypatch.setattr(fixer_mod, "complete", lambda system, user: payload)
    proposal = propose_fix(bug, str(tmp_path))
    assert proposal.confidence == 0.9
    assert len(proposal.edits) == 1


def test_fenced_reply(monkeypatch, tmp_path: Path):
    bug = _make_project(tmp_path)
    payload = "```json\n" + json.dumps(
        {
            "root_cause": "empty list",
            "severity": "high",
            "confidence": 0.8,
            "edits": [{"file": "shop/pricing.py", "old": "a", "new": "b"}],
            "design_note": "note",
        }
    ) + "\n```"
    monkeypatch.setattr(fixer_mod, "complete", lambda system, user: payload)
    proposal = propose_fix(bug, str(tmp_path))
    assert proposal.edits[0]["file"] == "shop/pricing.py"


def test_invalid_json_then_valid_retry(monkeypatch, tmp_path: Path):
    bug = _make_project(tmp_path)
    responses = iter(
        [
            "not json at all",
            json.dumps(
                {
                    "root_cause": "empty list",
                    "severity": "high",
                    "confidence": 0.75,
                    "edits": [{"file": "shop/pricing.py", "old": "a", "new": "b"}],
                    "design_note": "recovered",
                }
            ),
        ]
    )
    monkeypatch.setattr(fixer_mod, "complete", lambda system, user: next(responses))
    proposal = propose_fix(bug, str(tmp_path))
    assert proposal.design_note == "recovered"


def test_disallowed_file_rejected(monkeypatch, tmp_path: Path):
    bug = _make_project(tmp_path)
    bad = json.dumps(
        {
            "root_cause": "x",
            "severity": "high",
            "confidence": 0.5,
            "edits": [{"file": "shop/secret.py", "old": "a", "new": "b"}],
            "design_note": "n",
        }
    )
    monkeypatch.setattr(fixer_mod, "complete", lambda system, user: bad)
    with pytest.raises(FixError):
        propose_fix(bug, str(tmp_path))


def test_empty_edits_rejected(monkeypatch, tmp_path: Path):
    bug = _make_project(tmp_path)
    bad = json.dumps(
        {
            "root_cause": "x",
            "severity": "high",
            "confidence": 0.5,
            "edits": [],
            "design_note": "n",
        }
    )
    monkeypatch.setattr(fixer_mod, "complete", lambda system, user: bad)
    with pytest.raises(FixError):
        propose_fix(bug, str(tmp_path))
