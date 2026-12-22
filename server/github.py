"""Exchange GitHub App credentials for short-lived repository-scoped tokens."""
import os
import re
import time
import requests
from server.config import PRODUCTION


def configured(project_id):
    return bool((not PRODUCTION and os.getenv("SECUREFIX_GITHUB_TOKEN")) or
                (os.getenv("GITHUB_APP_ID") and os.getenv("GITHUB_APP_PRIVATE_KEY")
                 and os.getenv(f"GITHUB_INSTALLATION_{project_id}")))


def split_target(target):
    if not re.fullmatch(r"[a-zA-Z0-9-]+/[a-zA-Z0-9_][a-zA-Z0-9_.-]*:[\w./-]+", target or "") or ".." in target:
        raise ValueError("Invalid GitHub target")
    return target.split(":")


def credential(project_id, repo, write=False):
    if not PRODUCTION and os.getenv("SECUREFIX_GITHUB_TOKEN"):
        return os.environ["SECUREFIX_GITHUB_TOKEN"]
    import jwt
    installation = int(os.environ[f"GITHUB_INSTALLATION_{project_id}"])
    now = int(time.time())
    assertion = jwt.encode({"iat": now - 60, "exp": now + 480, "iss": os.environ["GITHUB_APP_ID"]},
                           os.environ["GITHUB_APP_PRIVATE_KEY"].replace("\\n", "\n"), algorithm="RS256")
    permission = "write" if write else "read"
    result = requests.post(f"https://api.github.com/app/installations/{installation}/access_tokens",
                           headers={"Authorization": f"Bearer {assertion}"},
                           json={"repositories": [repo.split("/")[1]],
                                 "permissions": {"contents": permission, "pull_requests": permission}},
                           timeout=15)
    result.raise_for_status()
    return result.json()["token"]
