from pathlib import Path
from types import SimpleNamespace

import engine.pipeline as pipeline_mod
from engine.models import Bug
from engine.sandbox import RunResult
from engine.verifier import VerifyResult


def _fake_junit(tmp_path: Path) -> str:
    xml_path = tmp_path / "junit.xml"
    xml_path.write_text(
        '<?xml version="1.0" encoding="utf-8"?>'
        '<testsuite tests="2" failures="2">'
        '<testcase classname="tests.test_pricing" name="test_avg">'
        '<failure message="ValueError">'
        "shop/pricing.py:2: in avg\nE   ValueError"
        "</failure></testcase>"
        '<testcase classname="tests.test_ship" name="test_ship">'
        '<failure message="FileNotFoundError">'
        "shop/shipping.py:2: in estimate\nE   FileNotFoundError"
        "</failure></testcase>"
        "</testsuite>",
        encoding="utf-8",
    )
    return str(xml_path)


def _proposal(bug, directory: str, extra_hint: str = ""):
    return SimpleNamespace(
        root_cause="rc",
        severity="medium",
        confidence=0.8,
        edits=[{"file": bug.file, "old": "a", "new": "b"}],
        design_note=extra_hint or f"dn:{Path(directory).name}",
    )


def _no_static_findings(directory: str) -> list[Bug]:
    assert Path(directory).is_dir()
    return []


def test_pipeline_retry_once_and_summary(monkeypatch, tmp_path: Path):
    project = tmp_path / "proj"
    project.mkdir()
    sentinel = project / "sentinel.txt"
    sentinel.write_text("original", encoding="utf-8")
    junit = _fake_junit(tmp_path)

    def fake_run_tests(directory: str):
        test_copy = Path(directory)
        assert test_copy != project.resolve()
        assert (test_copy / "sentinel.txt").read_text(encoding="utf-8") == "original"
        (test_copy / "sentinel.txt").write_text("changed in copy", encoding="utf-8")
        return RunResult(1, "out", "", junit, False, "reduced")

    monkeypatch.setattr(pipeline_mod, "run_tests", fake_run_tests)
    monkeypatch.setattr(pipeline_mod, "_scan_static_safe", _no_static_findings)

    calls = {"propose": 0}

    def fake_propose(bug, directory, extra_hint=""):
        calls["propose"] += 1
        if extra_hint:
            assert extra_hint == "Previous patch failed: still failing"
        return _proposal(bug, directory, extra_hint)

    def fake_verify(directory, bug, proposal, baseline_failed):
        assert Path(directory).is_dir()
        assert proposal.edits
        assert isinstance(baseline_failed, set)
        if bug.test_id.endswith("test_avg"):
            return VerifyResult(
                True,
                "target test passes; no new failures",
                "ok",
                "--- a\n+++ b",
            )
        return VerifyResult(False, "still failing", "fail", "")

    monkeypatch.setattr(pipeline_mod, "propose_fix", fake_propose)
    monkeypatch.setattr(pipeline_mod, "verify_fix", fake_verify)

    report = pipeline_mod.scan_project(str(project), use_llm=True, verify=True)
    assert report["schema_version"] == 1
    assert set(report) == {"schema_version", "scan", "bugs", "summary"}
    assert report["summary"]["total"] == 2
    assert report["summary"]["test_verified"] == 1
    assert report["summary"]["fix_failed"] == 1
    assert report["bugs"][0]["attempts"] == 1
    assert report["bugs"][1]["attempts"] == 2
    assert calls["propose"] == 3
    assert sentinel.read_text(encoding="utf-8") == "original"


def test_pipeline_no_verify_only_detects(monkeypatch, tmp_path: Path):
    project = tmp_path / "proj"
    project.mkdir()
    junit = _fake_junit(tmp_path)

    def fake_run_tests(directory: str):
        assert Path(directory).is_dir()
        return RunResult(
            1,
            "out",
            "",
            junit,
            False,
            "reduced",
        )

    def unexpected_verification(directory, bug, proposal, baseline_failed):
        raise AssertionError(
            f"verification should be disabled: {directory}, {bug}, "
            f"{proposal}, {baseline_failed}"
        )

    monkeypatch.setattr(pipeline_mod, "run_tests", fake_run_tests)
    monkeypatch.setattr(pipeline_mod, "_scan_static_safe", _no_static_findings)
    monkeypatch.setattr(pipeline_mod, "propose_fix", _proposal)
    monkeypatch.setattr(pipeline_mod, "verify_fix", unexpected_verification)

    report = pipeline_mod.scan_project(str(project), use_llm=True, verify=False)
    assert report["summary"]["fix_generated"] == 0
    assert report["summary"]["reproduced"] == 2
    assert report["summary"]["test_verified"] == 0


def test_pipeline_policy_block_skips_verification_and_records_review_data(
    monkeypatch, tmp_path: Path
):
    project = tmp_path / "proj"
    project.mkdir()
    junit = _fake_junit(tmp_path)

    monkeypatch.setattr(
        pipeline_mod,
        "run_tests",
        lambda directory: RunResult(1, "out", "", junit, False, "reduced"),
    )
    monkeypatch.setattr(pipeline_mod, "_scan_static_safe", _no_static_findings)
    monkeypatch.setattr(
        pipeline_mod,
        "propose_fix",
        lambda bug, directory, extra_hint="": SimpleNamespace(
            root_cause="unsafe test edit",
            severity="high",
            confidence=0.9,
            edits=[{"file": "tests/test_calc.py", "old": "a", "new": "b"}],
            design_note="",
            from_cache=True,
        ),
    )
    monkeypatch.setattr(
        pipeline_mod,
        "verify_fix",
        lambda *args: pytest.fail("blocked proposals must skip verification"),
    )

    report = pipeline_mod.scan_project(str(project))
    bug = report["bugs"][0]
    assert bug["status"] == "fix_failed"
    assert bug["verify_reason"].startswith("blocked by safety policy:")
    assert bug["risk"] == "high"
    assert bug["recommended_action"] == "Wake a human: automation cannot be trusted here"
    assert bug["policy_findings"]
    assert bug["from_cache"] is True
    assert bug["time_to_fix_s"] is None


def test_pipeline_blames_original_project_directory(monkeypatch, tmp_path: Path):
    project = tmp_path / "proj"
    project.mkdir()
    junit = _fake_junit(tmp_path)
    observed: list[tuple[str, str, int]] = []

    monkeypatch.setattr(
        pipeline_mod,
        "run_tests",
        lambda directory: RunResult(1, "out", "", junit, False, "reduced"),
    )
    monkeypatch.setattr(pipeline_mod, "_scan_static_safe", _no_static_findings)
    monkeypatch.setattr(
        pipeline_mod,
        "suspect_commit",
        lambda directory, file, line: observed.append((directory, file, line)) or {"sha": "abc1234"},
    )
    monkeypatch.setattr(
        pipeline_mod,
        "propose_fix",
        lambda bug, directory, extra_hint="": _proposal(bug, directory),
    )
    monkeypatch.setattr(
        pipeline_mod,
        "verify_fix",
        lambda *args: VerifyResult(True, "verified", "ok", "diff"),
    )

    report = pipeline_mod.scan_project(str(project))
    assert observed
    assert all(entry[0] == str(project.resolve()) for entry in observed)
    assert all(bug["suspect_commit"] == {"sha": "abc1234"} for bug in report["bugs"])


def test_pipeline_counts_static_findings(monkeypatch, tmp_path: Path):
    project = tmp_path / "proj"
    project.mkdir()
    junit = _fake_junit(tmp_path)
    static_bug = Bug(file="shop/possible_issue.py", category="StaticFinding")

    def fake_run_tests(directory: str):
        assert Path(directory).is_dir()
        return RunResult(
            1,
            "out",
            "",
            junit,
            False,
            "docker",
        )

    def static_finding(directory: str) -> list[Bug]:
        assert Path(directory).is_dir()
        return [static_bug]

    def unexpected_proposal(*args, **kwargs):
        raise AssertionError(f"LLM should not run when disabled: {args}, {kwargs}")

    monkeypatch.setattr(pipeline_mod, "run_tests", fake_run_tests)
    monkeypatch.setattr(
        pipeline_mod,
        "_scan_static_safe",
        static_finding,
    )
    monkeypatch.setattr(pipeline_mod, "propose_fix", unexpected_proposal)

    report = pipeline_mod.scan_project(str(project), use_llm=False)
    assert report["scan"]["isolation"] == "docker"
    assert report["summary"]["total"] == 3
    assert report["summary"]["reproduced"] == 2
    assert report["summary"]["detected"] == 1
    assert report["bugs"][-1]["status"] == "detected"


def test_pipeline_remaps_test_frame_to_first_edit(monkeypatch, tmp_path: Path):
    project = tmp_path / "proj"
    (project / "shop").mkdir(parents=True)
    (project / "tests").mkdir()
    (project / "shop" / "pricing.py").write_text(
        "def average_price(prices):\n    return sum(prices) / len(prices)\n",
        encoding="utf-8",
    )
    (project / "tests" / "test_pricing.py").write_text(
        "from shop.pricing import average_price\n"
        "\n"
        "def test_avg():\n"
        "    assert average_price([]) == 0\n",
        encoding="utf-8",
    )
    junit = tmp_path / "test-frame.xml"
    junit.write_text(
        '<testsuite tests="1" failures="1">'
        '<testcase classname="tests.test_pricing" name="test_avg">'
        "<failure>tests/test_pricing.py:5: in test_avg\n"
        "E   AssertionError</failure>"
        "</testcase></testsuite>",
        encoding="utf-8",
    )

    def fake_run_tests(directory: str):
        assert Path(directory).is_dir()
        return RunResult(
            1,
            "out",
            "",
            str(junit),
            False,
            "reduced",
        )

    monkeypatch.setattr(pipeline_mod, "run_tests", fake_run_tests)
    monkeypatch.setattr(pipeline_mod, "_scan_static_safe", _no_static_findings)
    monkeypatch.setattr(
        pipeline_mod,
        "propose_fix",
        lambda bug, directory, extra_hint="": SimpleNamespace(
            root_cause=f"empty input in {bug.file}",
            severity="medium",
            confidence=0.8,
            edits=[
                {
                    "file": "shop/pricing.py",
                    "old": "return sum(prices) / len(prices)",
                    "new": "return 0 if not prices else sum(prices) / len(prices)",
                }
            ],
            design_note=f"{Path(directory).name}:{extra_hint}",
        ),
    )
    seen = {}

    def fake_verify(directory, bug, proposal, baseline_failed):
        assert Path(directory).is_dir()
        assert proposal.edits
        assert isinstance(baseline_failed, set)
        seen["file"] = bug.file
        seen["line"] = bug.line
        return VerifyResult(True, "ok", "after", "diff")

    monkeypatch.setattr(pipeline_mod, "verify_fix", fake_verify)

    report = pipeline_mod.scan_project(str(project), use_llm=True)
    assert seen == {"file": "shop/pricing.py", "line": 2}
    assert report["bugs"][0]["status"] == "test_verified"
