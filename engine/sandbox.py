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


def docker_available(image="securefix-sandbox") -> bool:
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
    inspect = subprocess.run(
        ["docker", "image", "inspect", image],
        capture_output=True,
        text=True,
        timeout=15,
    )
    return inspect.returncode == 0


def run_tests(project_dir: str, timeout: int = 60, *, frontend=False) -> RunResult:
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

    if frontend:
        pytest_args.extend(["-o", "junit_family=legacy"])
    production = os.getenv("SECUREFIX_ENV", "local") != "local"
    image = "securefix-browser" if frontend else "securefix-sandbox"
    available = docker_available(image) if frontend else docker_available()
    if available:
        memory = "1g" if frontend else "512m"
        junit_file.touch(mode=0o600)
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
            "/tmp:rw,size=256m" if frontend else "/tmp:rw,size=64m",
            "-e", "HOME=/tmp",
            "--ulimit", "fsize=16777216:16777216",
            "--memory",
            memory,
            "--memory-swap",
            memory,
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
            f"{abs_dir}:/work:ro",
            "-v", f"{abs_dir}/.junit.xml:/work/.junit.xml:rw",
            "--user", f"{os.getuid()}:{os.getgid()}",
            "-w",
            "/work",
            image,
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
            junit_path=str(junit_file) if junit_file.exists() and junit_file.stat().st_size else None,
            timed_out=timed_out,
            isolation="docker",
        )

    if production:
        raise RuntimeError(f"Production scans require the {image} Docker image")
    print("WARNING: Docker sandbox unavailable; running in reduced isolation mode.", file=sys.stderr)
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
    env = {key: os.environ[key] for key in ("PATH", "LANG", "SYSTEMROOT") if key in os.environ}
    env.update(HOME=abs_dir, PYTEST_DISABLE_PLUGIN_AUTOLOAD="1")
    if frontend:
        local_args.extend(["-o", "junit_family=legacy"])
        from playwright.sync_api import sync_playwright
        with sync_playwright() as pw:
            env["PLAYWRIGHT_BROWSERS_PATH"] = str(Path(pw.chromium.executable_path).parents[2])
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
        junit_path=str(junit_file) if junit_file.exists() and junit_file.stat().st_size else None,
        timed_out=timed_out,
        isolation="reduced",
    )
