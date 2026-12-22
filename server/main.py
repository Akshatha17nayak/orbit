import hashlib
import json
import os
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from importlib import import_module
from pathlib import Path
import re
from urllib.parse import parse_qs
from uuid import UUID

from fastapi import BackgroundTasks, Depends, FastAPI, Header, HTTPException, Request
from fastapi.responses import RedirectResponse, Response
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from starlette.middleware.sessions import SessionMiddleware

from server.auth import authenticate_user, require_role, require_user
from server.db import get_db
from server import pulls, access, github, hooks
from server.models import Task, Activity
from server.review import paired_lines
from server.config import PRODUCTION, SECRET
from server.queueing import enqueue, schedule, record
from engine.policy import route
from engine.redact import redact
from server.models import PullRequest, Bug, Project, Scan, User


_production = os.environ.get("ENV", "").lower() == "production"
_session_secret = os.environ.get("SESSION_SECRET")
if _production and not _session_secret:
    raise RuntimeError("SESSION_SECRET is required when ENV=production")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    from server.seed import initialize_database

    initialize_database()
    yield


app = FastAPI(title="SecureFix API", lifespan=lifespan)
app.add_middleware(
    SessionMiddleware,
    secret_key=SECRET, max_age=28800,
    same_site="lax",
    https_only=PRODUCTION,
)
templates = Jinja2Templates(directory=str(Path(__file__).resolve().parent / "templates"))
app.middleware("http")(access.security)
app.include_router(access.router)
app.include_router(hooks.router)
templates.env.globals.update(production=PRODUCTION, oauth_enabled=access.oauth_enabled, route=route)


@app.get("/ready")
def ready(db: Session = Depends(get_db)):
    db.execute(select(Task.id).limit(1))
    if PRODUCTION and not access.oauth_enabled():
        raise HTTPException(503, "GitHub login unavailable")
    return {"ready": True}


MAX_REPORT_BYTES = 2 * 1024 * 1024


def _parse_unified_diff(diff: str) -> list[dict[str, object]]:
    """Split unified diff text into display rows with old/new line numbers."""
    rows: list[dict[str, object]] = []
    old_line: int | None = None
    new_line: int | None = None
    hunk = re.compile(r"^@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@")
    for text in diff.splitlines():
        match = hunk.match(text)
        if match:
            old_line, new_line = int(match.group(1)), int(match.group(2))
            rows.append({"kind": "hunk", "old": "", "new": "", "text": text})
        elif old_line is None and (
            text.startswith("+++")
            or text.startswith("---")
            or text.startswith("diff ")
            or text.startswith("index ")
        ):
            rows.append({"kind": "meta", "old": "", "new": "", "text": text})
        elif text.startswith("+") and not text.startswith("+++"):
            rows.append({"kind": "added", "old": "", "new": new_line if new_line is not None else "", "text": text[1:]})
            if new_line is not None:
                new_line += 1
        elif text.startswith("-") and not text.startswith("---"):
            rows.append({"kind": "removed", "old": old_line if old_line is not None else "", "new": "", "text": text[1:]})
            if old_line is not None:
                old_line += 1
        elif text.startswith("\\"):
            rows.append({"kind": "meta", "old": "", "new": "", "text": text})
        else:
            rows.append({"kind": "context", "old": old_line if old_line is not None else "", "new": new_line if new_line is not None else "", "text": text[1:] if text.startswith(" ") else text})
            if old_line is not None:
                old_line += 1
            if new_line is not None:
                new_line += 1
    return rows


templates.env.filters["unified_diff"] = _parse_unified_diff


class ReportBug(BaseModel):
    model_config = ConfigDict(extra="ignore", strict=True)

    id: UUID
    category: str
    method: str = Field(default="detection", pattern="^(detection|ai|rule)$")
    complexity: str = Field(default="unknown", pattern="^(unknown|easy|medium|hard)$")
    severity: str = Field(pattern=r"^(low|medium|high)$")
    file: str
    line: int | None = None
    function: str = ""
    test_id: str = ""
    status: str = Field(
        pattern=r"^(detected|reproduced|fix_generated|test_verified|fix_failed)$"
    )
    root_cause: str = ""
    design_note: str = ""
    evidence_before: str = ""
    evidence_after: str = ""
    diff: str = ""
    verify_reason: str = ""
    attempts: int = 0
    llm_confidence: float | None = None
    risk: str | None = None
    recommended_action: str | None = None
    policy_findings: list[str] | None = None
    suspect_commit: dict | None = None
    time_to_fix_s: float | None = Field(default=None, ge=0)
    from_cache: bool | None = None


class IngestReport(BaseModel):
    model_config = ConfigDict(extra="ignore", strict=True)

    schema_version: int = Field(ge=1, le=1)
    revision: str | None = Field(default=None, pattern=r"^[0-9a-f]{40}$")
    scan_id: UUID
    started_at: datetime
    duration_s: float = Field(ge=0)
    isolation: str
    tool_version: str
    summary: dict
    bugs: list[ReportBug]


class IngestResponse(BaseModel):
    scan_id: UUID
    bugs: int


def _take_flash_messages(request: Request) -> list[dict[str, str]]:
    messages = request.session.pop("_flash", [])
    return messages if isinstance(messages, list) else []


def _flash(request: Request, message: str, category: str = "info") -> None:
    messages = request.session.get("_flash", [])
    if not isinstance(messages, list):
        messages = []
    messages.append({"message": message, "category": category})
    request.session["_flash"] = messages


def _parse_json_text(value: str | None, expected_type: type):
    if not value:
        return expected_type()
    try:
        parsed = json.loads(value)
    except (TypeError, json.JSONDecodeError):
        return expected_type()
    return parsed if isinstance(parsed, expected_type) else expected_type()


@app.get("/")
def root(request: Request):
    if "text/html" in request.headers.get("accept", ""):
        return RedirectResponse("/projects", 303)
    return {"message": "Welcome to SecureFix API"}


@app.get("/health")
def health() -> dict[str, bool]:
    return {"ok": True}


@app.get("/api/info")
def api_info() -> dict[str, str]:
    return {"project": "SecureFix", "version": "0.1.0"}


@app.get("/login")
def login_page(request: Request, db: Session = Depends(get_db)):
    from server.auth import current_user
    if request.session.get("user_id") is not None and current_user(request, db):
        return RedirectResponse(url="/projects", status_code=303)
    return templates.TemplateResponse(
        request=request,
        name="login.html",
        context={"flash_messages": _take_flash_messages(request)},
    )


@app.post("/login")
async def login(request: Request, db: Session = Depends(get_db)):
    if PRODUCTION:
        raise HTTPException(403, "Use GitHub sign-in")
    # Parse ordinary browser form data without requiring the multipart package.
    form_body = (await request.body()).decode("utf-8", errors="replace")
    form = parse_qs(form_body, keep_blank_values=True)
    email = form.get("email", [""])[0]
    password = form.get("password", [""])[0]
    user = authenticate_user(db, email, password)
    if user is None:
        _flash(request, "Email or password is incorrect.", "error")
        return RedirectResponse(url="/login", status_code=303)

    request.session.clear()
    request.session["user_id"] = user.id
    return RedirectResponse(url="/projects", status_code=303)


@app.get("/logout")
def logout(request: Request):
    request.session.clear()
    return RedirectResponse(url="/login", status_code=303)


BUG_STATUSES = (
    "detected",
    "reproduced",
    "fix_generated",
    "test_verified",
    "fix_failed",
)


@app.get("/workspace")
def workspace(request: Request, view: str = "overview",
              current_user: User = Depends(require_role("lead", "senior")), db: Session = Depends(get_db)):
    if view not in {"overview", "activity", "pulls", "approvals", "team", "scans"}:
        raise HTTPException(404)
    projects = db.scalars(select(Project).filter_by(company_id=current_user.company_id)).all()
    names = {p.id: p.name for p in projects}
    context = {"current_user": current_user, "view": view, "names": names}
    if view == "team":
        context["team"] = db.scalars(select(User).filter_by(company_id=current_user.company_id)).all()
    elif view == "activity":
        context["events"] = db.scalars(select(Activity).where(Activity.project_id.in_(names))
                                       .order_by(Activity.id.desc()).limit(100)).all()
    elif view in {"pulls", "approvals"}:
        query = (select(Bug, PullRequest, Project.name).join(PullRequest, PullRequest.bug_id == Bug.id)
                 .join(Scan, Scan.id == Bug.scan_id).join(Project, Project.id == Scan.project_id)
                 .where(Project.company_id == current_user.company_id).order_by(Scan.started_at.desc()))
        if view == "pulls":
            context["reviews"] = db.execute(query.where(PullRequest.url.is_not(None)).limit(100)).all()
        else:
            context["reviews"] = [row for row in db.execute(query.where(
                PullRequest.url.is_(None), Bug.decision == "none")) if route(row[0]) == "approval"]
    else:
        query = select(Scan).where(Scan.project_id.in_(names)).order_by(Scan.started_at.desc())
        if view == "scans":
            context["scans"] = db.scalars(query.limit(100)).all()
        else:
            context["latest"] = [(p, db.scalar(query.where(Scan.project_id == p.id).limit(1))) for p in projects]
    return templates.TemplateResponse(request=request, name="workspace.html", context=context)


@app.get("/projects")
def projects_page(
    request: Request,
    current_user: User = Depends(require_user),
    db: Session = Depends(get_db),
):
    projects = db.scalars(
        select(Project)
        .where(Project.company_id == current_user.company_id)
        .order_by(Project.name)
    ).all()
    counts: dict[int, dict[str, int]] = {
        project.id: {status: 0 for status in BUG_STATUSES} for project in projects
    }
    if projects:
        count_query = (
            select(Scan.project_id, Bug.status, func.count(Bug.id))
            .join(Bug, Bug.scan_id == Scan.id)
            .join(Project, Project.id == Scan.project_id)
            .where(Project.company_id == current_user.company_id)
            .group_by(Scan.project_id, Bug.status)
        )
        if current_user.role == "junior":
            count_query = count_query.where(Bug.assignee_id == current_user.id)
        for project_id, status, count in db.execute(count_query):
            if status in BUG_STATUSES:
                counts[project_id][status] = count

    return templates.TemplateResponse(
        request=request,
        name="projects.html",
        context={
            "current_user": current_user,
            "projects": projects,
            "status_counts": counts,
            "statuses": BUG_STATUSES,
            "flash_messages": _take_flash_messages(request),
        },
    )


@app.get("/projects/{project_id}")
def project_detail_page(
    project_id: int,
    request: Request,
    status: str | None = None,
    scan_id: str | None = None,
    current_user: User = Depends(require_user),
    db: Session = Depends(get_db),
):
    project = db.scalar(
        select(Project).where(
            Project.id == project_id, Project.company_id == current_user.company_id
        )
    )
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")

    bugs_query = (
        select(Bug)
        .join(Scan, Scan.id == Bug.scan_id)
        .where(Scan.project_id == project.id)
        .order_by(Scan.started_at.desc(), Bug.id)
    )
    if current_user.role == "junior":
        bugs_query = bugs_query.where(Bug.assignee_id == current_user.id)
    selected_scan = None
    if scan_id:
        selected_scan = db.get(Scan, scan_id)
        if not selected_scan or selected_scan.project_id != project.id or current_user.role == "junior":
            raise HTTPException(404, "Scan not found")
        bugs_query = bugs_query.where(Bug.scan_id == scan_id)
    if status:
        bugs_query = bugs_query.where(Bug.status == status)
    bugs = db.scalars(bugs_query).all()
    target = pulls.target_for(project.id)
    jobs = db.scalars(select(PullRequest).where(
        PullRequest.bug_id.in_([bug.id for bug in bugs])
    )).all() if target and bugs else []

    return templates.TemplateResponse(
        request=request,
        name="project_detail.html",
        context={
            "current_user": current_user,
            "project": project,
            "bugs": bugs,
            "summary_bugs": summary_bugs,
            "latest_scan": latest_scan,
            "statuses": BUG_STATUSES,
            "jobs": {job.bug_id: job for job in jobs},
            "target": target,
            "has_token": github.configured(project.id),
            "tasks": db.scalars(select(Task).filter_by(project_id=project.id).order_by(Task.id.desc()).limit(8)).all(),
            "events": db.scalars(select(Activity).filter_by(project_id=project.id).order_by(Activity.id.desc()).limit(12)).all(),
            "history": db.scalars(select(Scan).filter_by(project_id=project.id).order_by(Scan.started_at.desc()).limit(8)).all(),
            "selected_scan": selected_scan,
            "selected_status": status or "",
            "flash_messages": _take_flash_messages(request),
        },
    )


@app.post("/projects/{project_id}/scan")
def request_scan(project_id: int, request: Request, current_user: User = Depends(require_role("lead", "senior")),
                 db: Session = Depends(get_db)):
    project = db.get(Project, project_id)
    if not project or project.company_id != current_user.company_id:
        raise HTTPException(404, "Project not found")
    target = pulls.target_for(project_id)
    if not PRODUCTION or not target or not github.configured(project_id):
        raise HTTPException(409, "Configure a production worker and GitHub App first")
    if not enqueue(db, project_id, target):
        raise HTTPException(409, "Scan already running")
    record(db, project_id, current_user.name, "Requested a scan")
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Scan already running") from None
    return RedirectResponse(f"/projects/{project_id}", 303)


@app.post("/projects/{project_id}/github/check")
def github_check(
    project_id: int,
    request: Request,
    current_user: User = Depends(require_role("lead", "senior")),
    db: Session = Depends(get_db),
):
    project = db.get(Project, project_id)
    if not project or project.company_id != current_user.company_id:
        raise HTTPException(status_code=404, detail="Project not found")
    ok, message = pulls.check_connection(project_id)
    _flash(request, message, "success" if ok else "error")
    return RedirectResponse(url=f"/projects/{project_id}", status_code=303)


@app.get("/bugs/{bug_id}")
def bug_detail_page(
    bug_id: str,
    request: Request,
    current_user: User = Depends(require_user),
    db: Session = Depends(get_db),
):
    bug = db.scalar(
        select(Bug)
        .join(Scan, Scan.id == Bug.scan_id)
        .join(Project, Project.id == Scan.project_id)
        .where(Bug.id == bug_id, Project.company_id == current_user.company_id)
    )
    if bug is None:
        raise HTTPException(status_code=404, detail="Bug not found")
    if current_user.role == "junior" and bug.assignee_id != current_user.id:
        raise HTTPException(status_code=403, detail="This bug is not assigned to you")

    diff_lines = bug.diff.splitlines()
    diff_size = {
        "added": sum(1 for line in diff_lines if line.startswith("+") and not line.startswith("+++")),
        "removed": sum(1 for line in diff_lines if line.startswith("-") and not line.startswith("---")),
    }
    juniors = []
    if current_user.role in {"lead", "senior"}:
        juniors = db.scalars(
            select(User)
            .where(
                User.company_id == current_user.company_id,
                User.role == "junior",
            )
            .order_by(User.name)
        ).all()
    return templates.TemplateResponse(
        request=request,
        name="bug_detail.html",
        context={
            "current_user": current_user,
            "bug": bug,
            "diff_size": diff_size,
            "policy_findings": _parse_json_text(bug.policy_findings, list),
            "suspect_commit": _parse_json_text(bug.suspect_commit, dict),
            "statuses": BUG_STATUSES,
            "pull": db.get(PullRequest, bug.id) if pulls.target_for(bug.scan.project_id) else None,
            "eligible": pulls.eligible(bug),
            "comparison": paired_lines(diff_lines),
            "diff_lines": diff_lines,
            "juniors": juniors,
            "flash_messages": _take_flash_messages(request),
        },
    )


async def _read_form(request: Request) -> dict[str, str]:
    body = (await request.body()).decode("utf-8", errors="replace")
    values = parse_qs(body, keep_blank_values=True)
    return {key: items[0] for key, items in values.items()}


def _company_bug(db: Session, bug_id: str, company_id: int) -> Bug | None:
    return db.scalar(
        select(Bug)
        .join(Scan, Scan.id == Bug.scan_id)
        .join(Project, Project.id == Scan.project_id)
        .where(Bug.id == bug_id, Project.company_id == company_id)
    )


@app.post("/bugs/{bug_id}/assign")
async def assign_bug(
    bug_id: str,
    request: Request,
    current_user: User = Depends(require_role("lead", "senior")),
    db: Session = Depends(get_db),
):
    bug = _company_bug(db, bug_id, current_user.company_id)
    if bug is None:
        raise HTTPException(status_code=404, detail="Bug not found")

    form = await _read_form(request)
    try:
        assignee_id = int(form.get("assignee_id", ""))
    except ValueError:
        _flash(request, "Choose a valid junior assignee.", "error")
        return RedirectResponse(url=f"/bugs/{bug_id}", status_code=303)

    assignee = db.scalar(
        select(User).where(
            User.id == assignee_id,
            User.company_id == current_user.company_id,
            User.role == "junior",
        )
    )
    if assignee is None:
        _flash(request, "The selected assignee must be a junior in your company.", "error")
        return RedirectResponse(url=f"/bugs/{bug_id}", status_code=303)

    record(db, bug.scan.project_id, current_user.name, f"Assigned {bug.id} to {assignee.name}")
    bug.assignee_id = assignee.id
    db.commit()
    _flash(request, f"Bug assigned to {assignee.name}.", "success")
    return RedirectResponse(url=f"/bugs/{bug_id}", status_code=303)


@app.post("/bugs/{bug_id}/decision")
async def decide_bug(
    background: BackgroundTasks,
    bug_id: str,
    request: Request,
    current_user: User = Depends(require_role("lead", "senior")),
    db: Session = Depends(get_db),
):
    bug = _company_bug(db, bug_id, current_user.company_id)
    if bug is None:
        raise HTTPException(status_code=404, detail="Bug not found")

    form = await _read_form(request)
    decision = form.get("decision", "").strip().lower()
    comment = form.get("comment", "").strip()
    if decision not in {"approved", "rejected"}:
        _flash(request, "Choose approve or reject for this decision.", "error")
    elif bug.status not in {"test_verified", "fix_failed", "detected"}:
        _flash(request, "A decision is allowed only for detected, test verified, or fix failed bugs.", "error")
    elif decision == "rejected" and not comment:
        _flash(request, "Add a comment explaining why the fix is rejected.", "error")
    else:
        bug.decision = decision
        bug.decision_comment = comment or None
        bug.decided_by = current_user.id
        record(db, bug.scan.project_id, current_user.name, f"{decision.title()} {bug.id}")
        job = db.get(PullRequest, bug.id)
        if job and not job.url and pulls.eligible(bug):
            schedule(db, background, bug.scan.project_id, job.target, bug.id)
        db.commit()
        _flash(request, f"Decision saved: {decision}.", "success")
    return RedirectResponse(url=f"/bugs/{bug_id}", status_code=303)


@app.post("/bugs/{bug_id}/pull")
def retry_pull(
    bug_id: str,
    background: BackgroundTasks,
    current_user: User = Depends(require_role("lead", "senior")),
    db: Session = Depends(get_db),
):
    bug = _company_bug(db, bug_id, current_user.company_id)
    if not bug:
        raise HTTPException(status_code=404, detail="Bug not found")
    job = db.get(PullRequest, bug_id)
    if not job or job.url or not pulls.eligible(bug):
        raise HTTPException(status_code=409, detail="Fix is not eligible")
    schedule(db, background, bug.scan.project_id, job.target, bug.id)
    record(db, bug.scan.project_id, current_user.name, f"Retried {bug.id}")
    db.commit()
    return RedirectResponse(url=f"/bugs/{bug_id}", status_code=303)


def _fix_report_dict(bug: Bug) -> dict:
    scan = bug.scan
    return {
        "schema_version": 1,
        "scan_id": scan.id,
        "started_at": scan.started_at.isoformat(),
        "duration_s": scan.duration_s,
        "isolation": scan.isolation,
        "tool_version": scan.tool_version,
        "summary": scan.summary_json,
        "bugs": [
            {
                "id": bug.id,
                "category": bug.category,
                "severity": bug.severity,
                "file": bug.file,
                "line": bug.line,
                "function": bug.function,
                "test_id": bug.test_id,
                "status": bug.status,
                "root_cause": bug.root_cause,
                "design_note": bug.design_note,
                "evidence_before": bug.evidence_before,
                "evidence_after": bug.evidence_after,
                "diff": bug.diff,
                "verify_reason": bug.verify_reason,
                "attempts": bug.attempts,
                "llm_confidence": bug.llm_confidence,
                "risk": bug.risk,
                "recommended_action": bug.recommended_action,
                "policy_findings": _parse_json_text(bug.policy_findings, list),
                "suspect_commit": _parse_json_text(bug.suspect_commit, dict),
                "time_to_fix_s": bug.time_to_fix_s,
                "from_cache": bug.from_cache,
            }
        ],
    }


def _render_fix_markdown(report: dict) -> str:
    try:
        report_module = import_module("engine.report")
    except ImportError:
        bug = report["bugs"][0]
        return (
            f"# Proposed fix: {bug['category']}\n\n"
            f"**File:** `{bug['file']}`\n\n"
            "## Root cause\n\n"
            f"{bug['root_cause'] or 'No root cause provided.'}\n\n"
            "## Diff\n\n"
            f"```diff\n{bug['diff']}\n```\n"
        )
    return report_module.render_fix_md(report)


@app.get("/bugs/{bug_id}/fix.md")
def download_fix(
    bug_id: str,
    current_user: User = Depends(require_user),
    db: Session = Depends(get_db),
):
    bug = _company_bug(db, bug_id, current_user.company_id)
    if bug is None:
        raise HTTPException(status_code=404, detail="Bug not found")
    if current_user.role == "junior" and bug.assignee_id != current_user.id:
        raise HTTPException(status_code=403, detail="This bug is not assigned to you")

    markdown = _render_fix_markdown(_fix_report_dict(bug))
    return Response(
        content=markdown,
        media_type="text/markdown; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="fix-{bug.id}.md"'
        },
    )


@app.post(
    "/api/ingest",
    response_model=IngestResponse,
    summary="Ingest a scan report",
    description=(
        "Submit a version 1 JSON report with the Shop App project token in "
        "the Authorization header as `Bearer <project_token>`."
    ),
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {
                "application/json": {
                    "schema": IngestReport.model_json_schema(),
                }
            },
        },
    },
)
async def ingest_report(
    background: BackgroundTasks,
    request: Request,
    authorization: str | None = Header(
        default=None,
        alias="Authorization",
        description="Bearer <project_token>",
    ),
    db: Session = Depends(get_db),
):
    authorization = authorization or ""
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        raise HTTPException(status_code=401, detail="Missing or invalid project token")

    token_hash = hashlib.sha256(token.strip().encode("utf-8")).hexdigest()
    project = db.scalar(select(Project).where(Project.token_hash == token_hash))
    if project is None:
        raise HTTPException(status_code=401, detail="Missing or invalid project token")

    content_length = request.headers.get("content-length")
    if content_length is not None:
        try:
            declared_size = int(content_length)
        except ValueError:
            raise HTTPException(status_code=400, detail="Invalid Content-Length") from None
        if declared_size < 0:
            raise HTTPException(status_code=400, detail="Invalid Content-Length")
        if declared_size > MAX_REPORT_BYTES:
            raise HTTPException(status_code=413, detail="Report exceeds the 2 MiB limit")

    body = bytearray()
    async for chunk in request.stream():
        body.extend(chunk)
        if len(body) > MAX_REPORT_BYTES:
            raise HTTPException(status_code=413, detail="Report exceeds the 2 MiB limit")

    try:
        report = IngestReport.model_validate_json(bytes(body))
    except ValidationError as error:
        raise HTTPException(status_code=422, detail=error.errors()) from None

    return store_report(db, project, report, background)


def store_report(db, project, report, background=None, *, worker=False):
    scan_id = str(report.scan_id)
    if db.get(Scan, scan_id) is not None:
        raise HTTPException(status_code=409, detail="Scan ID already exists")

    if PRODUCTION:
        for finding in report.bugs:
            for key in ("evidence_before", "evidence_after", "root_cause", "design_note", "verify_reason"):
                setattr(finding, key, redact(getattr(finding, key)))
            if redact(finding.diff) != finding.diff:
                finding.diff = ""
                finding.verify_reason = "Patch withheld by secret detection. Manual review required."
    summary = {**report.summary, "source": "worker" if worker else "client",
               "methods": {str(b.id): b.method for b in report.bugs}}
    if report.isolation == "ci":
        if report.revision or any(b.diff or b.status != "reproduced" for b in report.bugs):
            raise HTTPException(422, "CI reports are detection only")
        for key in ("tests", "failed", "passed", "skipped"):
            if type(summary.get(key)) is not int or summary[key] < 0:
                raise HTTPException(422, "Invalid CI counts")
        if summary["tests"] != summary["failed"] + summary["passed"] + summary["skipped"]:
            raise HTTPException(422, "Inconsistent CI counts")
        summary.update(source="CI", total=len(report.bugs), mode="ai-free", calls=0)
    scan = Scan(
        id=scan_id,
        project_id=project.id,
        started_at=(
            report.started_at.astimezone(timezone.utc).replace(tzinfo=None)
            if report.started_at.tzinfo is not None
            else report.started_at
        ),
        duration_s=report.duration_s,
        isolation=report.isolation,
        tool_version=report.tool_version,
        summary_json=summary,
    )
    db.add(scan)
    db.add_all(
        Bug(
            id=str(bug.id),
            scan_id=scan_id,
            category=bug.category,
            severity=bug.severity, complexity=bug.complexity,
            file=bug.file,
            line=bug.line,
            function=bug.function,
            test_id=bug.test_id,
            status=bug.status,
            root_cause=bug.root_cause,
            design_note=bug.design_note,
            evidence_before=bug.evidence_before,
            evidence_after=bug.evidence_after,
            diff=bug.diff,
            verify_reason=bug.verify_reason,
            attempts=bug.attempts,
            llm_confidence=bug.llm_confidence,
            risk=bug.risk,
            recommended_action=bug.recommended_action,
            policy_findings=(
                json.dumps(bug.policy_findings) if bug.policy_findings is not None else None
            ),
            suspect_commit=(
                json.dumps(bug.suspect_commit) if bug.suspect_commit is not None else None
            ),
            time_to_fix_s=bug.time_to_fix_s,
            from_cache=bug.from_cache,
            assignee_id=None,
            decision="none",
        )
        for bug in report.bugs
    )
    # PostgreSQL enforces foreign keys immediately. Persist parent rows first.
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Scan or bug ID already exists") from None
    target = pulls.target_for(project.id)
    trusted = worker and report.isolation == "docker"
    record(db, project.id, "Worker" if worker else "CLI", f"Recorded scan {scan_id}")
    if target and report.revision and (trusted or not PRODUCTION):
        for finding in report.bugs:
            if finding.file.endswith((".js", ".jsx")) and not (PRODUCTION and trusted):
                continue
            if (finding.status == "test_verified" and finding.diff.strip()
                    and route(finding) != "manual"
                    and (not PRODUCTION or (finding.complexity in {"easy", "medium"}
                         and (finding.llm_confidence is not None or finding.method == "rule") and redact(finding.diff) == finding.diff))):
                db.add(PullRequest(bug_id=str(finding.id), target=target,
                                   revision=report.revision,
                                   verified_digest=pulls.digest(target, report.revision, finding.diff) if trusted else None))
                if route(finding) == "automatic":
                    schedule(db, background, project.id, target, str(finding.id))
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Scan or bug ID already exists") from None

    return {"scan_id": scan_id, "bugs": len(report.bugs)}
