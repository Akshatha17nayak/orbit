import argparse
from pathlib import Path
import shutil
import sys

ROOT = Path(__file__).resolve().parents[1]
PRISTINE_DEMO = ROOT / "demo" / "pristine" / "shop_app"
DEMO_APP = ROOT / "demo" / "shop_app"
DATABASE = ROOT / "server" / "securefix.db"


def _validate_pristine(source: Path, destination: Path) -> None:
    if not source.is_dir():
        raise FileNotFoundError(f"Pristine demo directory not found: {source}")
    required = (
        source / "main.py",
        source / "shop" / "cart.py",
        source / "shop" / "orders.py",
        source / "shop" / "settings.py",
        source / "tests",
        source / "tests" / "test_orders.py",
    )
    missing = [path for path in required if not path.exists()]
    if missing:
        raise FileNotFoundError(
            "Pristine demo copy is incomplete: "
            + ", ".join(str(path) for path in missing)
        )
    if source.resolve() == destination.resolve():
        raise ValueError("Pristine source and demo destination must be different.")


def _restore_demo(source: Path, destination: Path) -> None:
    _validate_pristine(source, destination)
    if destination.is_symlink():
        raise RuntimeError(f"Refusing to replace symlink: {destination}")

    if destination.is_dir():
        shutil.rmtree(destination)
    elif destination.exists():
        destination.unlink()

    shutil.copytree(
        source,
        destination,
        ignore=shutil.ignore_patterns(
            "__pycache__",
            ".pytest_cache",
            ".junit.xml",
            "out.xml",
            "fix.md",
        ),
    )


def _remove_database(path: Path) -> None:
    if path.is_dir() and not path.is_symlink():
        raise IsADirectoryError(f"Expected a database file, found a directory: {path}")
    if path.exists() or path.is_symlink():
        path.unlink()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Restore the seeded demo app and recreate the local dashboard database."
    )
    confirmation = parser.add_mutually_exclusive_group()
    confirmation.add_argument(
        "--yes",
        action="store_true",
        help="Reset without prompting.",
    )
    confirmation.add_argument(
        "--dry-run",
        action="store_true",
        help="Show the exact targets without changing them.",
    )
    args = parser.parse_args(argv)

    _validate_pristine(PRISTINE_DEMO, DEMO_APP)
    print(f"Demo source: {PRISTINE_DEMO}")
    print(f"Demo destination to replace: {DEMO_APP}")
    print(f"Database to delete and reseed: {DATABASE}")

    if args.dry_run:
        print("Dry run only; no files or database were changed.")
        return 0

    if not args.yes:
        try:
            answer = input("This deletes local demo state. Continue? [y/N] ")
        except EOFError:
            answer = ""
        if answer.strip().casefold() not in {"y", "yes"}:
            print("Reset cancelled.")
            return 1

    _restore_demo(PRISTINE_DEMO, DEMO_APP)
    _remove_database(DATABASE)

    sys.path.insert(0, str(ROOT))
    from server.seed import seed_database

    token = seed_database()
    print("Demo restored and dashboard database seeded.")
    print(f"Project token (copy it now): {token}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
