"""Small, best-effort Git blame helper for review context."""

from datetime import datetime, timezone
from pathlib import Path
import subprocess


def _age(timestamp: int) -> str:
    seconds = max(0, int(datetime.now(timezone.utc).timestamp()) - timestamp)
    if seconds < 60:
        return "just now"
    if seconds < 3600:
        count, unit = seconds // 60, "minute"
    elif seconds < 86400:
        count, unit = seconds // 3600, "hour"
    elif seconds < 2592000:
        count, unit = seconds // 86400, "day"
    elif seconds < 31536000:
        count, unit = seconds // 2592000, "month"
    else:
        count, unit = seconds // 31536000, "year"
    return f"{count} {unit}{'' if count == 1 else 's'} ago"


def suspect_commit(project_dir: str, file: str, line: int) -> dict | None:
    """Return blame metadata for one line, or ``None`` if git cannot resolve it."""
    if line < 1 or not file:
        return None
    try:
        result = subprocess.run(
            ["git", "blame", "-L", f"{line},{line}", "--porcelain", "--", file],
            cwd=Path(project_dir),
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
    except (OSError, subprocess.SubprocessError, ValueError):
        return None
    if result.returncode != 0 or not result.stdout:
        return None

    fields: dict[str, str] = {}
    try:
        for raw_line in result.stdout.splitlines():
            if raw_line.startswith("\t"):
                break
            key, separator, value = raw_line.partition(" ")
            if separator:
                fields.setdefault(key, value)
        sha = result.stdout.splitlines()[0].split()[0]
        if len(sha) != 40:
            return None
        if sha == "0" * 40:
            return {
                "sha": "uncommitted",
                "subject": "uncommitted change",
                "author": "Working tree",
                "age": "just now",
            }
        timestamp = int(fields["author-time"])
        return {
            "sha": sha[:7],
            "subject": fields.get("summary", ""),
            "author": fields.get("author", ""),
            "age": _age(timestamp),
        }
    except (IndexError, KeyError, TypeError, ValueError):
        return None
