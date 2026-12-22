import hashlib
import hmac
import secrets
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import Boolean, CheckConstraint, DateTime, Float, ForeignKey, Integer, JSON, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from server.db import Base


PASSWORD_ITERATIONS = 200_000


def hash_password(password: str) -> str:
    """Return a salted PBKDF2-SHA256 password hash."""
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt, PASSWORD_ITERATIONS
    )
    return f"{salt.hex()}${digest.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    """Safely check a password against the stored salt_hex$hash_hex value."""
    try:
        salt_hex, digest_hex = stored_hash.split("$", maxsplit=1)
        salt = bytes.fromhex(salt_hex)
        expected_digest = bytes.fromhex(digest_hex)
    except (AttributeError, ValueError):
        return False

    if len(salt) != 16 or len(expected_digest) != hashlib.sha256().digest_size:
        return False

    actual_digest = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt, PASSWORD_ITERATIONS
    )
    return hmac.compare_digest(actual_digest, expected_digest)


class Company(Base):
    __tablename__ = "companies"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False, unique=True)

    users: Mapped[list["User"]] = relationship(back_populates="company")
    projects: Mapped[list["Project"]] = relationship(back_populates="company")


class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint("role IN ('lead', 'senior', 'junior')", name="valid_user_role"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    email: Mapped[str] = mapped_column(String(320), nullable=False, unique=True)
    password_hash: Mapped[str] = mapped_column(String(128), nullable=False)
    role: Mapped[str] = mapped_column(String(16), nullable=False)

    company: Mapped["Company"] = relationship(back_populates="users")
    assigned_bugs: Mapped[list["Bug"]] = relationship(
        back_populates="assignee", foreign_keys="Bug.assignee_id"
    )
    decided_bugs: Mapped[list["Bug"]] = relationship(
        back_populates="decision_maker", foreign_keys="Bug.decided_by"
    )


class Project(Base):
    __tablename__ = "projects"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)

    company: Mapped["Company"] = relationship(back_populates="projects")
    scans: Mapped[list["Scan"]] = relationship(back_populates="project")


class Scan(Base):
    __tablename__ = "scans"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id"), nullable=False)
    started_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    duration_s: Mapped[float] = mapped_column(Float, nullable=False)
    isolation: Mapped[str] = mapped_column(String(32), nullable=False)
    tool_version: Mapped[str] = mapped_column(String(32), nullable=False)
    summary_json: Mapped[dict] = mapped_column(JSON, nullable=False)

    project: Mapped["Project"] = relationship(back_populates="scans")
    bugs: Mapped[list["Bug"]] = relationship(back_populates="scan")


class Bug(Base):
    __tablename__ = "bugs"
    __table_args__ = (
        CheckConstraint(
            "decision IN ('none', 'approved', 'rejected')", name="valid_bug_decision"
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    scan_id: Mapped[str] = mapped_column(ForeignKey("scans.id"), nullable=False)
    category: Mapped[str] = mapped_column(String(255), nullable=False)
    complexity: Mapped[str] = mapped_column(default="unknown", server_default="unknown")
    severity: Mapped[str] = mapped_column(String(16), nullable=False)
    file: Mapped[str] = mapped_column(String(1024), nullable=False)
    line: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    function: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    test_id: Mapped[str] = mapped_column(String(1024), nullable=False, default="")
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    root_cause: Mapped[str] = mapped_column(String, nullable=False, default="")
    design_note: Mapped[str] = mapped_column(String, nullable=False, default="")
    evidence_before: Mapped[str] = mapped_column(String, nullable=False, default="")
    evidence_after: Mapped[str] = mapped_column(String, nullable=False, default="")
    diff: Mapped[str] = mapped_column(String, nullable=False, default="")
    verify_reason: Mapped[str] = mapped_column(String, nullable=False, default="")
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    llm_confidence: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    risk: Mapped[Optional[str]] = mapped_column(String(16), nullable=True)
    recommended_action: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    policy_findings: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    suspect_commit: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    time_to_fix_s: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    from_cache: Mapped[Optional[bool]] = mapped_column(Boolean, nullable=True)
    assignee_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("users.id"), nullable=True
    )
    decision: Mapped[str] = mapped_column(String(16), nullable=False, default="none")
    decision_comment: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    decided_by: Mapped[Optional[int]] = mapped_column(
        ForeignKey("users.id"), nullable=True
    )

    scan: Mapped["Scan"] = relationship(back_populates="bugs")
    assignee: Mapped[Optional["User"]] = relationship(
        back_populates="assigned_bugs", foreign_keys=[assignee_id]
    )
    decision_maker: Mapped[Optional["User"]] = relationship(
        back_populates="decided_bugs", foreign_keys=[decided_by]
    )


class PullRequest(Base):
    __tablename__ = "pull_requests"

    bug_id: Mapped[str] = mapped_column(ForeignKey("bugs.id"), primary_key=True)
    target: Mapped[str]
    revision: Mapped[str]
    verified_digest: Mapped[Optional[str]]
    url: Mapped[Optional[str]]
    error: Mapped[Optional[str]]


class Task(Base):
    """Durable scan and publication requests, leased by one worker at a time."""
    __tablename__ = "tasks"
    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id"), index=True)
    kind: Mapped[str]
    target: Mapped[str]
    bug_id: Mapped[Optional[str]]
    state: Mapped[str] = mapped_column(default="queued", index=True)
    stage: Mapped[str] = mapped_column(default="Waiting for worker")
    attempts: Mapped[int] = mapped_column(default=0)
    created: Mapped[datetime] = mapped_column(default=lambda: datetime.now(timezone.utc).replace(tzinfo=None))
    lease: Mapped[Optional[datetime]]
    active_key: Mapped[Optional[str]] = mapped_column(unique=True)


class Activity(Base):
    __tablename__ = "activity"
    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id"), index=True)
    actor: Mapped[str]
    event: Mapped[str]
    created: Mapped[datetime] = mapped_column(default=lambda: datetime.now(timezone.utc).replace(tzinfo=None))
