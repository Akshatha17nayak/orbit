import json
import pytest

from engine import pipeline
from integrations.github import monitor
from server.main import IngestReport


def test_playwright_failure_grouping_and_gate(tmp_path):
    env = {"GITHUB_WORKSPACE": str(tmp_path), "SF_REPORT": "run.xml", "GITHUB_JOB": "browser"}
    (tmp_path/"run.xml").write_text(
        '<testsuites><testsuite><testcase classname="cart.spec.ts" name="opens"/>'
        '<testcase classname="a" name="submit[1]"><failure>PRIVATE_LOG</failure></testcase>'
        '<testcase classname="a" name="submit[2]"><error/></testcase>'
        '<testcase name="disabled"><skipped/></testcase></testsuite></testsuites>')
    result = monitor.collect("run.xml", env)
    assert "PRIVATE_LOG" not in json.dumps(result)
    parsed = IngestReport.model_validate_json(json.dumps(result))
    assert len(parsed.bugs) == 1 and parsed.summary["failed"] == 2
    assert parsed.summary["passed"] == parsed.summary["skipped"] == 1
    assert monitor.main(env) == 1
    assert monitor.main({**env, "SF_GATE": "observe"}) == 0


@pytest.mark.parametrize("xml", ["<testsuite/>", "<testsuite><testcase><skipped/></testcase></testsuite>",
                                 "<!DOCTYPE a><testsuite/>"])
def test_invalid_reports_are_not_green(tmp_path, xml):
    (tmp_path/"run.xml").write_text(xml)
    with pytest.raises(ValueError):
        monitor.collect("run.xml", {"GITHUB_WORKSPACE": str(tmp_path)})


@pytest.mark.parametrize("source,call,expected", [
    ("def last_item(items):\n    return items[len(items)]\n", "last_item([1,2])", "2"),
    ("def root(n):\n    return math.sqrt(n)\n", "root(9)", "3"),
])
def test_rules_run_without_model(tmp_path, monkeypatch, source, call, expected):
    monkeypatch.setattr(pipeline, "propose_fix", lambda *_a, **_k: pytest.fail("Unexpected AI call"))
    (tmp_path/"calc.py").write_text(source)
    (tmp_path/"test_calc.py").write_text(f"from calc import *\n\ndef test_calc():\n    assert {call} == {expected}\n")
    report = pipeline.scan_project(str(tmp_path))
    assert report["summary"]["calls"] == 0
    assert report["summary"]["verified_by_rule"] == 1
    assert (tmp_path/"calc.py").read_text() == source
