"""Run an isolated, one-repository GitHub PR exercise."""
import argparse
import base64
import getpass
import hashlib
import os
from pathlib import Path
import re
import secrets
import subprocess
import tempfile
from unittest.mock import patch

import uvicorn
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from cli.main import _ingest_payload, clean_revision
from engine.fixer import FixProposal
from engine.pipeline import scan_project
from server.db import Base, get_db
from server.models import Company, Project, PullRequest, User, hash_password


def prepare(root, severity):
    def git(*args):
        subprocess.run(["git", *args], cwd=root, check=True)

    git("init", "-b", "main")
    (root / "cart.py").write_text("def total(price, quantity):\n    return price + quantity\n")
    (root / "tests").mkdir()
    (root / "tests/test_cart.py").write_text(
        "from cart import total\n\ndef test_total():\n    assert total(7, 3) == 21\n"
    )
    git("add", "cart.py", "tests/test_cart.py")
    git("-c", "user.name=SecureFix", "-c", "user.email=demo@example.invalid",
        "commit", "-m", "Add a failing cart test")
    revision = clean_revision(root)
    if severity == "ai":
        report = scan_project(str(root), use_llm=True)
    else:
        proposal = FixProposal("The cart adds quantity to price.", severity, 1.0,
                               [dict(file="cart.py", old="price + quantity", new="price * quantity")],
                               "Deterministic demo proposal. Multiply unit price by quantity.")
        with patch("engine.pipeline.propose_rule", return_value=proposal):
            report = scan_project(str(root))
    if not revision or revision != clean_revision(root):
        raise SystemExit("Fixture checkout changed unexpectedly.")
    report["revision"] = revision
    if severity not in {"high", "ai"} and not report["summary"]["test_verified"]:
        raise SystemExit("Verification failed. No push attempted. Check pytest or the AI configuration.")
    return report


def push_initial(root, repo, token):
    auth = base64.b64encode(f"x-access-token:{token}".encode()).decode()
    env = dict(PATH=os.environ["PATH"], HOME=str(root), GIT_CONFIG_NOSYSTEM="1",
               GIT_TERMINAL_PROMPT="0", GIT_CONFIG_COUNT="1",
               GIT_CONFIG_KEY_0="http.extraHeader", GIT_CONFIG_VALUE_0="Authorization: Basic " + auth)
    url = f"https://github.com/{repo}.git"
    refs = subprocess.check_output(["git", "ls-remote", url], env=env, cwd=root)
    if refs.strip():
        raise SystemExit("Use a new empty repository. Nothing pushed.")
    subprocess.run(["git", "push", url, "HEAD:refs/heads/main"], cwd=root, env=env, check=True)


def serve(directory, report, open_browser=False, junit=None):
    from server.main import app

    engine = create_engine(f"sqlite:///{directory}/demo.db", connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    password = secrets.token_urlsafe(12)
    upload = secrets.token_urlsafe(32)
    with Session(engine) as db:
        company = Company(name="GitHub demo")
        db.add_all([User(company=company, role="lead", email="lead@example.org", name="Demo Lead",
                         password_hash=hash_password(password)),
                    Project(id=1, company=company, name="Cart demo",
                            token_hash=hashlib.sha256(upload.encode()).hexdigest())])
        db.commit()

    def demo_db():
        with Session(engine) as db:
            yield db

    app.dependency_overrides[get_db] = demo_db
    try:
        with TestClient(app) as client:
            response = client.post("/api/ingest", json=_ingest_payload(report),
                                   headers={"Authorization": f"Bearer {upload}"})
            response.raise_for_status()
            if junit:
                from integrations.github.monitor import collect
                result = collect(junit.name, dict(GITHUB_WORKSPACE=str(junit.parent),
                                                 GITHUB_JOB=junit.stem, GITHUB_RUN_ID="local",
                                                 GITHUB_REPOSITORY="Local test results", GITHUB_REF_NAME="local"))
                response = client.post("/api/ingest", json=result,
                                       headers={"Authorization": f"Bearer {upload}"})
                response.raise_for_status()
        with Session(engine) as db:
            for job in db.scalars(select(PullRequest)):
                print(job.url or job.error or "Waiting for approval")
        print("http://127.0.0.1:8765/projects/1  Login: lead@example.org  Password:", password)
        if open_browser:
            from threading import Timer
            import webbrowser
            Timer(1.2, webbrowser.open, args=["http://127.0.0.1:8765/login"]).start()
        uvicorn.run(app, host="127.0.0.1", port=8765)
    finally:
        app.dependency_overrides.pop(get_db, None)
        engine.dispose()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--local", action="store_true", help="Preview without GitHub or a token")
    parser.add_argument("repo", nargs="?", help="New empty GitHub repository, OWNER/NAME")
    parser.add_argument("--mode", choices=["low", "medium", "high", "ai"], default="low")
    parser.add_argument("--open", action="store_true", help="Open the local dashboard in your browser")
    parser.add_argument("--junit", type=Path, help="Show existing JUnit results in the local dashboard")
    parser.add_argument("--browser", action="store_true", help="Run the local Playwright cart repair")
    args = parser.parse_args()
    if args.browser and (not args.local or args.mode != "low"):
        parser.error("--browser requires --local without --mode")
    if args.junit and (not args.local or not args.junit.is_file()):
        parser.error("--junit needs --local and a readable XML file")
    if os.environ.get("SECUREFIX_ENV", "local") != "local":
        parser.error("Demo is available only in local mode")
    if args.local and args.repo:
        parser.error("Omit the repository for --local")
    if not args.local and not re.fullmatch(r"[A-Za-z0-9-]+/[A-Za-z0-9_][A-Za-z0-9_.-]*", args.repo or ""):
        parser.error("Expected OWNER/NAME")
    os.environ.pop("SECUREFIX_GITHUB_TOKEN", None)
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory) / "cart"
        root.mkdir()
        if args.browser:
            fixture = Path(__file__).resolve().parents[1] / "examples/browser_cart"
            report = scan_project(str(fixture), frontend=True)
            if not report["summary"]["browser_verified"]:
                raise SystemExit("Browser repair did not verify. Check Chrome or Playwright Chromium.")
        else:
            report = prepare(root, args.mode)
        if args.local:
            os.environ.pop("SECUREFIX_GITHUB_1", None)
            os.environ["SESSION_SECRET"] = secrets.token_urlsafe(32)
            serve(directory, report, args.open, args.junit)
            return
        if input(f"Push demo main to {args.repo} and enable PR creation? Type yes: ") != "yes":
            return
        token = getpass.getpass("GitHub fine-grained token (hidden): ").strip()
        if not token:
            raise SystemExit("Missing token")
        push_initial(root, args.repo, token)
        os.environ.update(SECUREFIX_GITHUB_1=args.repo + ":main", SECUREFIX_GITHUB_TOKEN=token,
                          SESSION_SECRET=secrets.token_urlsafe(32))
        serve(directory, report, args.open)


if __name__ == "__main__":
    main()
