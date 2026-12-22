from dataclasses import dataclass
from pathlib import Path
import os
import shutil
import subprocess
import sys
import uuid


@dataclass
class RunResult:
    exit_code: int
    stdout: str
    stderr: str
    junit_path: str | None
    timed_out: bool
    isolation: str


class DockerRequiredError(RuntimeError):
    """Raised when Docker is required but the sandbox cannot be used."""


def _docker_required() -> bool:
    return os.environ.get("REQUIRE_DOCKER", "").strip().lower() in {
        "1", "true", "yes", "on"
    }


def docker_available() -> bool:
    """Return True if Docker daemon is reachable and securefix-sandbox image exists."""
    if shutil.which("docker") is None:
        return False
    try:
        info = subprocess.run(
            ["docker", "info"],
            capture_output=True,
            text=True,
            timeout=15,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    if info.returncode != 0:
        return False
    try:
        inspect = subprocess.run(
            ["docker", "image", "inspect", "securefix-sandbox"],
            capture_output=True,
            text=True,
            timeout=15,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return inspect.returncode == 0


def run_tests(project_dir: str, timeout: int = 60) -> RunResult:
    """Run pytest on a COPY of project_dir inside Docker (preferred) or reduced mode."""
    use_docker = docker_available()
    if not use_docker and _docker_required():
        raise DockerRequiredError(
            "Docker is required, but Docker or the securefix-sandbox image is unavailable. "
            "Start Docker Desktop and build the image with: "
            "docker build -t securefix-sandbox -f engine/Dockerfile.sandbox engine"
        )

    abs_dir = str(Path(project_dir).resolve())
    junit_file = Path(abs_dir) / ".junit.xml"
    if junit_file.exists():
        junit_file.unlink()

    pytest_args = [
        "python",
        "-m",
        "pytest",
        "-q",
        "--tb=short",
        "-p",
        "no:cacheprovider",
        "--junitxml=/work/.junit.xml",
    ]

    if use_docker:
        container_name = f"securefix-run-{uuid.uuid4().hex[:12]}"
        cmd = [
            "docker",
            "run",
            "--rm",
            "--name",
            container_name,
            "--network",
            "none",
            "--read-only",
            "--tmpfs",
            "/tmp:rw,size=64m",
            "--memory",
            "512m",
            "--memory-swap",
            "512m",
            "--cpus",
            "1",
            "--pids-limit",
            "128",
            "--cap-drop",
            "ALL",
            "--security-opt",
            "no-new-privileges",
            "-e",
            "PYTHONDONTWRITEBYTECODE=1",
            "-v",
            f"{abs_dir}:/work",
            "-w",
            "/work",
            "securefix-sandbox",
            *pytest_args,
        ]
        try:
            proc = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=timeout,
            )
            timed_out = False
            exit_code = proc.returncode
            stdout, stderr = proc.stdout, proc.stderr
        except subprocess.TimeoutExpired as exc:
            subprocess.run(
                ["docker", "kill", container_name],
                capture_output=True,
                text=True,
                timeout=15,
            )
            timed_out = True
            exit_code = 124
            stdout = (exc.stdout or "") if isinstance(exc.stdout, str) else ""
            stderr = (exc.stderr or "") if isinstance(exc.stderr, str) else ""

        return RunResult(
            exit_code=exit_code,
            stdout=stdout,
            stderr=stderr,
            junit_path=str(junit_file) if junit_file.exists() else None,
            timed_out=timed_out,
            isolation="docker",
        )

    print(
        "\n!!! SECURITY WARNING: Docker sandbox unavailable. "
        "Running project tests on the host in REDUCED isolation. "
        "Do not use this mode for untrusted code. !!!\n",
        file=sys.stderr,
        flush=True,
    )
    local_args = [
        sys.executable,
        "-m",
        "pytest",
        "-q",
        "--tb=short",
        "-p",
        "no:cacheprovider",
        f"--junitxml={junit_file}",
    ]
    env = os.environ.copy()
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    try:
        proc = subprocess.run(
            local_args,
            cwd=abs_dir,
            env=env,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
        timed_out = False
        exit_code = proc.returncode
        stdout, stderr = proc.stdout, proc.stderr
    except subprocess.TimeoutExpired as exc:
        timed_out = True
        exit_code = 124
        stdout = (exc.stdout or "") if isinstance(exc.stdout, str) else ""
        stderr = (exc.stderr or "") if isinstance(exc.stderr, str) else ""

    return RunResult(
        exit_code=exit_code,
        stdout=stdout,
        stderr=stderr,
        junit_path=str(junit_file) if junit_file.exists() else None,
        timed_out=timed_out,
        isolation="reduced",
    )
