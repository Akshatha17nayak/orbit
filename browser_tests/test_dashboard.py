"""Use a temporary database and a real HTTP server. No GitHub or model access."""
import hashlib
import os
from pathlib import Path
import socket
import threading
import time

import pytest
from playwright.sync_api import sync_playwright, expect
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
import uvicorn

from cli.main import _ingest_payload
from integrations.github.monitor import collect, upload
from scripts.github_demo import prepare
from server.db import Base, get_db
from server.main import app
from server.models import Company, Project, User, hash_password


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    folder = tmp_path_factory.mktemp("browser")
    fixture = folder / "fixture"
    fixture.mkdir()
    verified = prepare(fixture, "medium")
    db_engine = create_engine(f"sqlite:///{folder}/ui.db", connect_args={"check_same_thread": False})
    Base.metadata.create_all(db_engine)
    token = "browser-fixture-upload-only"
    with Session(db_engine) as db:
        company = Company(name="Browser Lab")
        db.add_all([User(company=company, name="Reviewer", role="lead", email="lead@example.org",
                         password_hash=hash_password("test-only")),
                    Project(id=1, company=company, name="Cart demo",
                            token_hash=hashlib.sha256(token.encode()).hexdigest())])
        db.commit()

    def temporary_db():
        with Session(db_engine) as db:
            yield db

    with pytest.MonkeyPatch.context() as patch, socket.socket() as sock:
        patch.delenv("SECUREFIX_GITHUB_1", raising=False)
        patch.setitem(app.dependency_overrides, get_db, temporary_db)
        sock.bind(("127.0.0.1", 0))
        origin = f"http://127.0.0.1:{sock.getsockname()[1]}"
        server = uvicorn.Server(uvicorn.Config(app, log_level="error"))
        thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        thread.start()
        try:
            for _ in range(100):
                if server.started:
                    break
                time.sleep(.05)
            assert server.started
            upload(_ingest_payload(verified), origin, token)
            xml = folder / "playwright.xml"
            xml.write_text('<testsuite><testcase classname="chromium" name="cart opens"/>'
                           '<testcase classname="webkit" name="checkout"><failure>private log</failure>'
                           '</testcase></testsuite>')
            data = collect(xml.name, dict(GITHUB_WORKSPACE=str(folder), GITHUB_REPOSITORY="example/cart",
                                         GITHUB_RUN_ID="42", GITHUB_REF_NAME="main", GITHUB_JOB="Playwright"))
            upload(data, origin, token)
            yield origin
        finally:
            server.should_exit = True
            thread.join(timeout=5)
            db_engine.dispose()


@pytest.fixture(scope="module")
def browser():
    with sync_playwright() as pw:
        channel = os.getenv("SECUREFIX_BROWSER_CHANNEL")
        if not channel and Path("/Applications/Google Chrome.app").exists():
            channel = "chrome"
        instance = pw.chromium.launch(channel=channel, headless=True)
        yield instance
        instance.close()


@pytest.fixture
def page(browser, site):
    tab = browser.new_page()
    tab.set_default_timeout(5000)
    errors = []
    tab.on("pageerror", lambda e: errors.append(str(e)))
    tab.goto(site + "/login")
    yield tab
    tab.context.close()
    assert not errors


def login(page):
    page.get_by_label("Email").fill("lead@example.org")
    page.get_by_label("Password").fill("test-only")
    page.get_by_role("button", name="Log in").click()
    page.get_by_role("link", name="Project Cart demo").click()
    expect(page.get_by_role("heading", name="Review queue")).to_be_visible()


def test_session_and_themes(page, site):
    page.goto(site + "/projects")
    expect(page).to_have_url(site + "/login")
    page.get_by_role("button", name="Dark mode").click()
    login(page)
    expect(page.locator("html")).to_have_attribute("data-theme", "dark")
    page.get_by_role("button", name="Light mode").click()
    page.reload()
    expect(page.locator("html")).to_have_attribute("data-theme", "light")
    page.get_by_role("link", name="Log out").click()
    expect(page).to_have_url(site + "/login")


def test_ci_run_filter_and_mobile_layout(page):
    page.set_viewport_size({"width": 390, "height": 844})
    login(page)
    expect(page.get_by_text("2 tests · 1 passed · 1 failed · 0 skipped")).to_be_visible()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.get_by_role("link", name="Workspace", exact=True).click()
    page.get_by_role("link", name="Scans", exact=True).click()
    page.get_by_role("link", name="CI ·").click()
    expect(page.locator("tbody tr")).to_have_count(1)
    expect(page.locator("tbody")).to_contain_text("webkit::checkout")
    page.get_by_label("Filter by status").select_option("test_verified")
    page.get_by_role("button", name="Apply").click()
    expect(page.get_by_text("No bugs match this view.")).to_be_visible()


def test_reviewer_decisions(page):
    login(page)
    page.locator("tbody tr").filter(has_text="test verified").get_by_role("link").click()
    expect(page.locator(".comparison")).to_contain_text("price * quantity")
    page.get_by_role("button", name="Reject").click()
    expect(page.get_by_text("Add a comment explaining why the fix is rejected.")).to_be_visible()
    page.get_by_label("Decision comment").fill("Check edge cases")
    page.get_by_role("button", name="Reject").click()
    expect(page.locator(".decision-card h2")).to_have_text("rejected")
    page.get_by_role("button", name="Approve").click()
    expect(page.locator(".decision-card h2")).to_have_text("approved")
