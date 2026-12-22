from fastapi.testclient import TestClient
from sqlalchemy import create_engine, inspect
from sqlalchemy.pool import StaticPool

from server.db import Base
from server.main import app
from server.models import hash_password, verify_password


def test_hash_password_uses_unique_salts() -> None:
    first_hash = hash_password("demo123")
    second_hash = hash_password("demo123")

    assert first_hash != second_hash
    salt_hex, digest_hex = first_hash.split("$")
    assert len(bytes.fromhex(salt_hex)) == 16
    assert len(bytes.fromhex(digest_hex)) == 32


def test_verify_password_accepts_correct_password() -> None:
    assert verify_password("demo123", hash_password("demo123"))


def test_verify_password_rejects_incorrect_or_malformed_hash() -> None:
    stored_hash = hash_password("demo123")

    assert not verify_password("wrong", stored_hash)
    assert not verify_password("demo123", "not-a-valid-hash")


def test_database_tables_can_be_created() -> None:
    test_engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    try:
        Base.metadata.create_all(bind=test_engine)
        table_names = set(inspect(test_engine).get_table_names())
        assert table_names == {"companies", "users", "projects", "scans", "bugs", "pull_requests", "activity", "tasks"}
    finally:
        Base.metadata.drop_all(bind=test_engine)
        test_engine.dispose()


def test_health_endpoint() -> None:
    with TestClient(app) as client:
        response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"ok": True}


def test_root_endpoint() -> None:
    with TestClient(app) as client:
        response = client.get("/", follow_redirects=False)

    assert response.status_code == 302
    assert response.headers["location"] == "/login"


def test_info_endpoint() -> None:
    with TestClient(app) as client:
        response = client.get("/api/info")

    assert response.status_code == 200
    assert response.json() == {"project": "SecureFix", "version": "0.1.0"}
