"""Conservative defaults. Impact, edit complexity and confidence are independent."""
import re
from pathlib import Path

SENSITIVE = re.compile(r"auth|password|permission|secret|payment|billing|crypto|security|migration|credential|token|settings|session|webhook|admin|checkout|wallet", re.I)


def source(root, name):
    path = (Path(root) / name).resolve()
    return (path.is_relative_to(Path(root).resolve()) and path.suffix == ".py"
            and path.is_file() and path.stat().st_size <= 256_000)


def manual(paths):
    return len(set(paths)) > 3 or any(SENSITIVE.search(path) for path in paths)


def complexity(edits):
    paths = {e["file"] for e in edits}
    lines = sum(max(len(e["old"].splitlines()), len(e["new"].splitlines())) for e in edits)
    if manual(paths) or lines > 50 or len(edits) > 8:
        return "hard"
    return "easy" if len(paths) == 1 and lines <= 8 and len(edits) <= 2 else "medium"


def route(bug):
    level = getattr(bug, "complexity", None)
    confidence = bug.llm_confidence
    if bug.severity == "high" or level == "hard" or manual([bug.file]):
        return "manual"
    if confidence is not None and not 0.6 <= confidence <= 1:
        return "manual"
    if bug.file.endswith((".js", ".jsx")):
        return "approval"
    if bug.severity == "medium" or level == "medium" or (confidence is not None and confidence < .9):
        return "approval"
    return "automatic"


def frontend_source(name):
    """Only application code under src/ may receive a browser repair."""
    if not re.fullmatch(r"src/(?:[\w-]+/)*[\w-]+\.(?:js|jsx)", name):
        return False
    parts = Path(name).parts
    blocked = {"test", "tests", "__tests__", "__mocks__", "fixtures", "e2e", "vendor",
               "node_modules", "generated", "dist", "build", "scripts", "config"}
    return not (manual([name]) or any(p.lower() in blocked for p in parts)
                or Path(name).stem.lower().startswith(("test_", "spec_")))
