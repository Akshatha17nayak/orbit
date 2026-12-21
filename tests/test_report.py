import copy
import json
from pathlib import Path

from engine.report import DISCLAIMER, render_fix_md


def _sample_report():
    sample_path = Path(__file__).parent.parent / "docs" / "sample_report.json"
    return json.loads(sample_path.read_text(encoding="utf-8"))


def test_renders_sample_report_with_disclaimer_and_finding():
    markdown = render_fix_md(_sample_report())

    assert markdown.startswith(DISCLAIMER)
    assert "# SecureFix Report - 2026-12-21 (docker isolation)" in markdown
    assert "## input_validation in src/cart.py:42" in markdown
    assert "**Suggestion:**" in markdown
    assert "**Before**" not in markdown
    assert "```diff" not in markdown


def test_renders_diff_fence_for_a_fix_report():
    report = copy.deepcopy(_sample_report())
    bug = report["bugs"][0]
    bug.update(
        {
            "status": "fix_failed",
            "diff": "--- a/src/cart.py\n+++ b/src/cart.py\n",
            "evidence_before": "test failed",
            "evidence_after": "test still fails",
        }
    )

    markdown = render_fix_md(report)

    assert DISCLAIMER in markdown
    assert "```diff" in markdown
    assert "Automatic fix failed. A human needs to look at this." in markdown


def test_missing_diff_renders_without_error():
    report = {
        "started_at": "2026-12-21T09:15:00Z",
        "isolation": "reduced",
        "bugs": [{"category": "TestFailure", "status": "fix_failed"}],
    }

    markdown = render_fix_md(report)

    assert "```diff\n\n```" in markdown
