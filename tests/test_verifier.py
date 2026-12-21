from pathlib import Path
from types import SimpleNamespace

import pytest

import engine.verifier as verifier_mod
from engine.models import Bug
from engine.verifier import verify_fix


def _make_tiny_project(tmp_path: Path) -> Path:
    project = tmp_path / "proj"
    (project / "shop").mkdir(parents=True)
    (project / "tests").mkdir(parents=True)

    (project / "shop" / "calc.py").write_text(
        "def div(a, b):\n    return a / b\n\ndef add(a, b):\n    return a + b\n",
        encoding="utf-8",
    )
    (project / "pytest.ini").write_text(
        "[pytest]\ntestpaths = tests\n",
        encoding="utf-8",
    )
    (project / "tests" / "test_calc.py").write_text(
        "from shop.calc import div, add\n\n"
        "def test_div_zero():\n    assert div(1, 0) == 0\n\n"
        "def test_add_ok():\n    assert add(2, 3) == 5\n\n"
        "def test_add_neg():\n    assert add(-1, 1) == 0\n",
        encoding="utf-8",
    )
    return project


def _bug() -> Bug:
    return Bug(
        category="ZeroDivisionError",
        file="shop/calc.py",
        line=2,
        function="div",
        test_id="tests/test_calc.py::test_div_zero",
        status="reproduced",
    )


def test_verifier_cases(tmp_path: Path):
    project = _make_tiny_project(tmp_path)
    before_calc = (project / "shop" / "calc.py").read_text(encoding="utf-8")
    before_ini = (project / "pytest.ini").read_text(encoding="utf-8")
    baseline = {"tests/test_calc.py::test_div_zero"}

    good = SimpleNamespace(
        edits=[
            {
                "file": "shop/calc.py",
                "old": "return a / b",
                "new": "return 0 if b == 0 else a / b",
            }
        ]
    )
    result_ok = verify_fix(str(project), _bug(), good, baseline)
    assert result_ok.verified is True
    assert "no new failures" in result_ok.reason

    regressing = SimpleNamespace(
        edits=[
            {
                "file": "shop/calc.py",
                "old": "return a / b",
                "new": "return 0 if b == 0 else a / b",
            },
            {"file": "shop/calc.py", "old": "return a + b", "new": "return 999"},
        ]
    )
    result_regression = verify_fix(str(project), _bug(), regressing, baseline)
    assert result_regression.verified is False
    assert "test_add_" in result_regression.reason

    bad_apply = SimpleNamespace(
        edits=[{"file": "shop/calc.py", "old": "nope()", "new": "ok()"}]
    )
    result_apply = verify_fix(str(project), _bug(), bad_apply, baseline)
    assert result_apply.verified is False
    assert "patch did not apply" in result_apply.reason

    noop = SimpleNamespace(
        edits=[
            {
                "file": "shop/calc.py",
                "old": "return a / b",
                "new": "return a / b",
            }
        ]
    )
    result_noop = verify_fix(str(project), _bug(), noop, baseline)
    assert result_noop.verified is False

    tamper = SimpleNamespace(
        edits=[
            {
                "file": "pytest.ini",
                "old": "[pytest]",
                "new": "[pytest]\n# x",
            }
        ]
    )
    result_tamper = verify_fix(str(project), _bug(), tamper, baseline)
    assert result_tamper.verified is False

    assert (project / "shop" / "calc.py").read_text(encoding="utf-8") == before_calc
    assert (project / "pytest.ini").read_text(encoding="utf-8") == before_ini


def test_target_must_be_collected_and_passed(tmp_path: Path):
    project = _make_tiny_project(tmp_path)
    (project / "tests" / "test_calc.py").write_text(
        "from shop.calc import add\n\n"
        "def test_add_ok():\n    assert add(2, 3) == 5\n\n"
        "def test_add_neg():\n    assert add(-1, 1) == 0\n",
        encoding="utf-8",
    )
    proposal = SimpleNamespace(
        edits=[
            {
                "file": "shop/calc.py",
                "old": "return a / b",
                "new": "return 0 if b == 0 else a / b",
            }
        ]
    )

    result = verify_fix(
        str(project),
        _bug(),
        proposal,
        {"tests/test_calc.py::test_div_zero"},
    )
    assert result.verified is False
    assert "did not pass" in result.reason


def test_test_surface_hash_rejects_tampering(tmp_path: Path, monkeypatch):
    project = _make_tiny_project(tmp_path)

    def tamper_config(project_dir: str, _edits: list[dict]) -> list[str]:
        assert not _edits
        (Path(project_dir) / "pytest.ini").write_text(
            "[pytest]\naddopts = -q\n",
            encoding="utf-8",
        )
        return []

    def unexpected_test_run(project_dir: str):
        pytest.fail(f"tests must not run after test-surface tampering: {project_dir}")

    monkeypatch.setattr(verifier_mod, "apply_edits", tamper_config)
    monkeypatch.setattr(verifier_mod, "run_tests", unexpected_test_run)
    proposal = SimpleNamespace(edits=[])

    result = verify_fix(str(project), _bug(), proposal, set())
    assert result.verified is False
    assert result.reason == "patch modified tests or test config"


def test_temporary_copy_removed_when_test_runner_raises(tmp_path: Path, monkeypatch):
    project = _make_tiny_project(tmp_path)
    temporary_copy = tmp_path / "verification-copy"

    def fail_runner(project_dir: str):
        raise RuntimeError(f"runner failed for {project_dir}")

    def fixed_mkdtemp(prefix: str) -> str:
        assert prefix == "securefix_verify_"
        return str(temporary_copy)

    monkeypatch.setattr(
        verifier_mod.tempfile,
        "mkdtemp",
        fixed_mkdtemp,
    )
    monkeypatch.setattr(
        verifier_mod,
        "run_tests",
        fail_runner,
    )
    proposal = SimpleNamespace(
        edits=[
            {
                "file": "shop/calc.py",
                "old": "return a / b",
                "new": "return 0 if b == 0 else a / b",
            }
        ]
    )

    with pytest.raises(RuntimeError, match="runner failed"):
        verify_fix(str(project), _bug(), proposal, set())
    assert not temporary_copy.exists()
