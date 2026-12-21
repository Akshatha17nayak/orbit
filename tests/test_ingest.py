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
    assert "scan_id" in schema["properties"]
    assert "bugs" in schema["properties"]
    assert "scan" not in schema["properties"]


def test_engine_pipeline_cli_payload_is_accepted_by_ingest(
    ingest_client, monkeypatch, tmp_path: Path
) -> None:
    from types import SimpleNamespace
    from uuid import uuid4

    import engine.pipeline as pipeline
    from cli.main import _ingest_payload
    from engine.models import Bug as EngineBug

    client, _ = ingest_client
    project_dir = tmp_path / "engine-project"
    project_dir.mkdir()
    (project_dir / "sample.py").write_text("def sample():\n    return True\n")

    engine_bug = EngineBug(
        id=str(uuid4()),
        category="input_validation",
        severity="medium",
        file="sample.py",
        line=1,
        function="sample",
        test_id="test_sample",
        status="detected",
        root_cause="The sample input was not checked.",
        design_note="Validate the input first.",
        evidence_before="The invalid input passed.",
        evidence_after="",
        diff="",
        verify_reason="A test reproduced the issue.",
        attempts=0,
        llm_confidence=0.8,
    )
    monkeypatch.setattr(
        pipeline,
        "run_tests",
        lambda _: SimpleNamespace(junit_path=None, isolation="reduced"),
    )
    monkeypatch.setattr(pipeline, "_scan_static_safe", lambda _: [engine_bug])

    engine_report = pipeline.scan_project(str(project_dir), use_llm=False, verify=False)
    upload_payload = _ingest_payload(engine_report)
    assert "scan" not in upload_payload
    assert upload_payload["scan_id"] == engine_report["scan"]["id"]
    upload_payload["bugs"][0]["message"] = "Extra engine-owned field"
    upload_payload["bugs"][0]["trace"] = "Extra engine-owned field"
    upload_payload["bugs"][0]["related_files"] = ["other.py"]

    response = client.post(
        "/api/ingest",
        headers={"Authorization": f"Bearer {PROJECT_TOKEN}"},
        json=upload_payload,
    )
    assert response.status_code == 200
    assert response.json() == {"scan_id": upload_payload["scan_id"], "bugs": 1}
