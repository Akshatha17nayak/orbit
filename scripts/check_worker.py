"""CI only. Roll back all checks on a disposable PostgreSQL database."""
from sqlalchemy import select
from server.db import SessionLocal
from server.models import Project, Task
from server.queueing import enqueue


def main():
    with SessionLocal() as db:
        project = db.scalar(select(Project).filter_by(name="Cart"))
        assert project
        assert enqueue(db, project.id, "example/cart:main")
        db.flush()
        assert not enqueue(db, project.id, "example/cart:main")
        assert db.scalar(select(Task).with_for_update(skip_locked=True))
        db.rollback()


if __name__ == "__main__":
    main()
