from pathlib import Path
import shutil

import pytest

import engine.patcher as patcher_mod
from engine.patcher import PatchError, apply_edits, make_diff


def test_single_match_applies_and_diffs(tmp_path: Path):
    before = tmp_path / "before"
    after = tmp_path / "after"
    (before / "shop").mkdir(parents=True)
    (before / "shop" / "pricing.py").write_text(
        "def avg(x):\n    return sum(x) / len(x)\n",
        encoding="utf-8",
    )
    shutil.copytree(before, after)

    changed = apply_edits(
        str(after),
        [
            {
                "file": "shop/pricing.py",
                "old": "return sum(x) / len(x)",
                "new": "return 0.0 if not x else sum(x) / len(x)",
            }
        ],
    )
    assert changed == ["shop/pricing.py"]
    diff = make_diff(str(before), str(after), changed)
    assert "--- a/shop/pricing.py" in diff
    assert "+++ b/shop/pricing.py" in diff


def test_zero_matches_raises(tmp_path: Path):
    (tmp_path / "shop").mkdir()
    (tmp_path / "shop" / "pricing.py").write_text("x = 1\n", encoding="utf-8")
    with pytest.raises(PatchError):
        apply_edits(
            str(tmp_path),
            [{"file": "shop/pricing.py", "old": "missing()", "new": "fixed()"}],
        )


def test_duplicate_matches_raises(tmp_path: Path):
    (tmp_path / "shop").mkdir()
    (tmp_path / "shop" / "pricing.py").write_text("x = 1\nx = 1\n", encoding="utf-8")
    with pytest.raises(PatchError):
        apply_edits(
            str(tmp_path),
            [{"file": "shop/pricing.py", "old": "x = 1", "new": "x = 2"}],
        )


def test_traversal_path_rejected(tmp_path: Path):
    (tmp_path / "shop").mkdir()
    with pytest.raises(PatchError):
        apply_edits(
            str(tmp_path),
            [{"file": "../secret.txt", "old": "a", "new": "b"}],
        )


def test_absolute_path_rejected(tmp_path: Path):
    abs_target = str((tmp_path / "outside.py").resolve())
    with pytest.raises(PatchError):
        apply_edits(
            str(tmp_path),
            [{"file": abs_target, "old": "a", "new": "b"}],
        )


def test_tests_dir_and_config_rejected(tmp_path: Path):
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_a.py").write_text("assert 1\n", encoding="utf-8")
    (tmp_path / "pytest.ini").write_text("[pytest]\n", encoding="utf-8")

    with pytest.raises(PatchError):
        apply_edits(
            str(tmp_path),
            [{"file": "tests/test_a.py", "old": "assert 1", "new": "assert 2"}],
        )
    with pytest.raises(PatchError):
        apply_edits(
            str(tmp_path),
            [
                {
                    "file": "pytest.ini",
                    "old": "[pytest]",
                    "new": "[pytest]\naddopts = -q",
                }
            ],
        )


def test_atomic_rollback_on_second_edit_failure(tmp_path: Path):
    (tmp_path / "shop").mkdir()
    first = tmp_path / "shop" / "a.py"
    second = tmp_path / "shop" / "b.py"
    first.write_text("val = 1\n", encoding="utf-8")
    second.write_text("other = 2\n", encoding="utf-8")

    with pytest.raises(PatchError):
        apply_edits(
            str(tmp_path),
            [
                {"file": "shop/a.py", "old": "val = 1", "new": "val = 99"},
                {
                    "file": "shop/b.py",
                    "old": "does_not_exist",
                    "new": "fixed",
                },
            ],
        )
    assert first.read_text(encoding="utf-8") == "val = 1\n"
    assert second.read_text(encoding="utf-8") == "other = 2\n"


def test_atomic_rollback_when_replace_fails(tmp_path: Path, monkeypatch):
    (tmp_path / "shop").mkdir()
    first = tmp_path / "shop" / "a.py"
    second = tmp_path / "shop" / "b.py"
    first.write_text("val = 1\n", encoding="utf-8")
    second.write_text("other = 2\n", encoding="utf-8")

    original_replace = patcher_mod.os.replace
    fail_second_replace = True

    def replace_with_failure(source, target):
        nonlocal fail_second_replace
        if Path(target) == second and fail_second_replace:
            fail_second_replace = False
            raise OSError("simulated replacement failure")
        return original_replace(source, target)

    monkeypatch.setattr(patcher_mod.os, "replace", replace_with_failure)
    with pytest.raises(PatchError, match="could not apply patch"):
        apply_edits(
            str(tmp_path),
            [
                {"file": "shop/a.py", "old": "val = 1", "new": "val = 99"},
                {"file": "shop/b.py", "old": "other = 2", "new": "other = 99"},
            ],
        )

    assert first.read_text(encoding="utf-8") == "val = 1\n"
    assert second.read_text(encoding="utf-8") == "other = 2\n"


def test_crlf_matching_and_preservation(tmp_path: Path):
    (tmp_path / "shop").mkdir()
    target = tmp_path / "shop" / "pricing.py"
    target.write_bytes(b"def f():\r\n    return 1 / 0\r\n")

    changed = apply_edits(
        str(tmp_path),
        [
            {
                "file": "shop/pricing.py",
                "old": "def f():\n    return 1 / 0",
                "new": "def f():\n    return 0",
            }
        ],
    )
    assert changed == ["shop/pricing.py"]
    raw = target.read_bytes()
    assert b"\r\n" in raw
    assert b"return 0\r\n" in raw
