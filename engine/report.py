from collections import Counter
from datetime import date
import re
from typing import Any

DISCLAIMER = (
    "These fixes are test-verified, not guaranteed correct. "
    "A human must review them before applying."
)
KNOWN_STATUSES = (
    "detected",
    "reproduced",
    "fix_generated",
    "test_verified",
    "fix_failed",
)


def _scan_details(report: dict[str, Any]) -> tuple[str, str]:
    scan = report.get("scan") or {}
    started_at = scan.get("started_at") or report.get("started_at")
    scan_date = str(started_at)[:10] if started_at else date.today().isoformat()
    isolation = scan.get("isolation") or report.get("isolation") or "unknown"
    return scan_date, str(isolation)


def _summary_table(bugs: list[dict[str, Any]]) -> list[str]:
    counts = Counter(str(bug.get("status", "unknown")) for bug in bugs)
    statuses = list(KNOWN_STATUSES)
    statuses.extend(sorted(status for status in counts if status not in KNOWN_STATUSES))
    rows = ["| Status | Count |", "| --- | ---: |"]
    rows.extend(
        f"| {status.replace('_', ' ').title()} | {counts[status]} |"
        for status in statuses
        if counts[status]
    )
    if not any(counts.values()):
        rows.append("| None | 0 |")
    return rows


def _fence(content: str, language: str) -> str:
    longest = max((len(run) for run in re.findall(r"`+", content)), default=0)
    fence = "`" * max(3, longest + 1)
    return f"{fence}{language}\n{content}\n{fence}"


def _value(value: Any) -> str:
    return str(value) if value not in (None, "") else "(none provided)"


def _bug_section(bug: dict[str, Any]) -> list[str]:
    category = _value(bug.get("category"))
    file_path = _value(bug.get("file"))
    line = bug.get("line", 0)
    status = str(bug.get("status", "unknown"))
    status_label = status.replace("_", " ").title()
    lines = [
        f"## {category} in {file_path}:{line}",
        "",
        f"**Status:** {status_label}",
        f"**Method:** {bug.get('method', 'detection')}",
        f"**Test:** {_value(bug.get('test_id'))}",
    ]

    if status == "detected":
        finding = bug.get("message") or category
        suggestion = bug.get("root_cause") or bug.get("design_note")
        lines.extend(
            [
                "",
                f"**Finding:** {_value(finding)}",
                f"**Suggestion:** {_value(suggestion)}",
            ]
        )
        return lines

    lines.extend(
        [
            f"**Severity:** {_value(bug.get('severity'))}",
            "",
            "## Root cause",
            _value(bug.get("root_cause")),
            "",
            "## Decision needed",
            _value(bug.get("design_note")),
        ]
    )
    if status == "fix_failed":
        lines.extend(["", "Automatic fix failed. A human needs to look at this."])
    lines.extend(
        [
            "",
            "**Before**",
            _fence(_value(bug.get("evidence_before")), "text"),
            "",
            "**After**",
            _fence(_value(bug.get("evidence_after")), "text"),
            "",
            "**Diff**",
            _fence(str(bug.get("diff") or ""), "diff"),
            "",
            f"**Verification reason:** {_value(bug.get('verify_reason'))}",
            f"**Attempts:** {bug.get('attempts', 0)}",
        ]
    )
    return lines


def render_fix_md(report: dict) -> str:
    scan_date, isolation = _scan_details(report)
    bugs = report.get("bugs") or []
    lines = [
        DISCLAIMER,
        "",
        f"# SecureFix Report - {scan_date} ({isolation} isolation)",
        "",
        "## Summary",
        "",
        *_summary_table(bugs),
    ]

    metrics = report.get("summary") or {}
    if "mode" in metrics:
        lines.extend(["", f"Mode: {metrics['mode']} | AI calls: {metrics.get('calls', 0)} | "
                       f"Rule-verified fixes: {metrics.get('verified_by_rule', 0)} | "
                       f"AI-assisted verified fixes: {metrics.get('verified_by_ai', 0)}"])
    for bug in bugs:
        lines.extend(["", *_bug_section(bug)])

    return "\n".join(lines).rstrip() + "\n"
