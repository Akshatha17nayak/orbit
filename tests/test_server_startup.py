import json

from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from server.auth import authenticate_user
from server.db import Base
from server.models import Bug, Project, Scan, User
from server.seed import initialize_database


def test_empty_database_is_seeded_once_and_loads_bootstrap_report(tmp_path, monkeypatch):
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    bootstrap = tmp_path / "bootstrap_report.json"
    bootstrap.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "scan_id": "00000000-0000-0000-0000-000000000001",
                "started_at": "2026-12-22T00:00:00",
                "duration_s": 1.25,
                "isolation": "docker",
                "tool_version": "0.1.0",
                "summary": {"total": 1},
                "bugs": [
                    {
                        "id": "00000000-0000-0000-0000-000000000002",
                        "category": "Example finding",
                        "severity": "low",
                        "file": "shop/example.py",
                        "status": "detected",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setenv("SEED_PROJECT_TOKEN", "stable-test-token")
    monkeypatch.setenv("DEMO_PASSWORD", "custom-test-password")

    try:
        initialize_database(
            bind=engine, session_factory=factory, bootstrap_path=bootstrap
        )
        initialize_database(
            bind=engine, session_factory=factory, bootstrap_path=bootstrap
        )

        with Session(engine) as db:
            assert db.scalar(select(func.count(User.id))) == 3
            assert db.scalar(select(func.count(Project.id))) == 1
            assert db.scalar(select(func.count(Scan.id))) == 1
            assert db.scalar(select(func.count(Bug.id))) == 1
            assert db.scalar(select(Scan)).isolation == "docker"
            assert authenticate_user(db, "lead@demo.com", "wrong-password") is None
            assert (
                authenticate_user(db, "lead@demo.com", "custom-test-password")
                is not None
            )
    finally:
        engine.dispose()
