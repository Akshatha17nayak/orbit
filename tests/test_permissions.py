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
def permission_client() -> Generator[tuple[TestClient, dict[str, int], Session], None, None]:
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    session = Session(engine, expire_on_commit=False)
    company = Company(name="Permission Matrix Co")
    session.add(company)
    session.flush()
    lead = User(
        company_id=company.id,
        name="Matrix Lead",
        email="lead@matrix.test",
        password_hash=hash_password("demo123"),
        role="lead",
    )
    senior = User(
        company_id=company.id,
        name="Matrix Senior",
        email="senior@matrix.test",
        password_hash=hash_password("demo123"),
        role="senior",
    )
    junior = User(
        company_id=company.id,
        name="Matrix Junior",
        email="junior@matrix.test",
        password_hash=hash_password("demo123"),
        role="junior",
    )
    project = Project(
        company_id=company.id,
        name="Matrix Project",
        token_hash=hashlib.sha256(b"matrix-token").hexdigest(),
    )
    session.add_all([lead, senior, junior, project])
    session.flush()
    scan = Scan(
        id="matrix-scan",
        project_id=project.id,
        started_at=datetime(2026, 12, 21),
        duration_s=1,
        isolation="docker",
        tool_version="0.1",
        summary_json={},
    )
    session.add(scan)
    session.flush()
    session.add(
        Bug(
            id="1",
            scan_id=scan.id,
            category="matrix bug",
            severity="medium",
            file="src/matrix.py",
            line=5,
            function="check",
            test_id="matrix-test",
            status="test_verified",
            root_cause="Missing validation",
            design_note="Validate input",
            evidence_before="failed",
            evidence_after="passed",
            diff="+ validate input",
            verify_reason="Test passed",
            attempts=1,
            llm_confidence=0.9,
            assignee_id=junior.id,
            decision="none",
        )
    )
    session.commit()

    def override_get_db() -> Generator[Session, None, None]:
        yield session

    app.dependency_overrides[get_db] = override_get_db
    try:
        with TestClient(app, follow_redirects=False) as client:
            yield client, {
                "lead": lead.id,
                "senior": senior.id,
                "junior": junior.id,
            }, session
    finally:
        app.dependency_overrides.clear()
        session.close()
        engine.dispose()


@pytest.mark.parametrize(
    ("role", "expected"),
    [
        ("lead", (200, 200, 200, 303, 303, 200)),
        ("senior", (200, 200, 200, 303, 303, 200)),
        ("junior", (200, 200, 200, 403, 403, 200)),
        ("logged_out", (302, 302, 302, 302, 302, 302)),
    ],
)
def test_role_permission_matrix(permission_client, role, expected) -> None:
    client, ids, _ = permission_client
    if role != "logged_out":
        response = client.post(
            "/login",
            data={"email": f"{role}@matrix.test", "password": "demo123"},
        )
        assert response.status_code == 303

    responses = (
        client.get("/projects"),
        client.get("/projects/1"),
        client.get("/bugs/1"),
        client.post("/bugs/1/assign", data={"assignee_id": ids["junior"]}),
        client.post("/bugs/1/decision", data={"decision": "approved"}),
        client.get("/bugs/1/fix.md"),
    )
    assert tuple(response.status_code for response in responses) == expected


def test_ui_polish_rules_are_present(permission_client) -> None:
    client, _, session = permission_client
    assert "position: sticky" in client.get("/login").text
    client.post("/login", data={"email": "lead@matrix.test", "password": "demo123"})
    project_page = client.get("/projects/1")
    assert "overflow-x: auto" in project_page.text
    assert "status-chip.test_verified" in project_page.text
    bug_page = client.get("/bugs/1")
    assert "Reduced isolation" not in bug_page.text
    scan = session.get(Scan, "matrix-scan")
    scan.isolation = "host"
    session.commit()
    bug_page = client.get("/bugs/1")
    assert "Reduced isolation" in bug_page.text
    assert "instead of Docker" in bug_page.text
