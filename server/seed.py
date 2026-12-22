import hashlib
import secrets

from server.db import Base, SessionLocal, engine
from server.models import Company, Project, User, hash_password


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


if __name__ == "__main__":
    project_token = seed_database()
    print(f"Demo project token (copy it now; it will not be shown again): {project_token}")
