import subprocess

import pytest

from server.pulls import build_commit


def test_publish_only_source_edits(tmp_path):
    def git(*args, data=None):
        return subprocess.check_output(["git", *args], cwd=tmp_path, text=True, input=data).rstrip()
    git("init")
    git("config", "user.name", "Tester")
    git("config", "user.email", "test@example.org")
    for path in ("source.py", "tests/test_source.py"):
        file = tmp_path / path
        file.parent.mkdir(exist_ok=True)
        file.write_text("old\n")
    git("add", ".")
    git("commit", "-m", "base")
    git("clone", "--bare", ".", "bare")
    tmp_path = tmp_path / "bare"
    patch = "--- a/source.py\n+++ b/source.py\n@@ -1 +1 @@\n-old\n+new\n"
    commit = build_commit(git, "HEAD", patch)
    assert git("show", commit + ":source.py") == "new"
    assert git("show", "HEAD:source.py") == "old"
    with pytest.raises(ValueError):
        build_commit(git, "HEAD", patch.replace("source.py", "tests/test_source.py"))
