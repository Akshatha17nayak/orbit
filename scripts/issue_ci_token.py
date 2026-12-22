"""Issue a fresh project upload credential from a trusted admin shell."""
import argparse
import hashlib
import secrets
from server.db import SessionLocal
from server.models import Project
from server.queueing import record


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project_id", type=int)
    args = parser.parse_args()
    with SessionLocal.begin() as db:
        project = db.get(Project, args.project_id, with_for_update=True)
        if not project:
            raise SystemExit("Unknown project")
        if input(f"Replace the existing upload token for {project.name}? Type rotate: ") != "rotate":
            return
        token = secrets.token_urlsafe(40)
        project.token_hash = hashlib.sha256(token.encode()).hexdigest()
        record(db, project.id, "Administrator", "Rotated project upload token")
    print("Save as SECUREFIX_PROJECT_TOKEN. Shown once.")
    print(token)


if __name__ == "__main__":
    main()
