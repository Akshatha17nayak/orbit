"""Publish a single verified patch without checking out or executing repository code."""
import base64
import hashlib
from engine.policy import route, manual, frontend_source
from server import github
from server.config import PRODUCTION
import os
import re
import subprocess
import tempfile

import requests
from sqlalchemy.orm import Session

from server.models import Bug, PullRequest


def target_for(project_id):
    return os.getenv(f"SECUREFIX_GITHUB_{project_id}")


def eligible(bug):
    return (bug.status == "test_verified" and bool(bug.diff.strip())
            and bug.decision != "rejected" and
            (route(bug) == "automatic" or
             (route(bug) == "approval" and bug.decision == "approved")))


def digest(target, revision, diff):
    return hashlib.sha256(f"{target}\0{revision}\0{diff}".encode()).hexdigest()


def build_commit(git, revision, patch, *, browser_path=None):
    git("read-tree", revision)
    git("apply", "--cached", "--whitespace=nowarn", "-", data=patch)
    changes = git("diff-index", "--cached", "--raw", "--no-renames", revision)
    if not changes:
        raise ValueError("Empty patch")
    if browser_path is not None and (not frontend_source(browser_path) or len(changes.splitlines()) != 1):
        raise ValueError("Unexpected browser patch")
    for change in changes.splitlines():
        metadata, path = change.split("\t")
        old, new, _, _, status = metadata.split()
        allowed = path == browser_path if browser_path else bool(re.fullmatch(r"[\w./-]+\.py", path))
        if (manual([path]) or old != ":" + new or new not in {"100644", "100755"} or status != "M"
                or not allowed
                or any(p.startswith(".") or p.lower() == "tests" for p in path.split("/"))
                or path.split("/")[-1].lower() == "conftest.py"):
            raise ValueError("Unsupported patch")
    tree = git("write-tree")
    return git("commit-tree", tree, "-p", revision, "-m", "SecureFix: verified fix")


def publish(job, bug):
    if not re.fullmatch(r"[\w.-]+/[\w.-]+:[\w./-]+", job.target):
        raise ValueError("Invalid target")
    repo, base = github.split_target(job.target)
    fingerprint = digest(job.target, job.revision, bug.diff)
    if PRODUCTION and (not job.verified_digest or job.verified_digest != fingerprint):
        raise ValueError("Missing worker verification")
    browser_path = None
    if bug.file.endswith((".jsx", ".js")):
        if (bug.category != "BrowserFailure" or bug.decision != "approved"
                or not PRODUCTION or os.getenv(f"SECUREFIX_FRONTEND_{bug.scan.project_id}") != "1"):
            raise ValueError("Browser publication needs a trusted worker and approval")
        browser_path = bug.file
    token = github.credential(bug.scan.project_id, repo, write=True)
    branch = f"securefix/{fingerprint[:24]}"
    endpoint = f"https://api.github.com/repos/{repo}/pulls"
    headers = {"Authorization": f"Bearer {token}"}
    result = requests.get(endpoint, headers=headers, timeout=15,
                          params={"head": repo.split('/')[0] + ":" + branch,
                                  "base": base, "state": "all"})
    result.raise_for_status()
    for previous in result.json():
        if previous["head"]["repo"] and previous["head"]["repo"]["full_name"].lower() == repo.lower():
            return previous["html_url"]

    remote = f"https://github.com/{repo}.git"
    auth = base64.b64encode(f"x-access-token:{token}".encode()).decode()
    with tempfile.TemporaryDirectory() as directory:
        def git(*args, data=None):
            env = dict(PATH=os.environ["PATH"], HOME=directory, GIT_CONFIG_NOSYSTEM="1",
                       GIT_TERMINAL_PROMPT="0", GIT_AUTHOR_NAME="SecureFix",
                       GIT_COMMITTER_NAME="SecureFix", GIT_AUTHOR_EMAIL="securefix@example.invalid",
                       GIT_COMMITTER_EMAIL="securefix@example.invalid",
                       GIT_AUTHOR_DATE=bug.scan.started_at.isoformat() + "Z",
                       GIT_COMMITTER_DATE=bug.scan.started_at.isoformat() + "Z")
            if args[0] in {"fetch", "push"}:
                env.update(GIT_CONFIG_COUNT="1", GIT_CONFIG_KEY_0="http.extraHeader",
                           GIT_CONFIG_VALUE_0="Authorization: Basic " + auth)
            return subprocess.run(["git", *args], input=data, cwd=directory, env=env,
                                  check=True, capture_output=True, text=True,
                                  timeout=90).stdout.rstrip("\n")

        git("init", "--bare")
        git("fetch", "--depth=1", remote, "refs/heads/" + base)
        if git("rev-parse", "FETCH_HEAD") != job.revision:
            raise ValueError("Base changed")
        commit = build_commit(git, job.revision, bug.diff, browser_path=browser_path)
        git("push", remote, f"{commit}:refs/heads/{branch}")

    response = requests.post(endpoint, headers=headers, timeout=15, json={
        "base": base, "head": branch,
        "title": f"SecureFix: {bug.severity} severity fix in {os.path.basename(bug.file)[:80]}",
        "body": f"SecureFix reported test verification for finding `{bug.id}`.\n\n"
                f"Scan `{bug.scan_id}` · Review the diff and CI before merging.",
    })
    response.raise_for_status()
    return response.json()["html_url"]


def run_job(bind, bug_id):
    with Session(bind) as db:
        job = db.get(PullRequest, bug_id, with_for_update=True)
        bug = db.get(Bug, bug_id, with_for_update=True)
        if not job or job.url or not eligible(bug):
            return
        try:
            if job.target != target_for(bug.scan.project_id):
                raise ValueError("Configuration changed")
            job.url = publish(job, bug)
            job.error = None
        except requests.HTTPError as exc:
            status = exc.response.status_code if exc.response is not None else "unknown"
            job.error = f"GitHub HTTP {status}. Check repository access and pull request permissions."
        except subprocess.CalledProcessError as exc:
            job.error = f"Git {exc.cmd[1]} failed. Check branch access and the verified patch."
        except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError) as exc:
            job.error = f"{type(exc).__name__}. Check GitHub access, branch revision and patch."
        db.commit()


def check_connection(project_id):
    target = target_for(project_id) or ""
    if not github.configured(project_id) or not re.fullmatch(r"[\w.-]+/[\w.-]+:[\w./-]+", target):
        return False, "Configure the GitHub token and owner/repository:branch on the server."
    try:
        repo, base = github.split_target(target)
        token = github.credential(project_id, repo)
        headers = {"Authorization": f"Bearer {token}"}
        paths = () if PRODUCTION or not os.getenv("SECUREFIX_GITHUB_TOKEN") else ("user",)
        for path in (*paths, f"repos/{repo}/branches/{base}", f"repos/{repo}/pulls?per_page=1"):
            response = requests.get(f"https://api.github.com/{path}", headers=headers, timeout=8)
            if response.status_code != 200:
                return False, f"GitHub returned HTTP {response.status_code}. Check the token, repository access and branch."
    except (requests.RequestException, ValueError, KeyError):
        return False, "Could not reach GitHub. Check the API server connection."
    return True, "Connected. Token, branch and PR read access verified. A real PR confirms write access."
