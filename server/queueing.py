from sqlalchemy import select
from server.models import Task, Activity
from server.config import PRODUCTION


def record(db, project_id, actor, event):
    db.add(Activity(project_id=project_id, actor=actor, event=event))


def enqueue(db, project_id, target, bug_id=None):
    key = f"publish:{bug_id}" if bug_id else f"scan:{project_id}"
    if db.scalar(select(Task.id).filter_by(active_key=key)):
        return False
    db.add(Task(project_id=project_id, target=target, bug_id=bug_id, active_key=key,
                kind="publish" if bug_id else "scan"))
    return True


def schedule(db, background, project_id, target, bug_id):
    from server.pulls import run_job
    if PRODUCTION:
        enqueue(db, project_id, target, bug_id)
    else:
        background.add_task(run_job, db.get_bind(), bug_id)
