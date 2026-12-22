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

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.responses import RedirectResponse, Response
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from starlette.middleware.sessions import SessionMiddleware

from server.auth import authenticate_user, require_role, require_user
from server.db import get_db
from server.models import Bug, Project, Scan, User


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
    secret_key=_session_secret or "securefix-development-session-secret-change-me",
    same_site="lax",
    https_only=_production,
)
templates = Jinja2Templates(directory=str(Path(__file__).resolve().parent / "templates"))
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
def root(request: Request) -> RedirectResponse:
    destination = "/projects" if request.session.get("user_id") is not None else "/login"
    return RedirectResponse(url=destination, status_code=302)


@app.get("/health")
def health() -> dict[str, bool]:
    return {"ok": True}


@app.get("/api/info")
def api_info() -> dict[str, str]:
    return {"project": "SecureFix", "version": "0.1.0"}


@app.get("/login")
def login_page(request: Request):
    if request.session.get("user_id") is not None:
        return RedirectResponse(url="/projects", status_code=303)
    return templates.TemplateResponse(
        request=request,
        name="login.html",
        context={"flash_messages": _take_flash_messages(request)},
    )


@app.post("/login")
async def login(request: Request, db: Session = Depends(get_db)):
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
    if status:
        bugs_query = bugs_query.where(Bug.status == status)
    bugs = db.scalars(bugs_query).all()

    summary_query = (
        select(Bug)
        .join(Scan, Scan.id == Bug.scan_id)
        .where(Scan.project_id == project.id)
    )
    if current_user.role == "junior":
        summary_query = summary_query.where(Bug.assignee_id == current_user.id)
    summary_bugs = db.scalars(summary_query).all()
    latest_scan = db.scalar(
        select(Scan)
        .where(Scan.project_id == project.id)
        .order_by(Scan.started_at.desc(), Scan.id.desc())
        .limit(1)
    )
    severity_order = {"high": 0, "medium": 1, "low": 2}
    bugs.sort(key=lambda item: (severity_order.get(item.severity, 3), item.status != "fix_failed"))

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
            "selected_status": status or "",
            "flash_messages": _take_flash_messages(request),
        },
    )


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

    bug.assignee_id = assignee.id
    db.commit()
    _flash(request, f"Bug assigned to {assignee.name}.", "success")
    return RedirectResponse(url=f"/bugs/{bug_id}", status_code=303)


@app.post("/bugs/{bug_id}/decision")
async def decide_bug(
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
        db.commit()
        _flash(request, f"Decision saved: {decision}.", "success")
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

    scan_id = str(report.scan_id)
    if db.get(Scan, scan_id) is not None:
        raise HTTPException(status_code=409, detail="Scan ID already exists")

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
        summary_json=report.summary,
    )
    db.add(scan)
    db.add_all(
        Bug(
            id=str(bug.id),
            scan_id=scan_id,
            category=bug.category,
            severity=bug.severity,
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
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Scan or bug ID already exists") from None

    return {"scan_id": scan_id, "bugs": len(report.bugs)}
