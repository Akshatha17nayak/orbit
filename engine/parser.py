import ast
import re
import xml.etree.ElementTree as ET
from pathlib import Path
from uuid import uuid4

from engine.models import Bug

FRAME_RE = re.compile(r"^(\S+\.py):(\d+): in (\w+)", re.MULTILINE)
EXC_RE = re.compile(r"^E\s+([A-Za-z_][A-Za-z0-9_.]*(?:Error|Exception))", re.MULTILINE)

SEVERITY_MAP = {
    "ZeroDivisionError": "high",
    "KeyError": "high",
    "AttributeError": "high",
    "IndexError": "medium",
    "AssertionError": "medium",
}


def _normalize_rel(raw_path: str, project_dir: str) -> str:
    p = raw_path.replace("\\", "/")
    if p.startswith("./"):
        p = p[2:]
    proj = Path(project_dir).resolve()
    try:
        full = Path(raw_path).resolve()
        if str(full).startswith(str(proj)):
            return full.relative_to(proj).as_posix()
    except OSError:
        pass
    return p


def _test_file_from_id(test_id: str) -> str:
    return test_id.split("::", 1)[0]


def _imported_project_files(test_file_rel: str, project_dir: str) -> list[str]:
    proj = Path(project_dir)
    test_path = proj / test_file_rel
    if not test_path.resolve().is_relative_to(proj.resolve()) or not test_path.is_file():
        return []
    try:
        tree = ast.parse(test_path.read_text(encoding="utf-8"))
    except (SyntaxError, OSError):
        return []

    found: list[str] = []
    for node in ast.walk(tree):
        candidates: list[str] = []
        if isinstance(node, ast.ImportFrom) and node.module:
            candidates.append(node.module.replace(".", "/") + ".py")
        elif isinstance(node, ast.Import):
            for alias in node.names:
                candidates.append(alias.name.replace(".", "/") + ".py")
        for rel in candidates:
            if (proj / rel).is_file() and rel not in found:
                found.append(rel)
    return found


def parse_junit(xml_path: str, project_dir: str) -> list[Bug]:
    """Parse a pytest JUnit XML file into structured Bug records."""
    tree = ET.parse(xml_path)
    root = tree.getroot()
    bugs: list[Bug] = []

    for tc in root.iter("testcase"):
        failure = tc.find("failure")
        if failure is None:
            failure = tc.find("error")
        if failure is None:
            continue

        classname = tc.attrib.get("classname", "")
        name = tc.attrib.get("name", "")
        if classname:
            test_file = classname.replace(".", "/") + ".py"
            test_id = f"{test_file}::{name}"
        else:
            test_id = name

        message = failure.attrib.get("message", "")
        trace = failure.text or ""

        exc_match = EXC_RE.search(trace)
        category = exc_match.group(1) if exc_match else "TestFailure"
        severity = SEVERITY_MAP.get(category, "medium")

        frames = FRAME_RE.findall(trace)
        norm_frames = [(_normalize_rel(f, project_dir), int(line), fn) for f, line, fn in frames]
        non_test_frames = [fr for fr in norm_frames if not fr[0].startswith("tests/")]

        if non_test_frames:
            bug_file, bug_line, bug_func = non_test_frames[-1]
        elif norm_frames:
            bug_file, bug_line, bug_func = norm_frames[-1]
        else:
            bug_file, bug_line, bug_func = _test_file_from_id(test_id), 0, name

        related: list[str] = []
        for f_path, _, _ in non_test_frames:
            if f_path not in related:
                related.append(f_path)
        for imp in _imported_project_files(_test_file_from_id(test_id), project_dir):
            if imp not in related:
                related.append(imp)

        sources = tc.findall("./properties/property[@name='securefix_source']")
        if sources:
            # The marker is a hint only. Apply a separate allowlist before reading any source.
            from engine.policy import frontend_source
            candidate = sources[0].get("value", "")
            category = "BrowserFailure"
            bug_file = candidate if len(sources) == 1 and frontend_source(candidate) else ""
            related = [bug_file] if bug_file else []
            bug_line, bug_func = 0, ""

        bugs.append(
            Bug(
                id=str(uuid4()),
                category=category,
                severity=severity,
                file=bug_file,
                line=bug_line,
                function=bug_func,
                test_id=test_id,
                message=message,
                trace=trace,
                related_files=related,
                status="reproduced",
            )
        )

    return bugs
