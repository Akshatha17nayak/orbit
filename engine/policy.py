"""Deterministic guardrails for proposed source edits."""

from dataclasses import dataclass
import ast
import io
import re
import tokenize
from typing import Any


@dataclass
class PolicyResult:
    blocked: bool
    findings: list[str]
    risk: str


_DANGEROUS_ADDITIONS = (
    "os.system",
    "subprocess",
    "eval(",
    "exec(",
    "__import__",
    "shutil.rmtree",
    "os.remove",
    "os.unlink",
    "requests",
    "urllib",
    "socket",
    "http.client",
)
_PROTECTED_BASENAMES = {
    "conftest.py",
    "pytest.ini",
    "setup.cfg",
    "tox.ini",
    "pyproject.toml",
}


def _edits(proposal: Any) -> list[dict[str, Any]]:
    raw = getattr(proposal, "edits", []) or []
    return [item for item in raw if isinstance(item, dict)]


def _source_texts(sources: Any) -> list[str]:
    if isinstance(sources, str):
        return [sources]
    if isinstance(sources, dict):
        sources = sources.values()
    try:
        return [value for value in sources if isinstance(value, str)]
    except TypeError:
        return []


def _literal_tokens(source: str) -> set[tuple[str, Any]]:
    values: set[tuple[str, Any]] = set()
    try:
        for token in tokenize.generate_tokens(io.StringIO(source).readline):
            if token.type == tokenize.STRING:
                try:
                    values.add(("string", ast.literal_eval(token.string)))
                except Exception:
                    continue
            elif token.type == tokenize.NUMBER:
                try:
                    values.add(("number", float(token.string) if any(c in token.string.lower() for c in ".e") else int(token.string, 0)))
                except ValueError:
                    continue
    except (tokenize.TokenError, IndentationError):
        pass
    return values


def _path_is_protected(raw_path: str) -> bool:
    path = raw_path.replace("\\", "/").strip("/")
    parts = [part.lower() for part in path.split("/") if part]
    if not parts:
        return False
    basename = parts[-1]
    return (
        "tests" in parts
        or ".github" in parts
        or basename in _PROTECTED_BASENAMES
        or basename.startswith(".env")
        or basename.startswith("dockerfile")
        or (basename.startswith("requirements") and basename.endswith(".txt"))
    )


def check_policy(bug, proposal, diff_text, baseline_test_sources) -> PolicyResult:
    """Check a proposed patch without calling an LLM or executing project code."""
    edits = _edits(proposal)
    paths = {
        str(edit.get("file", "")).replace("\\", "/").strip("/")
        for edit in edits
        if edit.get("file")
    }
    lines = str(diff_text or "").splitlines()
    added_lines = [line[1:] for line in lines if line.startswith("+") and not line.startswith("+++")]
    removed_lines = [line[1:] for line in lines if line.startswith("-") and not line.startswith("---")]
    changed_line_count = len(added_lines) + len(removed_lines)
    findings: list[str] = []
    blocked = False

    if len(paths) > 2:
        blocked = True
        findings.append("Patch changes more than 2 files.")
    if changed_line_count > 20:
        blocked = True
        findings.append("Patch changes more than 20 added or removed lines.")
    protected = sorted(path for path in paths if _path_is_protected(path))
    if protected:
        blocked = True
        findings.append(f"Patch touches protected path: {protected[0]}.")
    dangerous = next(
        (pattern for line in added_lines for pattern in _DANGEROUS_ADDITIONS if pattern in line),
        None,
    )
    if dangerous:
        blocked = True
        findings.append(f"Added code contains blocked operation: {dangerous}.")

    if any(re.match(r"\s*(?:from\s+\S+\s+import\b|import\s+\S+)", line) for line in added_lines):
        findings.append("Patch adds a new import; review the dependency and side effects.")
    if len(removed_lines) > len(added_lines) + 5:
        findings.append("Patch removes more lines than it adds by more than 5.")

    source_literals: set[tuple[str, Any]] = set()
    for source in _source_texts(baseline_test_sources):
        source_literals.update(_literal_tokens(source))
    added_literals: set[tuple[str, Any]] = set()
    for line in added_lines:
        added_literals.update(_literal_tokens(line))
    if source_literals.intersection(added_literals):
        findings.append("Added literal also appears in the failing test source (possible test special-casing).")

    try:
        confidence = float(getattr(bug, "llm_confidence", 1.0))
    except (TypeError, ValueError):
        confidence = 1.0
    attempts = getattr(bug, "attempts", 0) or 0
    special_case = any("special-casing" in finding for finding in findings)
    changed_file_lines = changed_line_count
    if blocked or special_case or confidence < 0.5 or attempts == 2:
        risk = "high"
    elif findings or changed_file_lines > 8:
        risk = "medium"
    else:
        risk = "low"
    return PolicyResult(blocked=blocked, findings=findings, risk=risk)


def recommended_action(bug) -> str:
    """Return a deterministic reviewer instruction for a finding."""
    if getattr(bug, "status", "") == "detected" or getattr(bug, "category", "") == "HardcodedSecret":
        return "Review and rotate the key"
    if (
        getattr(bug, "status", "") == "fix_failed"
        or getattr(bug, "blocked", False)
        or getattr(bug, "risk", "") == "high"
    ):
        return "Wake a human: automation cannot be trusted here"
    if getattr(bug, "risk", "") == "medium":
        return "Review carefully before approving"
    return "Review and approve"
