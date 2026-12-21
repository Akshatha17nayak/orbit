from collections import Counter
from datetime import datetime, timezone
import json
from pathlib import Path
import shutil
import sys
import tempfile
import time
from uuid import uuid4
import warnings

from engine.fixer import FixError, propose_fix
from engine.models import Bug
from engine.parser import parse_junit
from engine.sandbox import run_tests
from engine.verifier import verify_fix

TOOL_VERSION = "0.1.0"

IGNORE_NAMES = shutil.ignore_patterns(
    ".git",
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


def scan_project(project_dir: str, use_llm: bool = True, verify: bool = True) -> dict:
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
            ignore=IGNORE_NAMES,
            dirs_exist_ok=True,
        )

        run_result = run_tests(str(temp_dir))
        isolation = run_result.isolation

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

        for index, bug in enumerate(bugs, start=1):
            if bug.status != "reproduced" or not use_llm:
                print(
                    f"[{index}/{len(bugs)}] {bug.test_id or bug.file} -> {bug.status}",
                    file=sys.stderr,
                    flush=True,
                )
                continue

            try:
                proposal = propose_fix(bug, str(temp_dir))
            except FixError as exc:
                bug.status = "fix_failed"
                bug.verify_reason = str(exc)
                bug.attempts = 0
                print(
                    f"[{index}/{len(bugs)}] {bug.test_id} -> fix_failed ({exc})",
                    file=sys.stderr,
                    flush=True,
                )
                continue

            bug.status = "fix_generated"
            bug.root_cause = proposal.root_cause
            bug.design_note = proposal.design_note
            bug.severity = proposal.severity
            bug.llm_confidence = proposal.confidence

            if bug.file.startswith("tests/") and proposal.edits:
                first_edit = proposal.edits[0]
                edit_rel = first_edit.get("file", "").replace("\\", "/")
                if edit_rel:
                    bug.file = edit_rel
                    found_line = _find_start_line(
                        temp_dir / edit_rel,
                        first_edit.get("old", ""),
                    )
                    if found_line is not None:
                        bug.line = found_line

            if not verify:
                print(
                    f"[{index}/{len(bugs)}] {bug.test_id} -> fix_generated (verify=False)",
                    file=sys.stderr,
                    flush=True,
                )
                continue

            attempts = 1
            verification = verify_fix(
                str(temp_dir),
                bug,
                proposal,
                baseline_failed,
            )
            if not verification.verified:
                attempts = 2
                retry_hint = f"Previous patch failed: {verification.reason}"
                try:
                    retry_proposal = propose_fix(
                        bug,
                        str(temp_dir),
                        extra_hint=retry_hint,
                    )
                    bug.root_cause = retry_proposal.root_cause
                    bug.design_note = retry_proposal.design_note
                    bug.severity = retry_proposal.severity
                    bug.llm_confidence = retry_proposal.confidence
                    verification = verify_fix(
                        str(temp_dir),
                        bug,
                        retry_proposal,
                        baseline_failed,
                    )
                except FixError as exc:
                    bug.attempts = attempts
                    bug.diff = verification.diff
                    bug.evidence_after = _redact_text(verification.after_log)
                    bug.verify_reason = f"retry failed: {exc}"
                    bug.status = "fix_failed"
                    print(
                        f"[{index}/{len(bugs)}] {bug.test_id} -> fix_failed",
                        file=sys.stderr,
                        flush=True,
                    )
                    continue

            bug.attempts = attempts
            bug.diff = verification.diff
            bug.evidence_after = _redact_text(verification.after_log)
            bug.verify_reason = verification.reason
            bug.status = "test_verified" if verification.verified else "fix_failed"
            print(
                f"[{index}/{len(bugs)}] {bug.test_id} -> {bug.status}",
                file=sys.stderr,
                flush=True,
            )

        duration_s = round(time.monotonic() - started, 2)
        summary = _build_summary(bugs)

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
