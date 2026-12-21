import difflib
import os
import re
import stat
import tempfile
from pathlib import Path


class PatchError(Exception):
    """Raised when a patch is unsafe, ambiguous, or cannot be applied."""


BLOCKED_EXACT_NAMES = {
    "conftest.py",
    "pytest.ini",
    "setup.cfg",
    "tox.ini",
    "pyproject.toml",
}


def _validate_rel_path(project_root: Path, raw_file: str) -> tuple[str, Path]:
    if not isinstance(raw_file, str) or not raw_file.strip():
        raise PatchError("edit file path is empty")
    if "\x00" in raw_file:
        raise PatchError("edit file path contains a null character")

    normalized = raw_file.replace("\\", "/")
    if (
        os.path.isabs(raw_file)
        or normalized.startswith("/")
        or re.match(r"^[A-Za-z]:", normalized)
    ):
        raise PatchError(f"absolute path not allowed: {raw_file}")

    raw_parts = normalized.split("/")
    if ".." in raw_parts:
        raise PatchError(f"path escapes project root: {raw_file}")
    parts = [part for part in raw_parts if part and part != "."]
    if not parts:
        raise PatchError(f"edit file path is empty: {raw_file}")

    rel_posix = "/".join(parts)
    if parts[0].casefold() == "tests":
        raise PatchError(f"editing tests/ is forbidden: {rel_posix}")
    if parts[0].casefold() == ".github":
        raise PatchError(f"editing .github/ is forbidden: {rel_posix}")
    if parts[-1].casefold() in BLOCKED_EXACT_NAMES:
        raise PatchError(f"editing test config '{parts[-1]}' is forbidden")

    real_root = os.path.realpath(str(project_root))
    real_target = os.path.realpath(os.path.join(real_root, *parts))
    try:
        common_path = os.path.commonpath([real_root, real_target])
    except ValueError as exc:
        raise PatchError(f"resolved path escapes project root: {raw_file}") from exc
    if os.path.normcase(common_path) != os.path.normcase(real_root):
        raise PatchError(f"resolved path escapes project root: {raw_file}")

    return rel_posix, Path(real_target)


def _create_temp_file(target: Path, content: bytes, mode: int) -> Path:
    fd, temp_name = tempfile.mkstemp(prefix=f".{target.name}.", dir=str(target.parent))
    temp_path = Path(temp_name)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        os.chmod(temp_path, stat.S_IMODE(mode))
    except BaseException:
        temp_path.unlink(missing_ok=True)
        raise
    return temp_path


def apply_edits(project_dir: str, edits: list[dict]) -> list[str]:
    """Atomically apply exact search/replace edits to project_dir."""
    if not isinstance(edits, list) or not edits:
        raise PatchError("edits must be a non-empty list")

    root = Path(project_dir)
    staged_contents: dict[Path, tuple[bytes, str, int]] = {}
    changed_rel: list[str] = []

    for edit in edits:
        if not isinstance(edit, dict):
            raise PatchError("edit must be a dict")
        rel_file = edit.get("file", "")
        old = edit.get("old")
        new = edit.get("new")
        if not isinstance(old, str) or not isinstance(new, str):
            raise PatchError("edit 'old' and 'new' must be strings")
        if not old:
            raise PatchError("edit 'old' must not be empty")

        rel_posix, target_path = _validate_rel_path(root, rel_file)
        if target_path in staged_contents:
            raw_bytes, current_text, original_mode = staged_contents[target_path]
        else:
            if not target_path.is_file():
                raise PatchError(f"target file does not exist: {rel_posix}")
            try:
                raw_bytes = target_path.read_bytes()
                current_text = raw_bytes.decode("utf-8")
            except (OSError, UnicodeDecodeError) as exc:
                raise PatchError(f"cannot read UTF-8 target file {rel_posix}: {exc}") from exc
            original_mode = target_path.stat().st_mode

        has_crlf = "\r\n" in current_text
        normalized_current = current_text.replace("\r\n", "\n")
        normalized_old = old.replace("\r\n", "\n")
        normalized_new = new.replace("\r\n", "\n")

        count = normalized_current.count(normalized_old)
        if count == 0:
            raise PatchError(f"old text not found in {rel_posix}")
        if count > 1:
            raise PatchError(f"old text matched {count} times in {rel_posix}")

        updated_norm = normalized_current.replace(normalized_old, normalized_new, 1)
        updated_text = updated_norm.replace("\n", "\r\n") if has_crlf else updated_norm
        staged_contents[target_path] = (raw_bytes, updated_text, original_mode)
        if rel_posix not in changed_rel:
            changed_rel.append(rel_posix)

    new_files: dict[Path, Path] = {}
    backups: dict[Path, Path] = {}
    committed: list[Path] = []

    try:
        for target_path, (original, updated, mode) in staged_contents.items():
            new_files[target_path] = _create_temp_file(
                target_path,
                updated.encode("utf-8"),
                mode,
            )
            backups[target_path] = _create_temp_file(target_path, original, mode)

        for target_path, temp_path in new_files.items():
            os.replace(temp_path, target_path)
            committed.append(target_path)
    except OSError as exc:
        rollback_errors: list[str] = []
        for target_path in reversed(committed):
            backup = backups[target_path]
            try:
                os.replace(backup, target_path)
            except OSError as rollback_exc:
                rollback_errors.append(f"{target_path}: {rollback_exc}")
        if rollback_errors:
            details = "; ".join(rollback_errors)
            raise PatchError(
                f"patch failed and rollback was incomplete: {exc}; {details}"
            ) from exc
        raise PatchError(f"could not apply patch: {exc}") from exc
    finally:
        for temp_path in (*new_files.values(), *backups.values()):
            temp_path.unlink(missing_ok=True)

    return changed_rel


def make_diff(before_dir: str, after_dir: str, changed: list[str]) -> str:
    """Return unified diff across changed relative paths."""
    before_root = Path(before_dir)
    after_root = Path(after_dir)
    chunks: list[str] = []

    for rel in changed:
        rel_posix = rel.replace("\\", "/")
        before_file = before_root / rel_posix
        after_file = after_root / rel_posix

        before_lines = (
            before_file.read_text(encoding="utf-8", errors="replace").splitlines(keepends=True)
            if before_file.is_file()
            else []
        )
        after_lines = (
            after_file.read_text(encoding="utf-8", errors="replace").splitlines(keepends=True)
            if after_file.is_file()
            else []
        )

        diff_lines = difflib.unified_diff(
            before_lines,
            after_lines,
            fromfile=f"a/{rel_posix}",
            tofile=f"b/{rel_posix}",
        )
        chunks.append("".join(diff_lines))

    return "\n".join(chunk for chunk in chunks if chunk)
