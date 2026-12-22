from pathlib import Path
import subprocess

from engine.blame import suspect_commit


def _git(directory: Path, *args: str) -> None:
    subprocess.run(
        ["git", *args], cwd=directory, check=True, capture_output=True, text=True
    )


def _repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    _git(repo, "config", "user.name", "Policy Test Author")
    _git(repo, "config", "user.email", "policy-test@example.invalid")
    source = repo / "module.py"
    source.write_text("def value():\n    return 1\n", encoding="utf-8")
    _git(repo, "add", "module.py")
    _git(repo, "commit", "-q", "-m", "Add value function")
    return repo


def test_suspect_commit_returns_porcelain_details(tmp_path: Path):
    repo = _repo(tmp_path)
    result = suspect_commit(str(repo), "module.py", 2)
    assert result is not None
    assert len(result["sha"]) == 7
    assert result["subject"] == "Add value function"
    assert result["author"] == "Policy Test Author"
    assert isinstance(result["age"], str) and result["age"]


def test_suspect_commit_marks_uncommitted_line(tmp_path: Path):
    repo = _repo(tmp_path)
    (repo / "module.py").write_text(
        "def value():\n    return 2\n", encoding="utf-8"
    )
    result = suspect_commit(str(repo), "module.py", 2)
    assert result == {
        "sha": "uncommitted",
        "subject": "uncommitted change",
        "author": "Working tree",
        "age": "just now",
    }


def test_suspect_commit_returns_none_for_git_errors(tmp_path: Path):
    repo = _repo(tmp_path)
    assert suspect_commit(str(repo), "missing.py", 1) is None
    assert suspect_commit(str(tmp_path / "not-a-repo"), "module.py", 1) is None
