from types import SimpleNamespace

from engine.models import Bug
from engine.policy import check_policy, recommended_action


def _check(edits, diff, sources=(), *, confidence=0.9, attempts=1, status="reproduced", category="TestFailure"):
    bug = Bug(
        category=category,
        status=status,
        llm_confidence=confidence,
        attempts=attempts,
    )
    proposal = SimpleNamespace(edits=edits, confidence=confidence)
    return bug, check_policy(bug, proposal, diff, sources)


def test_blocks_more_than_two_changed_files():
    _, result = _check(
        [{"file": f"src/{name}.py"} for name in ("a", "b", "c")],
        "@@ -1 +1 @@\n-a\n+b",
    )
    assert result.blocked
    assert any("2 files" in finding for finding in result.findings)


def test_blocks_more_than_twenty_changed_lines():
    diff = "".join(f"-old_{i}\n+new_{i}\n" for i in range(11))
    _, result = _check([{"file": "src/a.py"}], diff)
    assert result.blocked
    assert any("more than 20" in finding for finding in result.findings)


def test_blocks_all_protected_file_patterns():
    protected = [
        "tests/test_calc.py", "src/conftest.py", "pytest.ini", "setup.cfg",
        "tox.ini", "pyproject.toml", ".env.local", "Dockerfile.test",
        ".github/workflows/build.yml", "requirements-dev.txt",
    ]
    for path in protected:
        _, result = _check([{"file": path}], "@@ -1 +1 @@\n-old\n+new")
        assert result.blocked, path


def test_blocks_dangerous_added_code_patterns():
    patterns = [
        "os.system(", "subprocess.run(", "eval(", "exec(", "__import__(",
        "shutil.rmtree(", "os.remove(", "os.unlink(", "requests.get(",
        "urllib.request(", "socket.socket(", "http.client.HTTPConnection(",
    ]
    for pattern in patterns:
        _, result = _check(
            [{"file": "src/a.py"}],
            f"@@ -1 +1 @@\n-old\n+    {pattern}",
        )
        assert result.blocked, pattern


def test_warns_when_patch_adds_an_import():
    _, result = _check(
        [{"file": "src/a.py"}],
        "@@ -1 +1,2 @@\n-old\n+import math\n+new",
    )
    assert not result.blocked
    assert any("import" in finding.lower() for finding in result.findings)
    assert result.risk == "medium"


def test_warns_when_removed_lines_exceed_added_by_more_than_five():
    diff = "".join(f"-old_{i}\n" for i in range(7)) + "+new\n"
    _, result = _check([{"file": "src/a.py"}], diff)
    assert any("more than 5" in finding for finding in result.findings)
    assert result.risk == "medium"


def test_warns_on_literal_reused_from_failing_test():
    _, result = _check(
        [{"file": "src/a.py"}],
        "@@ -1 +1 @@\n-return value\n+return 560001",
        ["def test_case():\n    assert run() == 560001\n"],
    )
    assert not result.blocked
    assert any("special-casing" in finding.lower() for finding in result.findings)
    assert result.risk == "high"


def test_high_risk_for_blocked_special_case_low_confidence_or_second_attempt():
    _, blocked = _check([{"file": "tests/test_a.py"}], "")
    _, special = _check(
        [{"file": "src/a.py"}], "+return 7", ["assert answer() == 7"]
    )
    _, low_confidence = _check([{"file": "src/a.py"}], "+return value", confidence=0.4)
    _, retried = _check([{"file": "src/a.py"}], "+return value", attempts=2)
    assert blocked.risk == special.risk == low_confidence.risk == retried.risk == "high"


def test_medium_risk_for_any_warning_or_more_than_eight_changed_lines():
    _, warning = _check([{"file": "src/a.py"}], "@@ -1 +1,2 @@\n-old\n+import math\n+new")
    longer = "".join(f"+line_{i}\n" for i in range(9))
    _, changed = _check([{"file": "src/a.py"}], longer)
    assert warning.risk == "medium"
    assert changed.risk == "medium"


def test_clean_small_patch_has_low_risk():
    _, result = _check(
        [{"file": "src/a.py"}],
        "@@ -1,2 +1,2 @@\n def calculate(value):\n-    return value\n+    return value + 1",
    )
    assert not result.blocked
    assert result.findings == []
    assert result.risk == "low"


def test_recommended_action_tracks_failed_blocked_high_medium_and_low():
    assert recommended_action(Bug(status="fix_failed")) == "Wake a human: automation cannot be trusted here"
    assert recommended_action(Bug(risk="high")) == "Wake a human: automation cannot be trusted here"
    assert recommended_action(Bug(risk="medium")) == "Review carefully before approving"
    assert recommended_action(Bug(risk="low")) == "Review and approve"


def test_static_findings_get_key_rotation_action():
    assert recommended_action(Bug(status="detected", category="HardcodedSecret")) == "Review and rotate the key"
