import hashlib
import json
from collections.abc import Generator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from server.db import Base, get_db
from server.main import MAX_REPORT_BYTES, app
from server.models import Bug, Company, Project

PROJECT_TOKEN = "test-project-secret-token"


@pytest.fixture()
def ingest_client() -> Generator[tuple[TestClient, Session], None, None]:
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    session = Session(engine, expire_on_commit=False)
    company = Company(name="Ingest Test Co")
    session.add(company)
    session.flush()
    session.add(
        Project(
            company_id=company.id,
            name="Ingest Test Project",
            token_hash=hashlib.sha256(PROJECT_TOKEN.encode()).hexdigest(),
        )
    )
    session.commit()

    def override_get_db() -> Generator[Session, None, None]:
        yield session

    app.dependency_overrides[get_db] = override_get_db
    try:
        with TestClient(app) as client:
            yield client, session
    finally:
        app.dependency_overrides.clear()
        session.close()
        engine.dispose()


def sample_payload() -> dict:
    return json.loads(
        (Path(__file__).resolve().parents[1] / "docs" / "sample_report.json").read_text()
    )


def test_ingest_stores_scan_and_bugs(ingest_client) -> None:
    client, session = ingest_client
    response = client.post(
        "/api/ingest",
        headers={"Authorization": f"Bearer {PROJECT_TOKEN}"},
        json=sample_payload(),
    )
    assert response.status_code == 200
    assert response.json() == {
        "scan_id": "8c3a61d8-4d0f-4ca8-9e3e-1a589f9ee2b0",
        "bugs": 1,
    }
    bug = session.scalar(select(Bug).where(Bug.id == "5d208393-7731-4bde-824d-e074275fe700"))
    assert bug is not None
    assert bug.decision == "none"
    assert bug.assignee_id is None
    assert bug.risk is None
    assert bug.recommended_action is None
    assert bug.policy_findings is None
    assert bug.suspect_commit is None
    assert bug.time_to_fix_s is None
    assert bug.from_cache is None


def test_ingest_stores_optional_policy_and_review_fields(ingest_client) -> None:
    client, session = ingest_client
    report = sample_payload()
    report["scan_id"] = "09a4db7a-3df3-4bd2-9f6a-77289ad42fc0"
    report["bugs"][0].update(
        {
            "risk": "high",
            "recommended_action": "Wake a human: automation cannot be trusted here",
            "policy_findings": ["Patch touches protected path: pytest.ini."],
            "suspect_commit": {
                "sha": "abc1234",
                "subject": "Fix cart edge case",
                "author": "Demo Author",
                "age": "2 hours ago",
            },
            "time_to_fix_s": 2.75,
            "from_cache": True,
        }
    )
    response = client.post(
        "/api/ingest",
        headers={"Authorization": f"Bearer {PROJECT_TOKEN}"},
        json=report,
    )
    assert response.status_code == 200
    bug = session.scalar(select(Bug).where(Bug.id == report["bugs"][0]["id"]))
    assert bug is not None
    assert bug.risk == "high"
    assert bug.recommended_action.startswith("Wake")
    assert json.loads(bug.policy_findings) == report["bugs"][0]["policy_findings"]
    assert json.loads(bug.suspect_commit) == report["bugs"][0]["suspect_commit"]
    assert bug.time_to_fix_s == 2.75
    assert bug.from_cache is True


def test_ingest_requires_valid_bearer_token(ingest_client) -> None:
    client, _ = ingest_client
    assert client.post("/api/ingest", json=sample_payload()).status_code == 401
    assert client.post(
        "/api/ingest",
        headers={"Authorization": "Bearer wrong-token"},
        json=sample_payload(),
    ).status_code == 401


def test_ingest_rejects_invalid_report_and_ignores_unknown_fields(ingest_client) -> None:
    client, _ = ingest_client
    invalid = sample_payload()
    invalid["bugs"][0]["status"] = "unknown"
    response = client.post(
        "/api/ingest",
        headers={"Authorization": f"Bearer {PROJECT_TOKEN}"},
        json=invalid,
    )
    assert response.status_code == 422

    valid_with_extra = sample_payload()
    valid_with_extra["not_in_contract"] = {"ignored": True}
    valid_with_extra["bugs"][0]["future_field"] = "ignored"
    response = client.post(
        "/api/ingest",
        headers={"Authorization": f"Bearer {PROJECT_TOKEN}"},
        json=valid_with_extra,
    )
    assert response.status_code == 200


def test_ingest_rejects_duplicate_scan_id(ingest_client) -> None:
    client, _ = ingest_client
    headers = {"Authorization": f"Bearer {PROJECT_TOKEN}"}
    report = sample_payload()
    assert client.post("/api/ingest", headers=headers, json=report).status_code == 200
    assert client.post("/api/ingest", headers=headers, json=report).status_code == 409


def test_ingest_enforces_declared_and_actual_size_limits(ingest_client) -> None:
    client, _ = ingest_client
    headers = {
        "Authorization": f"Bearer {PROJECT_TOKEN}",
        "Content-Length": str(MAX_REPORT_BYTES + 1),
    }
    assert client.post("/api/ingest", headers=headers, content=b"{}").status_code == 413

    headers = {"Authorization": f"Bearer {PROJECT_TOKEN}"}
    response = client.post("/api/ingest", headers=headers, content=b" " * (MAX_REPORT_BYTES + 1))
    assert response.status_code == 413


def test_ingest_schema_is_available_in_swagger_openapi() -> None:
    operation = app.openapi()["paths"]["/api/ingest"]["post"]
    parameters = {parameter["name"]: parameter for parameter in operation["parameters"]}
    assert "Authorization" in parameters
    assert operation["requestBody"]["required"] is True
    schema = operation["requestBody"]["content"]["application/json"]["schema"]
    assert "schema_version" in schema["properties"]
    assert "bugs" in schema["properties"]


@pytest.mark.parametrize("severity,count", [("low", 1), ("medium", 0), ("high", 0)])
def test_publish_on_ingest(ingest_client, monkeypatch, severity, count):
    from server import pulls
    client, session = ingest_client
    monkeypatch.setenv("SECUREFIX_GITHUB_1", "team/shop:main")
    calls = []
    monkeypatch.setattr(pulls, "publish", lambda job, bug: calls.append(job.target) or "https://github.com/team/shop/pull/1")
    payload = sample_payload()
    payload["revision"] = "a" * 40
    payload["bugs"][0].update(status="test_verified", severity=severity, llm_confidence=0.95, diff="+example")
    response = client.post("/api/ingest", headers={"Authorization": f"Bearer {PROJECT_TOKEN}"}, json=payload)
    assert response.status_code == 200
    assert calls == ["team/shop:main"] * count


def test_external_verified_claim_cannot_queue_production_pr(ingest_client, monkeypatch):
    from server import main
    from server.models import PullRequest, Task
    client, db = ingest_client
    monkeypatch.setattr(main, "PRODUCTION", True)
    monkeypatch.setenv("SECUREFIX_GITHUB_1", "team/demo:main")
    payload = sample_payload()
    payload.update(revision="a"*40, isolation="docker")
    payload["bugs"][0].update(status="test_verified", severity="low", complexity="easy",
                              llm_confidence=.99, diff="+return 42")
    assert client.post("/api/ingest", json=payload,
                       headers={"Authorization": f"Bearer {PROJECT_TOKEN}"}).status_code == 200
    assert db.scalar(select(PullRequest)) is None
    assert db.scalar(select(Task)) is None


def test_trusted_scan_schedules_durable_job(ingest_client, monkeypatch):
    from server import main, queueing
    from server.models import PullRequest, Task
    client, db = ingest_client
    monkeypatch.setattr(main, "PRODUCTION", True)
    monkeypatch.setattr(queueing, "PRODUCTION", True)
    monkeypatch.setenv("SECUREFIX_GITHUB_1", "team/demo:main")
    payload = sample_payload()
    payload.update(revision="a"*40, isolation="docker")
    payload["bugs"][0].update(status="test_verified", severity="low", complexity="easy",
                              llm_confidence=.99, diff="+return 42")
    report = main.IngestReport.model_validate_json(json.dumps(payload))
    main.store_report(db, db.get(Project, 1), report, worker=True)
    assert db.scalar(select(PullRequest)).verified_digest
    assert db.scalar(select(Task)).kind == "publish"


def test_push_trigger_authenticates_and_filters(ingest_client, monkeypatch):
    from server import hooks
    import hmac
    client, db = ingest_client
    monkeypatch.setattr(hooks, "PRODUCTION", True)
    monkeypatch.setenv("GITHUB_WEBHOOK_SECRET_1", "fixture")
    monkeypatch.setenv("SECUREFIX_GITHUB_1", "team/demo:main")
    path = "/hooks/github/1"
    assert client.post(path, content=b"{}").status_code == 403
    for branch, expected in (("dev", False), ("main", True), ("main", False)):
        data = json.dumps(dict(repository=dict(full_name="team/demo"), ref="refs/heads/" + branch)).encode()
        sig = hmac.new(b"fixture", data, hashlib.sha256).hexdigest()
        response = client.post(path, content=data, headers={"x-github-event": "push",
                               "x-hub-signature-256": "sha256=" + sig})
        assert response.json() == {"queued": expected}
