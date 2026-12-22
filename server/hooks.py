"""Optional GitHub push trigger. Payload URLs never select the repository."""
import hashlib
import hmac
import json
import os

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from server.config import PRODUCTION
from server.db import get_db
from server.github import split_target
from server.models import Project
from server.pulls import target_for
from server.queueing import enqueue, record

router = APIRouter()


@router.post("/hooks/github/{project_id}")
async def receive(project_id: int, request: Request, db: Session = Depends(get_db)):
    secret = os.getenv(f"GITHUB_WEBHOOK_SECRET_{project_id}")
    if not PRODUCTION or not secret or not target_for(project_id):
        raise HTTPException(404)
    data = bytearray()
    async for chunk in request.stream():
        if len(data) + len(chunk) > 2_000_000:
            raise HTTPException(413)
        data.extend(chunk)
    expected = "sha256=" + hmac.new(secret.encode(), data, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected.encode(), request.headers.get("x-hub-signature-256", "").encode()):
        raise HTTPException(403)
    if request.headers.get("x-github-event") != "push":
        return {"queued": False}
    try:
        payload = json.loads(data)
        if not isinstance(payload, dict) or not isinstance(payload.get("repository"), dict):
            raise ValueError()
    except (ValueError, UnicodeError):
        raise HTTPException(400, "Invalid push payload") from None
    target = target_for(project_id)
    repo, branch = split_target(target)
    if (payload.get("repository", {}).get("full_name") != repo
            or payload.get("ref") != "refs/heads/" + branch or payload.get("deleted")):
        return {"queued": False}
    if not db.get(Project, project_id):
        raise HTTPException(404)
    if not enqueue(db, project_id, target):
        return {"queued": False}
    record(db, project_id, "GitHub", "Received branch push")
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        return {"queued": False}
    return {"queued": True}
