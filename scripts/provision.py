"""Idempotently provision one project and explicitly assigned team members."""
import argparse
import hashlib
import secrets
from sqlalchemy import select
from server.db import SessionLocal
from server.models import Company, Project, User, hash_password


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("company")
    parser.add_argument("project")
    parser.add_argument("email")
    parser.add_argument("--role", choices=["lead", "senior", "junior"], required=True)
    args = parser.parse_args()
    email = args.email.strip().lower()
    with SessionLocal.begin() as db:
        company = db.scalar(select(Company).filter_by(name=args.company))
        if not company:
            company = Company(name=args.company)
            db.add(company)
            db.flush()
        user = db.scalar(select(User).filter_by(email=email))
        if user and (user.company_id != company.id or user.role != args.role):
            raise SystemExit("User already has a different company or role")
        if not user:
            db.add(User(company_id=company.id, name=email.split("@")[0], role=args.role,
                        email=email, password_hash=hash_password(secrets.token_urlsafe(48))))
        project = db.scalar(select(Project).filter_by(company_id=company.id, name=args.project))
        if not project:
            project = Project(company_id=company.id, name=args.project,
                              token_hash=hashlib.sha256(secrets.token_bytes(32)).hexdigest())
            db.add(project)
        db.flush()
        print(f"Project ID {project.id}")


if __name__ == "__main__":
    main()
