"""Standard-library CI collector. Never import or run the project being analysed."""
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import sys
import uuid
from urllib import request, parse, error
import xml.etree.ElementTree as ET


def collect(path, env):
    root = Path(env.get("GITHUB_WORKSPACE") or ".").resolve()
    report = (root / path).resolve()
    if not report.is_relative_to(root) or not report.is_file() or report.stat().st_size > 16_000_000:
        raise ValueError("Missing, external or oversized test report")
    raw = report.read_bytes()
    if b"<!DOCTYPE" in raw.upper() or b"\x00" in raw:
        raise ValueError("Unsupported XML")
    document = ET.fromstring(raw)
    cases = list(document.iter("testcase"))
    if document.tag not in {"testsuites", "testsuite"} or not cases:
        raise ValueError("No test results")
    bugs = []
    failed = skipped = 0
    seen = set()
    for case in cases:
        failure = case.find("failure")
        if failure is None:
            failure = case.find("error")
        if failure is None:
            skipped += case.find("skipped") is not None
            continue
        failed += 1
        suite = case.get("classname", "")[:180]
        name = case.get("name", "test").split("[")[0][:160]
        identifier = f"{suite}::{name}"
        category = failure.get("type", "TestFailure")
        if not re.fullmatch(r"[\w.]{1,80}", category):
            category = "TestFailure"
        key = (identifier, category)
        if key in seen or len(bugs) >= 500:
            continue
        seen.add(key)
        bugs.append(dict(id=str(uuid.uuid4()), category=category, file=suite or "unknown",
                         test_id=identifier, severity="medium", status="reproduced",
                         verify_reason="CI failure. Run an isolated scan for repair."))
    if skipped == len(cases):
        raise ValueError("No tests executed")
    repo, run = env.get("GITHUB_REPOSITORY", ""), env.get("GITHUB_RUN_ID", "")
    sha = env.get("GITHUB_SHA", "")
    summary = dict(mode="ai-free", calls=0, total=len(bugs), tests=len(cases), failed=failed,
                   skipped=skipped, passed=len(cases)-failed-skipped, repository=repo, run=run,
                   commit=sha, branch=env.get("GITHUB_REF_NAME", "")[:160],
                   attempt=env.get("GITHUB_RUN_ATTEMPT", "1"), job=env.get("GITHUB_JOB", "")[:100])
    return dict(schema_version=1, scan_id=str(uuid.uuid4()), started_at=datetime.now(timezone.utc).isoformat(),
                duration_s=sum(float(c.get("time") or 0) for c in cases), isolation="ci",
                tool_version="securefix-ci/1", summary=summary, bugs=bugs)


class NoRedirect(request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def upload(payload, server, token):
    origin = parse.urlsplit(server)
    if (origin.scheme != "https" and not (origin.scheme == "http" and origin.hostname in {"127.0.0.1", "localhost"})) or not origin.hostname or origin.username or origin.path.strip("/") or origin.query or origin.fragment:
        raise ValueError("Invalid server origin")
    req = request.Request(server.rstrip("/") + "/api/ingest", json.dumps(payload, allow_nan=False).encode(),
                          {"Content-Type": "application/json", "Authorization": "Bearer " + token})
    with request.build_opener(NoRedirect).open(req, timeout=20) as response:
        if json.load(response).get("scan_id") != payload["scan_id"]:
            raise ValueError("Scan receipt mismatch")


def main(env):
    gate = env.get("SF_GATE", "fail")
    if gate not in {"observe", "fail"}:
        raise ValueError("Invalid gate")
    payload = collect(env.get("SF_REPORT", "results.xml"), env)
    s = payload["summary"]
    message = (f"SecureFix · {s['tests']} tests · {s['passed']} passed · {s['failed']} failed · "
               f"{s['skipped']} skipped · {s['total']} grouped findings · 0 AI calls")
    print(message)
    if env.get("GITHUB_STEP_SUMMARY"):
        with open(env["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as output:
            print("### " + message, file=output)
    if env.get("SF_TOKEN"):
        upload(payload, env.get("SF_SERVER", ""), env["SF_TOKEN"])
        print("SecureFix dashboard updated.")
    else:
        print("Summary only. No project token supplied.")
    return int(gate == "fail" and s["failed"] > 0)


if __name__ == "__main__":
    try:
        sys.exit(main(os.environ))
    except (OSError, ValueError, ET.ParseError, error.URLError) as exc:
        print(f"SecureFix could not validate or upload results ({type(exc).__name__}).", file=sys.stderr)
        sys.exit(2)
