import hashlib
from collections.abc import Generator
from datetime import datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from server.db import Base, get_db
from server.main import app
from server.models import Bug, Company, Project, Scan, User, hash_password


@pytest.fixture()
def review_client() -> Generator[tuple[TestClient, Session, dict[str, int]], None, None]:
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    session = Session(engine, expire_on_commit=False)
    company = Company(name="Review Co")
    other_company = Company(name="Other Review Co")
    session.add_all([company, other_company])
    session.flush()
    lead = User(company_id=company.id, name="Review Lead", email="lead@review.test", password_hash=hash_password("demo123"), role="lead")
    junior = User(company_id=company.id, name="Review Junior", email="junior@review.test", password_hash=hash_password("demo123"), role="junior")
    other_junior = User(company_id=other_company.id, name="Other Junior", email="other@review.test", password_hash=hash_password("demo123"), role="junior")
    project = Project(company_id=company.id, name="Review Shop", token_hash=hashlib.sha256(b"review-token").hexdigest())
    other_project = Project(company_id=other_company.id, name="Other Shop", token_hash=hashlib.sha256(b"other-token").hexdigest())
    session.add_all([lead, junior, other_junior, project, other_project])
    session.flush()
    scan = Scan(id="review-scan", project_id=project.id, started_at=datetime(2026, 12, 21), duration_s=3, isolation="docker", tool_version="0.1", summary_json={})
    other_scan = Scan(id="other-review-scan", project_id=other_project.id, started_at=datetime(2026, 12, 21), duration_s=3, isolation="docker", tool_version="0.1", summary_json={})
    session.add_all([scan, other_scan])
    session.flush()
    verified = Bug(id="review-verified", scan_id=scan.id, category="validation", severity="medium", file="src/cart.py", line=8, function="add", test_id="t1", status="test_verified", root_cause="No validation", design_note="Validate input", evidence_before="bad", evidence_after="ok", diff="+ validate", verify_reason="test passed", attempts=1, llm_confidence=0.8, decision="none")
    reproduced = Bug(id="review-reproduced", scan_id=scan.id, category="other", severity="low", file="src/other.py", line=2, function="other", test_id="t2", status="reproduced", root_cause="Cause", diff="- broken", decision="none")
    private = Bug(id="review-private", scan_id=other_scan.id, category="private", severity="high", file="private.py", line=1, function="private", test_id="t3", status="test_verified", root_cause="Private cause", diff="- private", decision="none")
    session.add_all([verified, reproduced, private])
    session.commit()

    def override_get_db() -> Generator[Session, None, None]:
        yield session

    app.dependency_overrides[get_db] = override_get_db
    try:
        with TestClient(app, follow_redirects=False) as client:
            yield client, session, {"lead": lead.id, "junior": junior.id, "other_junior": other_junior.id}
    finally:
        app.dependency_overrides.clear()
        session.close()
        engine.dispose()


def login(client: TestClient, email: str) -> None:
    assert client.post("/login", data={"email": email, "password": "demo123"}).status_code == 303


def test_assignment_accepts_only_same_company_juniors(review_client) -> None:
    client, session, ids = review_client
    login(client, "lead@review.test")
    response = client.post("/bugs/review-verified/assign", data={"assignee_id": ids["junior"]})
    assert response.status_code == 303
    assert session.get(Bug, "review-verified").assignee_id == ids["junior"]

    response = client.post("/bugs/review-reproduced/assign", data={"assignee_id": ids["other_junior"]})
    assert response.status_code == 303
    assert session.get(Bug, "review-reproduced").assignee_id is None
    assert "selected assignee must be a junior in your company" in client.get("/bugs/review-reproduced").text


def test_junior_cannot_assign_or_decide(review_client) -> None:
    client, _, ids = review_client
    login(client, "junior@review.test")
    assert client.post("/bugs/review-verified/assign", data={"assignee_id": ids["junior"]}).status_code == 403
    assert client.post("/bugs/review-verified/decision", data={"decision": "approved"}).status_code == 403


def test_reject_requires_comment_and_valid_decision_is_saved(review_client) -> None:
    client, session, ids = review_client
    login(client, "lead@review.test")
    response = client.post("/bugs/review-verified/decision", data={"decision": "rejected", "comment": "  "})
    assert response.status_code == 303
    bug = session.get(Bug, "review-verified")
    assert bug.decision == "none"
    assert "Add a comment explaining why the fix is rejected." in client.get("/bugs/review-verified").text

    response = client.post("/bugs/review-verified/decision", data={"decision": "rejected", "comment": "The diff is unsafe."})
    assert response.status_code == 303
    assert bug.decision == "rejected"
    assert bug.decision_comment == "The diff is unsafe."
    assert bug.decided_by == ids["lead"]


def test_decisions_require_an_allowed_bug_status(review_client) -> None:
    client, session, _ = review_client
    login(client, "lead@review.test")
    response = client.post("/bugs/review-reproduced/decision", data={"decision": "approved"})
    assert response.status_code == 303
    assert session.get(Bug, "review-reproduced").decision == "none"
    assert "A decision is allowed only" in client.get("/bugs/review-reproduced").text


def test_fix_markdown_access_and_temporary_renderer(review_client) -> None:
    client, _, ids = review_client
    login(client, "lead@review.test")
    response = client.get("/bugs/review-verified/fix.md")
    assert response.status_code == 200
    assert "attachment; filename=\"fix-review-verified.md\"" in response.headers["content-disposition"]
    assert "## Root cause" in response.text
    assert "No validation" in response.text
    assert "```diff\n+ validate\n```" in response.text

    client.post(
        "/bugs/review-verified/assign",
        data={"assignee_id": ids["junior"]},
    )
    client.get("/logout")
    login(client, "junior@review.test")
    assert client.get("/bugs/review-verified/fix.md").status_code == 200
    assert client.get("/bugs/review-reproduced/fix.md").status_code == 403
    detail = client.get("/bugs/review-verified")
    assert "/bugs/review-verified/fix.md" in detail.text
    assert "Reviewer actions" not in detail.text


def test_medium_pr_requires_approval(review_client, monkeypatch):
    from server import pulls
    from server.models import PullRequest
    client, session, _ = review_client
    login(client, "lead@review.test")
    bug = session.get(Bug, "review-verified")
    target = "team/shop:main"
    monkeypatch.setenv(f"SECUREFIX_GITHUB_{bug.scan.project_id}", target)
    session.add(PullRequest(bug_id=bug.id, revision="a"*40, target=target))
    session.commit()
    calls = []
    def publish(job, bug):
        calls.append(job.target)
        if len(calls) == 1:
            raise ValueError()
        return "https://github.com/team/shop/pull/1"
    monkeypatch.setattr(pulls, "publish", publish)
    url = f"/bugs/{bug.id}"
    assert client.post(url + "/pull").status_code == 409
    assert client.post(url + "/decision", data={"decision": "approved"}).status_code == 303
    assert "ValueError" in client.get(url).text
    assert client.post(url + "/pull").status_code == 303
    session.expire_all()
    assert "Review on GitHub" in client.get(url).text
    assert client.post(url + "/pull").status_code == 409
    assert calls == [target, target]
