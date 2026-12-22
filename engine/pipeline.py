from collections import Counter
from datetime import datetime, timezone
import difflib
import json
import os
from engine import policy
from pathlib import Path
import shutil
import sys
import tempfile
import time
from uuid import uuid4
import warnings

from engine.fixer import FixError, propose_fix
from engine.models import Bug
from engine.llm import usage
from engine.rules import propose_rule
from engine.parser import parse_junit
from engine.policy import check_policy, recommended_action
from engine.sandbox import run_tests
from engine.verifier import verify_fix

TOOL_VERSION = "0.1.0"

IGNORE_NAMES = shutil.ignore_patterns(
    "node_modules", "playwright-report", "test-results", ".git", ".env*", "local.env*", "*.pem", "*.key", "*.db", "fix.md",
    "__pycache__",
    "venv",
    ".venv",
    ".junit.xml",
    ".llm_cache",
)


def _redact_text(text: str) -> str:
    if not text:
        return ""
    try:
        from engine.redact import redact  # type: ignore[reportMissingImports]
    except ModuleNotFoundError as exc:
        if exc.name != "engine.redact":
            raise
        warnings.warn(
            "engine.redact is unavailable; evidence will remain unredacted.",
            RuntimeWarning,
            stacklevel=2,
        )
        return text
    return redact(text)


def _scan_static_safe(project_dir: str) -> list[Bug]:
    try:
        from engine.static_rules import scan_static  # type: ignore[reportMissingImports]
    except ModuleNotFoundError as exc:
        if exc.name != "engine.static_rules":
            raise
        warnings.warn(
            "engine.static_rules is unavailable; static findings are omitted.",
            RuntimeWarning,
            stacklevel=2,
        )
        return []
    return list(scan_static(project_dir))


def _find_start_line(file_path: Path, snippet: str) -> int | None:
    if not file_path.is_file() or not snippet:
        return None
    try:
        text = file_path.read_text(encoding="utf-8", errors="replace").replace(
            "\r\n",
            "\n",
        )
    except OSError:
        return None
    index = text.find(snippet.replace("\r\n", "\n"))
    if index == -1:
        return None
    return text[:index].count("\n") + 1


def _build_summary(bugs: list[Bug]) -> dict[str, int]:
    counts = Counter(bug.status for bug in bugs)
    return {
        "total": len(bugs),
        "test_verified": counts.get("test_verified", 0),
        "fix_failed": counts.get("fix_failed", 0),
        "detected": counts.get("detected", 0),
        "reproduced": counts.get("reproduced", 0),
        "fix_generated": counts.get("fix_generated", 0),
    }


def scan_project(project_dir: str, use_llm: bool = False, verify: bool = True, *, progress=None, frontend=False) -> dict:
    """Each scan owns one shared model budget, including retries."""
    stats = dict(calls=0, prompt_tokens=0, completion_tokens=0)
    handle = usage.set(stats)
    try:
        report = _scan(project_dir, use_llm, verify, progress, frontend)
        report["summary"].update(stats)
        report["summary"]["mode"] = "hybrid" if use_llm and verify else "ai-free"
        return report
    finally:
        usage.reset(handle)


def _scan(project_dir, use_llm, verify, progress, frontend):
    """Run baseline tests, static checks, optional fixes, and verification."""
    original_path = Path(project_dir).resolve()
    started_at = datetime.now(timezone.utc).isoformat()
    started = time.monotonic()

    temp_dir = Path(tempfile.mkdtemp(prefix="securefix_scan_"))
    isolation = "reduced"
    bugs: list[Bug] = []

    try:
        shutil.copytree(
            original_path,
            temp_dir,
            ignore=lambda folder, names: set(IGNORE_NAMES(folder, names)) | {n for n in names if (Path(folder) / n).is_symlink()},
            dirs_exist_ok=True,
        )

        run_result = run_tests(str(temp_dir), frontend=True) if frontend else run_tests(str(temp_dir))
        isolation = run_result.isolation
        production = os.getenv("SECUREFIX_ENV", "local") != "local"
        if (production or frontend) and ((production and isolation != "docker") or run_result.timed_out or
                           run_result.exit_code not in (0, 1) or not run_result.junit_path):
            raise RuntimeError("Baseline test execution incomplete")

        baseline_failed: set[str] = set()
        if run_result.junit_path and Path(run_result.junit_path).is_file():
            runtime_bugs = parse_junit(run_result.junit_path, str(temp_dir))
            baseline_failed = {bug.test_id for bug in runtime_bugs}
            for bug in runtime_bugs:
                bug.evidence_before = _redact_text(bug.trace)
            bugs.extend(runtime_bugs)

        static_bugs = _scan_static_safe(str(temp_dir))
        for static_bug in static_bugs:
            static_bug.status = "detected"
            bugs.append(static_bug)

        seen = set()
        for index, bug in enumerate(bugs, start=1):
            if progress and index <= 10:
                progress(f"Reviewing finding {index} of {len(bugs)}")
            if bug.status != "reproduced":
                continue
            if not verify:
                bug.verify_reason = "Detection only. Verification disabled."
                continue
            if bug.severity == "high" or policy.manual([bug.file, *bug.related_files]):
                bug.verify_reason = "Manual review required before generating edits"
                if policy.manual([bug.file, *bug.related_files]):
                    bug.complexity = "hard"
                continue
            if production and index > 10:
                bug.verify_reason = "Scan limit reached. Review manually."
                continue
            key = (bug.file, bug.line, bug.category, bug.test_id)
            if key in seen:
                bug.verify_reason = "Duplicate failure. See the first occurrence."
                continue
            seen.add(key)
            if bug.category == "BrowserFailure":
                if not frontend or not bug.file:
                    bug.verify_reason = "Browser repair requires --frontend and one eligible src file."
                    continue
                from engine.frontend import propose_browser_fix
                proposal = propose_browser_fix(bug, str(temp_dir))
                if proposal is None:
                    bug.verify_reason = "No unique browser rule applies. Human review required."
                    continue
            else:
                proposal = propose_rule(bug, str(temp_dir))
            deterministic = proposal is not None
            if not deterministic and not use_llm:
                bug.verify_reason = "No matching deterministic rule. Human review required."
                continue
            hint = ""
            for attempt in range(1, 3):
                if not deterministic:
                    try:
                        proposal = propose_fix(bug, str(temp_dir), extra_hint=hint)
                    except (FixError, RuntimeError, ValueError, OSError) as exc:
                        bug.verify_reason = ("AI unavailable or budget exhausted. Human review required."
                                             if not isinstance(exc, FixError) else "Invalid proposal. Human review required.")
                        if bug.attempts:
                            bug.status = "fix_failed"
                        break
                bug.method = "rule" if deterministic else "ai"
                bug.complexity = policy.complexity(proposal.edits)
                bug.severity = proposal.severity
                bug.llm_confidence = None if deterministic else proposal.confidence
                bug.root_cause = _redact_text(proposal.root_cause)
                bug.design_note = _redact_text(proposal.design_note)
                if bug.complexity == "hard" or bug.severity == "high" or proposal.confidence < .6:
                    bug.verify_reason = "Proposed edit requires human intervention."
                    bug.diff = ""
                    break
                if bug.file.startswith("tests/") and proposal.edits:
                    edit = proposal.edits[0]
                    bug.file = edit["file"].replace("\\", "/")
                    bug.line = _find_start_line(temp_dir / bug.file, edit["old"]) or bug.line
                bug.attempts = attempt
                if frontend:
                    result = verify_fix(str(temp_dir), bug, proposal, baseline_failed,
                                        browser_baseline=run_result.junit_path)
                else:
                    result = verify_fix(str(temp_dir), bug, proposal, baseline_failed)
                if bug.category == "BrowserFailure" and result.verified:
                    # Repeat from a fresh disposable copy to reject a transient green run.
                    bug.attempts += 1
                    first_diff = result.diff
                    result = verify_fix(str(temp_dir), bug, proposal, baseline_failed,
                                        browser_baseline=run_result.junit_path)
                    if result.verified and first_diff != result.diff:
                        bug.status = "fix_failed"
                        bug.verify_reason = "Browser reruns produced different patches"
                        break
                    if result.verified:
                        result.reason = "Full browser suite passed twice on fresh copies with the same diff"
                bug.diff = result.diff
                bug.evidence_after = _redact_text(result.after_log)
                bug.verify_reason = result.reason
                bug.status = "test_verified" if result.verified else "fix_failed"
                if result.verified or deterministic:
                    break
                hint = f"Previous patch failed: {result.reason}"
            print(f"[{index}/{len(bugs)}] {bug.test_id} -> {bug.status} ({bug.method})",
                  file=sys.stderr, flush=True)

        duration_s = round(time.monotonic() - started, 2)
        summary = _build_summary(bugs)
        summary["browser_verified"] = sum(b.category == "BrowserFailure" and b.status == "test_verified" for b in bugs)
        summary["verified_by_rule"] = sum(b.method == "rule" and b.status == "test_verified" for b in bugs)
        summary["verified_by_ai"] = sum(b.method == "ai" and b.status == "test_verified" for b in bugs)

        return {
            "schema_version": 1,
            "scan": {
                "id": str(uuid4()),
                "started_at": started_at,
                "duration_s": duration_s,
                "isolation": isolation,
                "tool_version": TOOL_VERSION,
            },
            "bugs": [bug.to_dict() for bug in bugs],
            "summary": summary,
        }
    finally:
        shutil.rmtree(temp_dir)


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print(
            "Usage: python -m engine.pipeline <project_dir>",
            file=sys.stderr,
        )
        sys.exit(1)
    report = scan_project(sys.argv[1])
    print(json.dumps(report, indent=2))
