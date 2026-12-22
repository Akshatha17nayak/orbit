import hashlib
import re
from datetime import datetime
from collections.abc import Generator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from server.db import Base, get_db
from server.main import app
from server.models import Bug, Company, Project, Scan, User, hash_password


@pytest.fixture()
def dashboard_client() -> Generator[TestClient, None, None]:
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    session = Session(engine, expire_on_commit=False)
    company = Company(name="Dashboard Co")
    other_company = Company(name="Other Co")
    session.add_all([company, other_company])
    session.flush()
    lead = User(
        company_id=company.id,
        name="Lead User",
        email="lead@dash.test",
        password_hash=hash_password("demo123"),
        role="lead",
    )
    junior = User(
        company_id=company.id,
        name="Junior User",
        email="junior@dash.test",
        password_hash=hash_password("demo123"),
        role="junior",
    )
    outsider = User(
        company_id=other_company.id,
        name="Other User",
        email="other@dash.test",
        password_hash=hash_password("demo123"),
        role="lead",
    )
    project = Project(
        company_id=company.id,
        name="Dashboard Shop",
        token_hash=hashlib.sha256(b"irrelevant").hexdigest(),
    )
    other_project = Project(
        company_id=other_company.id,
        name="Private Shop",
        token_hash=hashlib.sha256(b"other").hexdigest(),
    )
    session.add_all([lead, junior, outsider, project, other_project])
    session.flush()
    scan = Scan(id="scan-dashboard-1", project_id=project.id, started_at=datetime(2026, 12, 21), duration_s=1, isolation="docker", tool_version="0.1", summary_json={})
    other_scan = Scan(id="scan-dashboard-2", project_id=other_project.id, started_at=datetime(2026, 12, 21), duration_s=1, isolation="docker", tool_version="0.1", summary_json={})
    session.add_all([scan, other_scan])
    session.flush()
    assigned_bug = Bug(id="bug-assigned", scan_id=scan.id, category="Input issue", severity="high", file="src/cart.py", line=9, function="add_item", test_id="t1", status="test_verified", root_cause="Quantity was not checked.", design_note="Check first.", evidence_before="negative quantity", evidence_after="rejected", diff="+if quantity < 0:\n+    raise ValueError()\n-old code", verify_reason="Test passed.", attempts=1, llm_confidence=0.9, risk="high", recommended_action="Wake a human: automation cannot be trusted here", policy_findings='["Elevated risk requires review."]', suspect_commit='{"sha":"abc1234","subject":"Handle cart quantities","age":"2 hours ago"}', time_to_fix_s=2.75, from_cache=True, assignee_id=junior.id, decision="approved")
    unassigned_bug = Bug(id="bug-unassigned", scan_id=scan.id, category="<script>alert(1)</script>", severity="low", file="src/name.py", line=None, function="", test_id="t2", status="detected", root_cause="", design_note="", evidence_before="", evidence_after="", diff="", verify_reason="", attempts=0, llm_confidence=None, assignee_id=None, decision="none")
    other_bug = Bug(id="bug-private", scan_id=other_scan.id, category="Private", severity="medium", file="private.py", line=1, function="private", test_id="t3", status="detected", assignee_id=outsider.id, decision="none")
    session.add_all([assigned_bug, unassigned_bug, other_bug])
    session.commit()

    def override_get_db() -> Generator[Session, None, None]:
        yield session

    app.dependency_overrides[get_db] = override_get_db
    try:
        with TestClient(app, follow_redirects=False) as client:
            yield client
    finally:
        app.dependency_overrides.clear()
        session.close()
        engine.dispose()


def login(client: TestClient, email: str) -> None:
    response = client.post("/login", data={"email": email, "password": "demo123"})
    assert response.status_code == 303


def test_projects_page_requires_login_and_shows_company_projects(dashboard_client: TestClient) -> None:
    assert dashboard_client.get("/projects").status_code == 302
    login(dashboard_client, "lead@dash.test")
    response = dashboard_client.get("/projects")
    assert response.status_code == 200
    assert "Dashboard Shop" in response.text
    project_link = re.search(
        r'<a href="/projects/1" class="project-heading project-link">(.*?)</a>',
        response.text,
        re.DOTALL,
    )
    assert project_link is not None
    assert "Dashboard Shop" in project_link.group(1)
    assert "↗" in project_link.group(1)
    assert "Private Shop" not in response.text
    assert "test verified" in response.text


def test_project_detail_filters_and_limits_junior_to_assigned_bugs(dashboard_client: TestClient) -> None:
    login(dashboard_client, "lead@dash.test")
    response = dashboard_client.get("/projects/1?status=detected")
    assert response.status_code == 200
    assert re.search(
        r'class="summary-card human-card"><span>Needs a human</span><strong>1</strong>',
        response.text,
    )
    assert "<script>alert(1)</script>" not in response.text
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in response.text
    assert "Input issue" not in response.text

    dashboard_client.get("/logout")
    login(dashboard_client, "junior@dash.test")
    response = dashboard_client.get("/projects/1")
    assert response.status_code == 200
    assert "Input issue" in response.text
    assert "src/name.py" not in response.text


def test_bug_detail_shows_evidence_and_blocks_unassigned_junior(dashboard_client: TestClient) -> None:
    login(dashboard_client, "junior@dash.test")
    response = dashboard_client.get("/bugs/bug-assigned")
    assert response.status_code == 200
    assert "Quantity was not checked." in response.text
    assert "Test passed." in response.text
    assert "raise ValueError()" in response.text
    assert "reviewer-note" in response.text
    assert 'class="added"' in response.text
    assert 'class="removed"' in response.text
    assert "TL;DR" in response.text
    assert "abc1234" in response.text
    assert "Handle cart quantities" in response.text
    assert "2.75 s" in response.text
    assert "Replayed from cache" in response.text
    assert "Elevated risk requires review." in response.text
    assert "Wake a human: automation cannot be trusted here" in response.text
    assert dashboard_client.get("/bugs/bug-unassigned").status_code == 403
    assert dashboard_client.get("/bugs/bug-private").status_code == 404


def test_missing_project_returns_404(dashboard_client: TestClient) -> None:
    login(dashboard_client, "lead@dash.test")
    assert dashboard_client.get("/projects/9999").status_code == 404


def test_github_connection_is_scoped_and_hides_token(dashboard_client, monkeypatch):
    from unittest.mock import Mock
    from server import pulls
    monkeypatch.setenv("SECUREFIX_GITHUB_1", "team/shop:main")
    monkeypatch.setenv("SECUREFIX_GITHUB_TOKEN", "hidden-value")
    get = Mock(return_value=Mock(status_code=200))
    monkeypatch.setattr(pulls.requests, "get", get)
    login(dashboard_client, "lead@dash.test")
    path = "/projects/1/github/check"
    response = dashboard_client.post(path, follow_redirects=True)
    assert "PR read access verified" in response.text
    assert "team/shop:main" in response.text
    assert "hidden-value" not in response.text
    assert dashboard_client.post("/projects/2/github/check").status_code == 404
    login(dashboard_client, "junior@dash.test")
    assert dashboard_client.post(path).status_code == 403
    assert get.call_count == 3


def test_workspace_scoped_to_reviewer_company(dashboard_client):
    login(dashboard_client, "lead@dash.test")
    for view in ("overview", "pulls", "approvals", "team", "activity", "scans"):
        response = dashboard_client.get(f"/workspace?view={view}")
        assert response.status_code == 200
        assert "Private Shop" not in response.text
    dashboard_client.get("/logout")
    login(dashboard_client, "junior@dash.test")
    assert dashboard_client.get("/workspace").status_code == 403
