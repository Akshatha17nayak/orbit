"""Run only on a dedicated host with a local Docker daemon and bounded storage."""
import base64
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import subprocess
import tempfile
import time

from sqlalchemy import select, or_
from server import github, pulls
from server.config import PRODUCTION
from server.db import SessionLocal, engine
from server.models import Task, Project, PullRequest, Bug
from server.queueing import record


def now():
    return datetime.now(timezone.utc).replace(tzinfo=None)


def claim(db):
    job = db.scalar(select(Task).where(or_(Task.state == "queued",
                    (Task.state == "running") & (Task.lease < now())))
                    .order_by(Task.id).limit(1).with_for_update(skip_locked=True))
    if job:
        if job.attempts >= 3:
            job.state, job.stage, job.active_key = "failed", "Worker lease expired", None
            db.commit()
            return None
        job.state = "running"
        job.stage = "Starting"
        job.attempts += 1
        job.lease = now() + timedelta(minutes=10)
        db.commit()
    return job


def stage(task, message):
    with SessionLocal.begin() as db:
        row = db.get(Task, task.id, with_for_update=True)
        if row.attempts != task.attempts or row.state != "running":
            raise RuntimeError("Lease lost")
        row.stage = message
        row.lease = now() + timedelta(minutes=10)


def scan(task):
    from cli.main import _ingest_payload
    from engine.pipeline import scan_project
    from server.main import IngestReport, store_report
    stage(task, "Fetching repository")
    repo, branch = github.split_target(task.target)
    token = github.credential(task.project_id, repo)
    auth = base64.b64encode(f"x-access-token:{token}".encode()).decode()
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder) / "source"
        env = dict(PATH=os.environ["PATH"], HOME=folder, GIT_CONFIG_NOSYSTEM="1",
                   GIT_TERMINAL_PROMPT="0", GIT_CONFIG_COUNT="1",
                   GIT_CONFIG_KEY_0="http.extraHeader", GIT_CONFIG_VALUE_0="Authorization: Basic " + auth)
        subprocess.run(["git", "clone", "--depth=1", "--no-tags", "--single-branch",
                        "--branch", branch, f"https://github.com/{repo}.git", str(root)],
                       env=env, capture_output=True, check=True, timeout=120)
        revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=root, text=True).strip()
        if any(p.is_symlink() for p in root.rglob("*")):
            raise ValueError("Symlinks unsupported")
        stage(task, "Running isolated baseline tests")
        hybrid = os.getenv("SECUREFIX_AI_MODE", "off") == "fallback" and bool(os.getenv("LLM_API_KEY"))
        report = scan_project(str(root), use_llm=hybrid,
                              frontend=os.getenv(f"SECUREFIX_FRONTEND_{task.project_id}") == "1",
                              progress=lambda message: stage(task, message))
        stats = report["summary"]
        if "INPUT_USD_PER_MILLION" in os.environ and "OUTPUT_USD_PER_MILLION" in os.environ:
            stats["estimated_usd"] = round((stats["prompt_tokens"] * float(os.environ["INPUT_USD_PER_MILLION"]) +
                                           stats["completion_tokens"] * float(os.environ["OUTPUT_USD_PER_MILLION"])) / 1e6, 6)
        report["revision"] = revision
        payload = IngestReport.model_validate_json(json.dumps(_ingest_payload(report)))
        if payload.isolation != "docker":
            raise RuntimeError("Sandbox required")
        with SessionLocal() as db:
            row = db.get(Task, task.id, with_for_update=True)
            if row.attempts != task.attempts or task.target != pulls.target_for(task.project_id):
                raise RuntimeError("Target or lease changed")
            row.state, row.stage, row.active_key = "done", "Scan complete", None
            store_report(db, db.get(Project, task.project_id), payload, worker=True)


def execute(task):
    error = None
    try:
        if not PRODUCTION or task.target != pulls.target_for(task.project_id):
            raise RuntimeError("Worker configuration changed")
        if task.kind == "scan":
            scan(task)
            return
        stage(task, "Publishing verified diff")
        pulls.run_job(engine, task.bug_id)
        with SessionLocal() as db:
            job = db.get(PullRequest, task.bug_id)
            if not job.url:
                error = job.error or "Publication blocked by review policy"
    except Exception as exc:
        error = f"{type(exc).__name__} during {task.kind}. Check worker configuration and repository."
    with SessionLocal.begin() as db:
        row = db.get(Task, task.id, with_for_update=True)
        if row.attempts != task.attempts:
            return
        row.state, row.active_key = ("failed" if error else "done"), None
        row.stage = error or "PR available"
        record(db, row.project_id, "Worker", row.stage)


def main():
    from engine.sandbox import docker_available
    if not PRODUCTION or not docker_available():
        raise SystemExit("Set production configuration and build securefix-sandbox first")
    while True:
        with SessionLocal() as db:
            task = claim(db)
        if not task:
            time.sleep(3)
            continue
        print(json.dumps(dict(task=task.id, kind=task.kind, attempt=task.attempts)), flush=True)
        execute(task)


if __name__ == "__main__":
    main()
