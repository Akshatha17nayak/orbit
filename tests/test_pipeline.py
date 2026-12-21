import json
from pathlib import Path

from engine.pipeline import scan_project


def test_scan_project_returns_sample_or_empty_report():
    sample = Path(__file__).resolve().parent.parent / "docs" / "sample_report.json"
    expected = (
        json.loads(sample.read_text(encoding="utf-8"))
        if sample.exists()
        else {"schema_version": 1, "bugs": [], "summary": {}}
    )

    assert scan_project(".") == expected
