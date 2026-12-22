import hashlib
import json
import logging
import os
import secrets
from datetime import timezone
from pathlib import Path

from sqlalchemy import func, select

from server.db import Base, SessionLocal, engine
from server.models import Bug, Company, Project, Scan, User, hash_password


def seed_database() -> str:
    """Reset the demo database and return the newly generated project token."""
    from server.config import PRODUCTION
    if PRODUCTION:
        raise RuntimeError("Demo reset is disabled in production")
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)

    token = secrets.token_urlsafe(24)
    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
    with SessionLocal.begin() as db:
        company = Company(name="Demo Co")
        db.add(company)
        db.flush()

        db.add_all(
            [
                User(
                    company_id=company.id,
                    name="Demo Lead",
                    email="lead@demo.com",
                    password_hash=hash_password("demo123"),
                    role="lead",
                ),
                User(
                    company_id=company.id,
                    name="Demo Senior",
                    email="senior@demo.com",
                    password_hash=hash_password("demo123"),
                    role="senior",
                ),
                User(
                    company_id=company.id,
                    name="Demo Junior",
                    email="junior@demo.com",
                    password_hash=hash_password("demo123"),
                    role="junior",
                ),
                Project(
                    company_id=company.id,
                    name="Shop App",
                    token_hash=token_hash,
                ),
            ]
        )

    return token


def initialize_database(
    *, bind=engine, session_factory=SessionLocal, bootstrap_path: Path | None = None
) -> None:
    """Create the schema and populate a fresh deployment without resetting data."""
    Base.metadata.create_all(bind=bind)
    logger = logging.getLogger("server.seed")
    with session_factory() as db:
        if db.scalar(select(func.count(User.id))) == 0:
            token = os.environ.get("SEED_PROJECT_TOKEN") or secrets.token_urlsafe(32)
            project_token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
            password = os.environ.get("DEMO_PASSWORD", "demo123")
            company = Company(name="Demo Co")
            db.add(company)
            db.flush()
            db.add_all(
                [
                    User(
                        company_id=company.id,
                        name="Demo Lead",
                        email="lead@demo.com",
                        password_hash=hash_password(password),
                        role="lead",
                    ),
                    User(
                        company_id=company.id,
                        name="Demo Senior",
                        email="senior@demo.com",
                        password_hash=hash_password(password),
                        role="senior",
                    ),
                    User(
                        company_id=company.id,
                        name="Demo Junior",
                        email="junior@demo.com",
                        password_hash=hash_password(password),
                        role="junior",
                    ),
                    Project(
                        company_id=company.id,
                        name="Shop App",
                        token_hash=project_token_hash,
                    ),
                ]
            )
            db.commit()
            if not os.environ.get("SEED_PROJECT_TOKEN"):
                logger.warning("Generated demo project token (save it now): %s", token)

        if db.scalar(select(func.count(Scan.id))) == 0:
            report_file = bootstrap_path or Path(__file__).with_name("bootstrap_report.json")
            if report_file.is_file():
                from server.main import IngestReport

                report = IngestReport.model_validate_json(
                    report_file.read_text(encoding="utf-8")
                )
                project = db.scalar(select(Project).order_by(Project.id).limit(1))
                if project is not None:
                    scan_id = str(report.scan_id)
                    scan = Scan(
                        id=scan_id,
                        project_id=project.id,
                        started_at=(
                            report.started_at.astimezone(timezone.utc).replace(
                                tzinfo=None
                            )
                            if report.started_at.tzinfo is not None
                            else report.started_at
                        ),
                        duration_s=report.duration_s,
                        isolation=report.isolation,
                        tool_version=report.tool_version,
                        summary_json=report.summary,
                    )
                    db.add(scan)
                    db.flush()
                    db.add_all(
                        Bug(
                            id=str(item.id),
                            scan_id=scan_id,
                            category=item.category,
                            severity=item.severity,
                            file=item.file,
                            line=item.line,
                            function=item.function,
                            test_id=item.test_id,
                            status=item.status,
                            root_cause=item.root_cause,
                            design_note=item.design_note,
                            evidence_before=item.evidence_before,
                            evidence_after=item.evidence_after,
                            diff=item.diff,
                            verify_reason=item.verify_reason,
                            attempts=item.attempts,
                            llm_confidence=item.llm_confidence,
                            risk=item.risk,
                            recommended_action=item.recommended_action,
                            policy_findings=(
                                json.dumps(item.policy_findings)
                                if item.policy_findings is not None
                                else None
                            ),
                            suspect_commit=(
                                json.dumps(item.suspect_commit)
                                if item.suspect_commit is not None
                                else None
                            ),
                            time_to_fix_s=item.time_to_fix_s,
                            from_cache=item.from_cache,
                            decision="none",
                        )
                        for item in report.bugs
                    )
                    db.commit()


if __name__ == "__main__":
    project_token = seed_database()
    print(f"Demo project token (copy it now; it will not be shown again): {project_token}")
