from collections.abc import Generator

import pytest
from fastapi import Depends
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from server.auth import require_role, require_user
from server.db import Base, get_db
from server.main import app
from server.models import Company, User, hash_password


@pytest.fixture()
def auth_client() -> Generator[TestClient, None, None]:
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    connection = engine.connect()
    transaction = connection.begin()
    session = Session(bind=connection, expire_on_commit=False)
    company = Company(name="Auth Test Co")
    session.add(company)
    session.flush()
    session.add_all(
        [
            User(
                company_id=company.id,
                name="Test Lead",
                email="lead@test.com",
                password_hash=hash_password("demo123"),
                role="lead",
            ),
            User(
                company_id=company.id,
                name="Test Junior",
                email="junior@test.com",
                password_hash=hash_password("demo123"),
                role="junior",
            ),
        ]
    )
    session.flush()

    def override_get_db() -> Generator[Session, None, None]:
        yield session

    app.dependency_overrides[get_db] = override_get_db

    async def senior_only(user: User = Depends(require_role("lead", "senior"))):
        return {"name": user.name}

    async def signed_in(user: User = Depends(require_user)):
        return {"name": user.name}

    app.get("/__auth-test/senior")(senior_only)
    app.get("/__auth-test/user")(signed_in)
    try:
        with TestClient(app, follow_redirects=False) as client:
            yield client
    finally:
        app.router.routes[:] = [
            route
            for route in app.router.routes
            if getattr(route, "path", None)
            not in {"/__auth-test/senior", "/__auth-test/user"}
        ]
        app.dependency_overrides.clear()
        session.close()
        transaction.rollback()
        connection.close()
        engine.dispose()


def test_login_page_renders(auth_client: TestClient) -> None:
    response = auth_client.get("/login")
    assert response.status_code == 200
    assert "Log in to SecureFix" in response.text


def test_root_redirects_to_login_when_signed_out(auth_client: TestClient) -> None:
    response = auth_client.get("/", follow_redirects=False)
    assert response.status_code == 302
    assert response.headers["location"] == "/login"


def test_root_redirects_to_projects_when_signed_in(auth_client: TestClient) -> None:
    auth_client.post(
        "/login", data={"email": "lead@test.com", "password": "demo123"}
    )
    response = auth_client.get("/", follow_redirects=False)
    assert response.status_code == 302
    assert response.headers["location"] == "/projects"


def test_valid_login_sets_session_and_logout_clears_it(auth_client: TestClient) -> None:
    response = auth_client.post(
        "/login", data={"email": "lead@test.com", "password": "demo123"}
    )
    assert response.status_code == 303
    assert response.headers["location"] == "/projects"
    assert "session=" in response.headers["set-cookie"]

    protected = auth_client.get("/__auth-test/user")
    assert protected.status_code == 200
    assert protected.json() == {"name": "Test Lead"}

    logged_out = auth_client.get("/logout")
    assert logged_out.status_code == 303
    assert logged_out.headers["location"] == "/login"
    assert auth_client.get("/__auth-test/user").status_code == 302


def test_invalid_login_is_rejected_with_flash_message(auth_client: TestClient) -> None:
    response = auth_client.post(
        "/login", data={"email": "lead@test.com", "password": "wrong"}
    )
    assert response.status_code == 303
    assert response.headers["location"] == "/login"
    page = auth_client.get("/login")
    assert page.status_code == 200
    assert "Email or password is incorrect." in page.text


def test_signed_out_user_redirects_and_junior_is_forbidden(auth_client: TestClient) -> None:
    assert auth_client.get("/__auth-test/senior").status_code == 302

    auth_client.post(
        "/login", data={"email": "junior@test.com", "password": "demo123"}
    )
    assert auth_client.get("/__auth-test/senior").status_code == 403


def test_github_numeric_id_login_and_invalid_state(auth_client, monkeypatch):
    from server import access
    from urllib.parse import urlparse, parse_qs
    from unittest.mock import Mock
    monkeypatch.setattr(access, "ORIGIN", "https://test.example")
    monkeypatch.setenv("GITHUB_CLIENT_ID", "client")
    monkeypatch.setenv("GITHUB_CLIENT_SECRET", "secret")
    monkeypatch.setenv("SECUREFIX_IDENTITIES", '{"789":"lead@test.com"}')
    monkeypatch.setattr(access.requests, "post", Mock(return_value=Mock(json=lambda: {"access_token": "one-use"})))
    monkeypatch.setattr(access.requests, "get", Mock(return_value=Mock(json=lambda: {"id": 789})))
    assert auth_client.get("/auth/callback?code=a&state=bad").status_code == 403
    response = auth_client.get("/auth/github", follow_redirects=False)
    state = parse_qs(urlparse(response.headers["location"]).query)["state"][0]
    result = auth_client.get(f"/auth/callback?code=a&state={state}", follow_redirects=False)
    assert result.status_code == 303
    assert "one-use" not in result.headers["set-cookie"]
    assert auth_client.get("/projects").status_code == 200
