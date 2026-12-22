"""Explicit GitHub numeric identity allowlist mapped to provisioned accounts."""
import json
import os
import secrets
from urllib.parse import urlencode, urlsplit

import requests
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse, JSONResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from server.config import ORIGIN, PRODUCTION
from server.db import get_db
from server.models import User

router = APIRouter()


def oauth_enabled():
    return bool(ORIGIN and os.getenv("GITHUB_CLIENT_ID") and os.getenv("GITHUB_CLIENT_SECRET")
                and os.getenv("SECUREFIX_IDENTITIES"))


async def security(request, call_next):
    if not PRODUCTION and request.url.hostname not in {"localhost", "127.0.0.1", "::1", "testserver"}:
        return JSONResponse({"detail": "Local mode requires loopback"}, 403)
    if PRODUCTION:
        if request.headers.get("host") != urlsplit(ORIGIN).netloc:
            return JSONResponse({"detail": "Invalid host"}, 400)
        if request.method == "POST" and request.url.path != "/api/ingest" and not request.url.path.startswith("/hooks/github/"):
            if request.headers.get("origin") != ORIGIN:
                return JSONResponse({"detail": "Invalid origin"}, 403)
    response = await call_next(request)
    response.headers.update({"X-Content-Type-Options": "nosniff", "X-Frame-Options": "DENY",
                             "Referrer-Policy": "no-referrer", "Cache-Control": "no-store",
                             "Content-Security-Policy": "default-src 'self'; style-src 'self' 'unsafe-inline'; script-src 'self' 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"})
    if PRODUCTION:
        response.headers["Strict-Transport-Security"] = "max-age=31536000"
    return response


@router.get("/auth/github")
def login_github(request: Request):
    if not oauth_enabled():
        raise HTTPException(503, "GitHub login unavailable")
    state = secrets.token_urlsafe(32)
    request.session["state"] = state
    params = urlencode(dict(client_id=os.environ["GITHUB_CLIENT_ID"], state=state,
                            redirect_uri=ORIGIN + "/auth/callback", scope="read:user"))
    return RedirectResponse("https://github.com/login/oauth/authorize?" + params)


@router.get("/auth/callback")
def callback(request: Request, state: str, code: str, db: Session = Depends(get_db)):
    expected = request.session.pop("state", "")
    if not oauth_enabled() or not expected or not secrets.compare_digest(expected.encode(), state.encode()):
        raise HTTPException(403, "Restart GitHub login")
    try:
        response = requests.post("https://github.com/login/oauth/access_token",
                                 headers={"Accept": "application/json"}, timeout=10,
                                 data=dict(client_id=os.environ["GITHUB_CLIENT_ID"],
                                           client_secret=os.environ["GITHUB_CLIENT_SECRET"],
                                           code=code, redirect_uri=ORIGIN + "/auth/callback"))
        response.raise_for_status()
        token = response.json()["access_token"]
        identity = requests.get("https://api.github.com/user", timeout=10,
                                headers={"Authorization": f"Bearer {token}"})
        identity.raise_for_status()
        uid = str(identity.json()["id"])
        email = json.loads(os.environ["SECUREFIX_IDENTITIES"]).get(uid)
    except (requests.RequestException, KeyError, ValueError):
        raise HTTPException(403, "GitHub sign-in failed") from None
    user = db.scalar(select(User).filter_by(email=email)) if email else None
    if not user:
        raise HTTPException(403, "Account is not provisioned")
    request.session.clear()
    request.session.update(user_id=user.id, github_id=uid)
    return RedirectResponse("/projects", 303)
