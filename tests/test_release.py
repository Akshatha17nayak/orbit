from datetime import timedelta
import os
import subprocess
import sys
from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from engine import policy, sandbox
from server import pulls, worker
from server.db import Base
from server.queueing import enqueue


@pytest.mark.parametrize("file,level,severity,confidence,expected", [
    ("cart.py", "easy", "low", .95, "automatic"),
    ("cart.py", "easy", "low", .7, "approval"),
    ("cart.py", "medium", "low", .99, "approval"),
    ("cart.py", "easy", "medium", .99, "approval"),
    ("cart.py", "easy", "high", .99, "manual"),
    ("cart.py", "hard", "low", .99, "manual"),
    ("cart.py", "easy", "low", .4, "manual"),
    ("payments.py", "easy", "low", 1, "manual"),
])
def test_routing(file, level, severity, confidence, expected):
    assert policy.route(SimpleNamespace(file=file, complexity=level, severity=severity,
                                        llm_confidence=confidence)) == expected


def test_production_no_fallback(monkeypatch, tmp_path):
    monkeypatch.setenv("SECUREFIX_ENV", "production")
    monkeypatch.setattr(sandbox, "docker_available", lambda: False)
    with pytest.raises(RuntimeError, match="Docker"):
        sandbox.run_tests(str(tmp_path))


def test_local_secret_filter(monkeypatch, tmp_path):
    monkeypatch.setenv("SECUREFIX_GITHUB_TOKEN", "fixture-secret")
    monkeypatch.setenv("LLM_API_KEY", "fixture-api-key")
    monkeypatch.setattr(sandbox, "docker_available", lambda: False)
    (tmp_path / "test_credentials.py").write_text(
        "import os\ndef test_credentials():\n    assert not {'SECUREFIX_GITHUB_TOKEN','LLM_API_KEY'} & os.environ.keys()\n")
    assert sandbox.run_tests(str(tmp_path)).exit_code == 0


def test_startup_refuses_invalid_configuration():
    result = subprocess.run([sys.executable, "-c", "import server.config"], capture_output=True,
                            env={"PATH": os.environ["PATH"], "SECUREFIX_ENV": "production"})
    assert result.returncode and b"SESSION_SECRET" in result.stderr


def test_worker_lease_and_dedupe():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        assert enqueue(db, 1, "team/demo:main")
        db.commit()
        assert not enqueue(db, 1, "team/demo:main")
        task = worker.claim(db)
        assert task.state == "running"
        assert worker.claim(db) is None
        task.lease = worker.now() - timedelta(seconds=1)
        db.commit()
        assert worker.claim(db).attempts == 2


def test_modified_patch_never_reaches_github(monkeypatch):
    monkeypatch.setattr(pulls, "PRODUCTION", True)
    target = "team/demo:main"
    job = SimpleNamespace(target=target, revision="a"*40,
                          verified_digest=pulls.digest(target, "a"*40, "original"))
    with pytest.raises(ValueError, match="verification"):
        pulls.publish(job, SimpleNamespace(diff="modified"))


def test_sensitive_file_skips_generation(monkeypatch, tmp_path):
    from engine import pipeline
    from engine.models import Bug
    xml = tmp_path / "result.xml"
    xml.write_text("<testsuite/>")
    monkeypatch.setattr(pipeline, "run_tests", lambda _: SimpleNamespace(junit_path=str(xml), isolation="reduced"))
    monkeypatch.setattr(pipeline, "parse_junit", lambda *_: [Bug(file="auth.py")])
    monkeypatch.setattr(pipeline, "_scan_static_safe", lambda _: [])
    monkeypatch.setattr(pipeline, "propose_fix", lambda *_: pytest.fail("model must not run"))
    bug = pipeline.scan_project(str(tmp_path))["bugs"][0]
    assert bug["complexity"] == "hard" and not bug["diff"]


def test_production_commit_matches_tested_files(tmp_path, monkeypatch):
    from engine import verifier
    from engine.models import Bug
    (tmp_path / "cart.py").write_text("result = 2\n")
    def run(directory):
        output = tmp_path / "result.xml"
        output.write_text('<testsuite><testcase name="test_ok"/></testsuite>')
        return sandbox.RunResult(0, "", "", str(output), False, "docker")
    monkeypatch.setenv("SECUREFIX_ENV", "production")
    monkeypatch.setattr(verifier, "run_tests", run)
    args = str(tmp_path), Bug(test_id="test_ok"), SimpleNamespace(edits=[dict(file="cart.py", old="2", new="3")]), set()
    assert verifier.verify_fix(*args).verified
    monkeypatch.setattr(verifier, "make_diff", lambda *_: "invalid diff")
    assert not verifier.verify_fix(*args).verified


def test_split_view_aligns_multiple_changes():
    from server.review import paired_lines
    assert list(paired_lines(["@@ -1 +1 @@", "-a", "-b", "+c", " d"]))[1:] == [
        ("-a", "+c"), ("-b", ""), (" d", " d")]
