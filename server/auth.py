"""Session-cookie authentication helpers for server-rendered routes."""

from collections.abc import Callable

from fastapi import Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from server.db import get_db
from server.models import User, verify_password


def current_user(request: Request, db: Session = Depends(get_db)) -> User | None:
    """Resolve the user ID stored in the signed session cookie."""
    user_id = request.session.get("user_id")
    if not isinstance(user_id, int):
        return None
    user = db.get(User, user_id)
    from server.config import PRODUCTION
    if PRODUCTION:
        import os, json
        if not user or json.loads(os.environ["SECUREFIX_IDENTITIES"]).get(request.session.get("github_id")) != user.email:
            return None
    return user


def require_user(user: User | None = Depends(current_user)) -> User:
    """Redirect unauthenticated browser requests to the login page."""
    if user is None:
        raise HTTPException(status_code=302, headers={"Location": "/login"})
    return user


def require_role(*roles: str) -> Callable[..., User]:
    """Build a dependency that requires login and one of the given roles."""
    def check_role(user: User = Depends(require_user)) -> User:
        if user.role not in roles:
            raise HTTPException(status_code=403, detail="You do not have permission to access this page")
        return user

    return check_role


def authenticate_user(db: Session, email: str, password: str) -> User | None:
    """Return the matching user only when the password hash verifies."""
    user = db.scalar(select(User).where(User.email == email.strip().lower()))
    if user is None or not verify_password(password, user.password_hash):
        return None
    return user
