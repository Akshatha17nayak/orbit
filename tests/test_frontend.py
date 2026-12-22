from types import SimpleNamespace
import subprocess

import pytest

from engine import pipeline, policy, verifier
from engine.frontend import propose_browser_fix
from engine.models import Bug
from engine.parser import parse_junit
from engine.sandbox import RunResult
from server.pulls import build_commit


@pytest.mark.parametrize("path", [
    "../src/widget.js", "/src/cart.js", "tests/cart.js", "src/cart.spec.jsx", "src/test_cart.js",
    "src/__tests__/cart.jsx", "src/payments/Button.jsx", "src/auth.js", "src/.hidden/a.js",
    "src/vendor/widget.js", "src/node_modules/a.js", "src/../cart.js", "src/cart.tsx",
])
def test_browser_source_boundary(path):
    assert not policy.frontend_source(path)


@pytest.mark.parametrize("source", [
    '// document.getElementByID("id")',
    'const text = "document.getElementByID()";',
    'document.getElementByID("x"); document.queryselector("y");',
    'const node = <Widget onclick={f}/>;',
    'const node = <button onclick={f} onClick={g}/>;',
    'const node = <button onclick={f} {...props}/>;',
    'const node = <button onclick="f"/>;',
    'const x = document.getElementByID(',
])
def test_ambiguous_or_unrelated_input_gets_no_patch(tmp_path, source):
    (tmp_path / "src").mkdir()
    (tmp_path / "src/view.jsx").write_text(source + "\n")
    assert propose_browser_fix(Bug(file="src/view.jsx"), tmp_path) is None


def fixture(tmp_path):
    (tmp_path / "src").mkdir()
    (tmp_path / "src/view.js").write_text('document.getElementByID("id");\n')
    xml = tmp_path / "baseline.xml"
    xml.write_text('<testsuite><testcase name="cart"><properties>'
                   '<property name="securefix_source" value="src/view.js"/></properties>'
                   '<failure>script error</failure></testcase><testcase name="other"/></testsuite>')
    return xml


@pytest.mark.parametrize("other", ["", '<testcase name="other"><skipped/></testcase>',
                                   '<testcase name="other"><failure/></testcase>'])
def test_browser_verification_rejects_missing_skipped_and_failed_tests(tmp_path, monkeypatch, other):
    xml = fixture(tmp_path)
    bug = parse_junit(str(xml), str(tmp_path))[0]
    after = tmp_path / "after.xml"
    after.write_text('<testsuite><testcase name="cart"/>' + other + '</testsuite>')
    monkeypatch.setattr(verifier, "run_tests", lambda *a, **k: RunResult(0, "", "", str(after), False, "reduced"))
    result = verifier.verify_fix(str(tmp_path), bug, propose_browser_fix(bug, tmp_path),
                                 {"cart"}, browser_baseline=xml)
    assert not result.verified


def test_browser_does_not_call_ai_and_rejects_flaky_rerun(tmp_path, monkeypatch):
    xml = fixture(tmp_path)
    monkeypatch.setattr(pipeline, "run_tests", lambda *a, **k: RunResult(1, "", "", str(xml), False, "reduced"))
    monkeypatch.setattr(pipeline, "propose_fix", lambda *a, **k: pytest.fail("model called"))
    results = iter([verifier.VerifyResult(True, "passed", "", "diff"),
                    verifier.VerifyResult(False, "failed on rerun", "", "diff")])
    monkeypatch.setattr(pipeline, "verify_fix", lambda *a, **k: next(results))
    assert pipeline.scan_project(str(tmp_path), use_llm=True)["bugs"][0]["attempts"] == 0
    report = pipeline.scan_project(str(tmp_path), use_llm=True, frontend=True)
    assert report["summary"]["browser_verified"] == 0
    assert report["bugs"][0]["status"] == "fix_failed"


def test_git_publication_limited_to_selected_source(tmp_path):
    def git(*args, data=None):
        return subprocess.check_output(["git", *args], cwd=tmp_path, input=data, text=True).strip()
    git("init")
    git("config", "user.name", "Fixture")
    git("config", "user.email", "test@example.org")
    fixture(tmp_path)
    git("add", "src/view.js")
    git("commit", "-m", "base")
    diff = '--- a/src/view.js\n+++ b/src/view.js\n@@ -1 +1 @@\n-document.getElementByID("id");\n+document.getElementById("id");\n'
    for name in (None, "src/other.js"):
        with pytest.raises(ValueError):
            build_commit(git, "HEAD", diff, browser_path=name)
    commit = build_commit(git, "HEAD", diff, browser_path="src/view.js")
    assert "getElementById" in git("show", commit + ":src/view.js")
    assert "getElementByID" in git("show", "HEAD:src/view.js")


def test_browser_pr_needs_review_and_matching_worker_proof(monkeypatch):
    from server import pulls
    bug = SimpleNamespace(file="src/view.jsx", severity="low", decision="none", category="BrowserFailure",
                          complexity="easy", status="test_verified", diff="proposed", llm_confidence=None,
                          scan=SimpleNamespace(project_id=7))
    job = SimpleNamespace(target="team/demo:main", revision="d"*40, verified_digest=None)
    monkeypatch.setattr(pulls, "PRODUCTION", True)
    monkeypatch.setattr(pulls.github, "credential", lambda *a, **k: pytest.fail("Unexpected GitHub access"))
    assert not pulls.eligible(bug)
    bug.decision = "approved"
    assert pulls.eligible(bug)
    with pytest.raises(ValueError, match="verification"):
        pulls.publish(job, bug)
    job.verified_digest = pulls.digest(job.target, job.revision, bug.diff)
    monkeypatch.delenv("SECUREFIX_FRONTEND_7", raising=False)
    with pytest.raises(ValueError, match="approval"):
        pulls.publish(job, bug)
    monkeypatch.setenv("SECUREFIX_FRONTEND_7", "1")
    bug.decision = "rejected"
    with pytest.raises(ValueError, match="approval"):
        pulls.publish(job, bug)


def test_production_requires_dedicated_browser_image(tmp_path, monkeypatch):
    from engine import sandbox
    monkeypatch.setenv("SECUREFIX_ENV", "production")
    monkeypatch.setattr(sandbox, "docker_available", lambda image: image == "securefix-sandbox")
    with pytest.raises(RuntimeError, match="securefix-browser"):
        sandbox.run_tests(str(tmp_path), frontend=True)
