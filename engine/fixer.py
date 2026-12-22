from dataclasses import dataclass
import json
import math
from pathlib import Path
import re
import warnings

from engine.llm import complete
from engine.models import Bug
from engine.policy import source

SYSTEM_PROMPT = (
    "Return ONLY JSON with keys root_cause, severity (low|medium|high), "
    "confidence (0-1), edits (list of {file, old, new}), design_note. "
    "Make the smallest possible change. 'old' must be copied EXACTLY from the file "
    "and appear only once. Never edit tests. Never hardcode or special-case values "
    "taken from the test just to make it pass; fix the underlying logic. Never add "
    "dependencies. If the right behaviour is ambiguous, choose the safest option and "
    "explain the choice in design_note."
)


@dataclass
class FixProposal:
    root_cause: str
    severity: str
    confidence: float
    edits: list[dict]
    design_note: str


class FixError(Exception):
    """Raised when the LLM fails to return a valid, safe FixProposal."""


def _redact_text(text: str) -> str:
    try:
        from engine.redact import redact
    except ModuleNotFoundError as exc:
        if exc.name != "engine.redact":
            raise
        warnings.warn(
            "engine.redact is unavailable; sending prompt text without redaction.",
            RuntimeWarning,
            stacklevel=2,
        )
        return text
    return redact(text)


def _read_numbered(path: Path) -> str:
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    return "\n".join(f"{idx + 1}: {line}" for idx, line in enumerate(lines))


def build_prompt(bug: Bug, project_dir: str, extra_hint: str = "") -> tuple[str, str]:
    proj = Path(project_dir)
    parts: list[str] = [
        f"Category: {bug.category}",
        f"Message: {bug.message}",
        f"Test ID: {bug.test_id}",
        f"Target location: {bug.file}:{bug.line} in {bug.function}",
        f"Traceback:\n{_redact_text(bug.trace)}",
    ]

    test_file_rel = bug.test_id.split("::", 1)[0] if "::" in bug.test_id else ""
    test_path = proj / test_file_rel
    if test_file_rel and source(proj, test_file_rel):
        parts.append(f"Failing test ({test_file_rel}):\n{_redact_text(_read_numbered(test_path))}")

    allowed = list(dict.fromkeys(bug.related_files or ([bug.file] if bug.file else [])))
    for rel in allowed:
        rel_clean = rel.replace("\\", "/")
        if rel_clean.startswith("tests/"):
            continue
        file_path = proj / rel_clean
        if source(proj, rel_clean):
            parts.append(f"File {rel_clean}:\n{_redact_text(_read_numbered(file_path))}")

    if extra_hint:
        parts.append(f"Retry hint: {_redact_text(extra_hint)}")

    return SYSTEM_PROMPT, _redact_text("\n\n".join(parts))


def _strip_fences(raw: str) -> str:
    text = raw.strip()
    match = re.match(r"^```(?:json)?\s*\n(.*?)\n```\s*$", text, re.DOTALL | re.IGNORECASE)
    if match:
        return match.group(1).strip()
    return text


def _parse_and_validate(raw: str, allowed_files: set[str]) -> FixProposal:
    cleaned = _strip_fences(raw)
    try:
        data = json.loads(cleaned)
    except json.JSONDecodeError as exc:
        raise FixError(f"invalid JSON: {exc}") from exc

    if not isinstance(data, dict):
        raise FixError("response JSON must be an object")

    edits = data.get("edits")
    if not isinstance(edits, list) or len(edits) == 0:
        raise FixError("edits must be a non-empty list")

    validated_edits: list[dict] = []
    for item in edits:
        if not isinstance(item, dict):
            raise FixError("each edit must be an object")
        for key in ("file", "old", "new"):
            if key not in item or not isinstance(item[key], str):
                raise FixError(f"edit missing string key '{key}'")
        rel_file = item["file"].replace("\\", "/")
        if rel_file.startswith("tests/") or rel_file not in allowed_files:
            raise FixError(f"edit file '{rel_file}' is not in allowed related_files")
        if item["old"] == item["new"]:
            raise FixError("edit has old == new")
        validated_edits.append({"file": rel_file, "old": item["old"], "new": item["new"]})

    severity = str(data.get("severity", "medium")).lower()
    if severity not in {"low", "medium", "high"}:
        severity = "medium"

    try:
        confidence = float(data.get("confidence", 0.5))
    except (TypeError, ValueError):
        confidence = 0.5
    confidence = confidence if math.isfinite(confidence) and 0 <= confidence <= 1 else 0.0

    root_cause = str(data.get("root_cause", "")).strip()
    design_note = str(data.get("design_note", "")).strip()
    if not root_cause:
        raise FixError("root_cause is required")

    return FixProposal(
        root_cause=root_cause,
        severity=severity,
        confidence=confidence,
        edits=validated_edits,
        design_note=design_note,
    )


def propose_fix(bug: Bug, project_dir: str, extra_hint: str = "") -> FixProposal:
    """Ask LLM for a validated FixProposal; retry once on invalid JSON/schema."""
    allowed_files = {
        f.replace("\\", "/")
        for f in (bug.related_files or ([bug.file] if bug.file else []))
        if source(project_dir, f) and not f.replace("\\", "/").startswith("tests/")
    }
    system, user = build_prompt(bug, project_dir, extra_hint=extra_hint)

    first_reply = complete(system, user)
    try:
        proposal = _parse_and_validate(first_reply, allowed_files)
        proposal.from_cache = bool(getattr(first_reply, "from_cache", False))
        return proposal
    except FixError as first_err:
        retry_user = f"{user}\n\nPrevious response failed validation: {first_err}. Return ONLY valid JSON."
        second_reply = complete(system, retry_user)
        try:
            proposal = _parse_and_validate(second_reply, allowed_files)
            proposal.from_cache = bool(getattr(second_reply, "from_cache", False))
            return proposal
        except FixError as second_err:
            failure = FixError(f"retry failed: {second_err}")
            failure.from_cache = bool(
                getattr(first_reply, "from_cache", False)
                or getattr(second_reply, "from_cache", False)
            )
            raise failure from second_err
