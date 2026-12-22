from dataclasses import dataclass
from collections import Counter
import hashlib
import os
import subprocess
from pathlib import Path
import shutil
import tempfile
import xml.etree.ElementTree as ET

from engine.models import Bug
from engine.parser import parse_junit
from engine.patcher import PatchError, apply_edits, make_diff
from engine.sandbox import run_tests

TAMPER_CONFIG_FILES = (
    "conftest.py",
    "pytest.ini",
    "setup.cfg",
    "tox.ini",
    "pyproject.toml",
)

IGNORE_NAMES = shutil.ignore_patterns(
    ".git",
    "__pycache__",
    "venv",
    ".venv",
    ".junit.xml",
    ".llm_cache",
)


@dataclass
class VerifyResult:
    verified: bool
    reason: str
    after_log: str
    diff: str


def _hash_test_surface(root: Path) -> dict[str, str]:
    digests: dict[str, str] = {}
    tests_dir = root / "tests"
    if tests_dir.is_dir():
        for path in sorted(tests_dir.rglob("*")):
            if path.is_file():
                rel = path.relative_to(root).as_posix()
                digests[rel] = hashlib.sha256(path.read_bytes()).hexdigest()

    for config_name in TAMPER_CONFIG_FILES:
        config_path = root / config_name
        if config_path.is_file():
            digests[config_name] = hashlib.sha256(config_path.read_bytes()).hexdigest()

    return digests


def _tail_lines(text: str, count: int = 40) -> str:
    if not text:
        return ""
    lines = text.splitlines()
    return "\n".join(lines[-count:])


def _test_id_from_case(testcase: ET.Element) -> str:
    classname = testcase.attrib.get("classname", "")
    name = testcase.attrib.get("name", "")
    if classname:
        test_file = classname.replace(".", "/") + ".py"
        return f"{test_file}::{name}"
    return name


def _target_test_passed(xml_path: str, test_id: str) -> bool:
    root = ET.parse(xml_path).getroot()
    matching_cases = [
        testcase
        for testcase in root.iter("testcase")
        if _test_id_from_case(testcase) == test_id
    ]
    return bool(matching_cases) and all(
        testcase.find("failure") is None
        and testcase.find("error") is None
        and testcase.find("skipped") is None
        for testcase in matching_cases
    )


def _coverage(xml_path):
    cases, passed = Counter(), Counter()
    for case in ET.parse(xml_path).getroot().iter("testcase"):
        name = _test_id_from_case(case)
        cases[name] += 1
        if all(case.find(tag) is None for tag in ("failure", "error", "skipped")):
            passed[name] += 1
    return cases, passed


def verify_fix(
    original_dir: str,
    bug: Bug,
    proposal,
    baseline_failed: set[str],
    *, browser_baseline=None,
) -> VerifyResult:
    """Verify a proposed patch on a disposable copy of original_dir."""
    original_path = Path(original_dir).resolve()
    temp_dir = Path(tempfile.mkdtemp(prefix="securefix_verify_"))

    try:
        shutil.copytree(
            original_path,
            temp_dir,
            ignore=IGNORE_NAMES,
            dirs_exist_ok=True,
        )
        before_hashes = _hash_test_surface(temp_dir)

        try:
            changed = apply_edits(str(temp_dir), proposal.edits)
        except PatchError as exc:
            return VerifyResult(
                verified=False,
                reason=f"patch did not apply: {exc}",
                after_log="",
                diff="",
            )

        after_hashes = _hash_test_surface(temp_dir)
        if after_hashes != before_hashes:
            return VerifyResult(
                verified=False,
                reason="patch modified tests or test config",
                after_log="",
                diff="",
            )

        expected = {name: (temp_dir / name).read_bytes() for name in changed}
        result = run_tests(str(temp_dir), frontend=True) if browser_baseline else run_tests(str(temp_dir))
        if _hash_test_surface(temp_dir) != before_hashes or any(
                not (temp_dir / name).is_file() or (temp_dir / name).read_bytes() != data
                for name, data in expected.items()):
            return VerifyResult(False, "Tests modified the patch or test files", "", "")
        after_log = _tail_lines(result.stdout, 40)
        diff = make_diff(str(original_path), str(temp_dir), changed)

        if os.getenv("SECUREFIX_ENV", "local") == "production":
            if result.isolation != "docker":
                return VerifyResult(False, "Isolated verification required", after_log, "")
            # Only a patch that reproduces the exact tested bytes can be published.
            with tempfile.TemporaryDirectory() as replay:
                for name in changed:
                    dest = Path(replay) / name
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(original_path / name, dest)
                applied = subprocess.run(["git", "apply", "--whitespace=nowarn", "-"], cwd=replay,
                                         input=diff, text=True, capture_output=True, timeout=10)
                if applied.returncode or any((Path(replay) / name).read_bytes() != (temp_dir / name).read_bytes()
                                             for name in changed):
                    return VerifyResult(False, "Diff did not reproduce tested files", after_log, "")
        if result.timed_out:
            return VerifyResult(
                verified=False,
                reason="tests timed out",
                after_log=after_log,
                diff=diff,
            )

        if not result.junit_path or not Path(result.junit_path).is_file():
            return VerifyResult(
                verified=False,
                reason="test run broke: JUnit report is missing",
                after_log=after_log,
                diff=diff,
            )

        try:
            if browser_baseline:
                baseline, passing = _coverage(browser_baseline)
                current, passed = _coverage(result.junit_path)
                if (current != baseline or passing - passed or result.exit_code != 0
                        or (bug.category == "BrowserFailure" and passed != current)):
                    return VerifyResult(False, "Browser suite incomplete or failing", after_log, diff)
            bugs_after = parse_junit(result.junit_path, str(temp_dir))
            target_fixed = _target_test_passed(result.junit_path, bug.test_id)
        except (OSError, ET.ParseError) as exc:
            return VerifyResult(
                verified=False,
                reason=f"test run broke: could not parse JUnit report: {exc}",
                after_log=after_log,
                diff=diff,
            )

        failed_after = {failed_bug.test_id for failed_bug in bugs_after}
        allowed_failures = set(baseline_failed) | {bug.test_id}
        new_failures = sorted(failed_after - allowed_failures)
        no_regressions = not new_failures

        if target_fixed and no_regressions and result.exit_code in (0, 1):
            return VerifyResult(
                verified=True,
                reason="target test passes; no new failures",
                after_log=after_log,
                diff=diff,
            )

        if not target_fixed and no_regressions:
            return VerifyResult(
                verified=False,
                reason=f"target test {bug.test_id} still fails or did not pass",
                after_log=after_log,
                diff=diff,
            )

        if target_fixed:
            return VerifyResult(
                verified=False,
                reason=f"target test passes but {new_failures[0]} now fails",
                after_log=after_log,
                diff=diff,
            )

        return VerifyResult(
            verified=False,
            reason=f"target test still fails and {new_failures[0]} now fails",
            after_log=after_log,
            diff=diff,
        )
    finally:
        shutil.rmtree(temp_dir)
