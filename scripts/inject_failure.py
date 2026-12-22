"""Create reversible, committed failure states in the demo shop app."""

import argparse
from pathlib import Path
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[1]
DEMO_APP = ROOT / "demo" / "shop_app"
BASE_FILE = ROOT / "demo" / ".inject_base"
TARGETS = (
    "demo/shop_app/shop/orders.py",
    "demo/shop_app/shop/settings.py",
    "demo/shop_app/tests/test_orders.py",
)
ALLOWED_DIRTY_PREFIX = "demo/shop_app/"

BAD_DEPLOY = '''"""Small order total helper for the demo application."""

from collections.abc import Iterable


def order_total(items: Iterable[dict[str, float]], tax_rate: float) -> float:
    """Return item prices after optional fractional discounts and tax."""
    subtotal = sum(
        item["price"] * (1 - item.get("discount", 0.0))
        for item in items
    )
    taxed_subtotal = subtotal * (1 + tax_rate)
    return round(taxed_subtotal * (1 + tax_rate), 2)
'''


def _git(*args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(
        ["git", *args],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    if check and result.returncode != 0:
        detail = result.stderr.strip() or result.stdout.strip()
        raise RuntimeError(f"git {' '.join(args)} failed: {detail}")
    return result


def _status_entries() -> list[tuple[str, str]]:
    result = _git("status", "--porcelain", "--untracked-files=all")
    entries = []
    for line in result.stdout.splitlines():
        if len(line) < 4:
            continue
        path = line[3:].split(" -> ")[-1].strip().strip('"').replace("\\", "/")
        entries.append((line[:2], path))
    return entries


def _status_paths() -> list[str]:
    return [path for _, path in _status_entries()]


def _ensure_no_unrelated_changes() -> None:
    unrelated = [
        path
        for path in _status_paths()
        if not path.startswith(ALLOWED_DIRTY_PREFIX) and path != "demo/.inject_base"
    ]
    if unrelated:
        sample = ", ".join(unrelated[:5])
        raise RuntimeError(
            "Refusing demo injection while unrelated worktree changes exist "
            f"({sample}). Commit or otherwise preserve that work before injecting."
        )


def _require_committed_baseline_files() -> None:
    dirty = set(_status_paths())
    for path in TARGETS:
        tracked = _git("ls-files", "--error-unmatch", "--", path, check=False)
        if tracked.returncode != 0 or path in dirty:
            raise RuntimeError(
                "Commit the three pristine order demo files before injecting a "
                f"failure; baseline file is missing or changed: {path}"
            )


def _base_sha() -> str:
    if not BASE_FILE.is_file():
        raise FileNotFoundError(
            f"No injection base recorded at {BASE_FILE}; run bad_deploy or broken_config first."
        )
    sha = BASE_FILE.read_text(encoding="ascii").strip()
    if len(sha) != 40 or any(char not in "0123456789abcdef" for char in sha.lower()):
        raise ValueError(f"Invalid base commit in {BASE_FILE}")
    return sha


def _check_injection_history(base_sha: str) -> None:
    ancestor = _git("merge-base", "--is-ancestor", base_sha, "HEAD", check=False)
    if ancestor.returncode != 0:
        raise RuntimeError("The recorded injection base is not an ancestor of HEAD.")

    commits = _git("rev-list", f"{base_sha}..HEAD").stdout.splitlines()
    for commit in commits:
        changed = _git("diff-tree", "--no-commit-id", "--name-only", "-r", commit).stdout
        outside = [
            path.replace("\\", "/")
            for path in changed.splitlines()
            if path and not path.replace("\\", "/").startswith(ALLOWED_DIRTY_PREFIX)
        ]
        if outside:
            raise RuntimeError(
                "Refusing hard reset: commits after the recorded base include "
                f"non-demo paths ({', '.join(outside[:5])})."
            )


def _save_base_once() -> str:
    if BASE_FILE.exists():
        base = _base_sha()
        _check_injection_history(base)
        return base
    sha = _git("rev-parse", "HEAD").stdout.strip()
    if len(sha) != 40:
        raise RuntimeError("Could not determine the current Git commit.")
    BASE_FILE.write_text(sha + "\n", encoding="ascii")
    return sha


def _commit_injection(message: str) -> None:
    _git("add", "--", *TARGETS)
    _git("commit", "--only", "-m", message, "--", *TARGETS)


def _inject_bad_deploy() -> None:
    _ensure_no_unrelated_changes()
    _require_committed_baseline_files()
    _save_base_once()
    orders = DEMO_APP / "shop" / "orders.py"
    if orders.read_text(encoding="utf-8") == BAD_DEPLOY:
        raise RuntimeError("bad_deploy is already applied; run reset before applying it again.")
    orders.write_text(BAD_DEPLOY, encoding="utf-8")
    _commit_injection("Optimize order totals (v2.4.1)")
    print("Committed bad_deploy demo state.")


def _inject_broken_config() -> None:
    _ensure_no_unrelated_changes()
    _require_committed_baseline_files()
    base = _save_base_once()
    _check_injection_history(base)
    settings = DEMO_APP / "shop" / "settings.py"
    content = settings.read_text(encoding="utf-8")
    if 'TAX_RATE = "18%"' in content:
        raise RuntimeError("broken_config is already applied; run reset before applying it again.")
    if "TAX_RATE = 0.18" not in content:
        raise RuntimeError("Expected baseline TAX_RATE = 0.18 in shop/settings.py.")
    settings.write_text(content.replace("TAX_RATE = 0.18", 'TAX_RATE = "18%"', 1), encoding="utf-8")
    _commit_injection("Update tax config")
    print("Committed broken_config demo state.")


def _reset() -> None:
    _ensure_no_unrelated_changes()
    base = _base_sha()
    _check_injection_history(base)
    unsafe_changes = [
        f"{status} {path}"
        for status, path in _status_entries()
        if not (status == "??" and path in {"demo/.inject_base", "demo/shop_app/fix.md"})
    ]
    if unsafe_changes:
        raise RuntimeError(
            "Refusing hard reset while worktree changes exist: "
            + ", ".join(unsafe_changes[:5])
        )
    _git("reset", "--hard", base)
    print(f"Demo app reset to {base[:7]}. Injection base retained at {BASE_FILE}.")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("bad_deploy", "broken_config", "reset"))
    args = parser.parse_args(argv)

    print("WARNING: This creates local demo commits. DO NOT PUSH them.")
    if args.command in {"bad_deploy", "broken_config"}:
        print(
            "Before each demo, prime the replay cache with the real LLM:\n"
            "  python scripts/inject_failure.py bad_deploy\n"
            "  python -m engine.pipeline demo/shop_app\n"
            "  python scripts/inject_failure.py broken_config\n"
            "  python -m engine.pipeline demo/shop_app\n"
            "  python scripts/inject_failure.py reset"
        )

    try:
        _git("rev-parse", "--show-toplevel")
        if args.command == "bad_deploy":
            _inject_bad_deploy()
        elif args.command == "broken_config":
            _inject_broken_config()
        else:
            _reset()
    except (FileNotFoundError, RuntimeError, ValueError) as exc:
        print(f"Could not apply demo command: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
