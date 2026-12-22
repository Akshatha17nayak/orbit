import json
import os
import subprocess
from pathlib import Path
from typing import Any

import requests
import typer

from engine.sandbox import DockerRequiredError, docker_available

app = typer.Typer(no_args_is_help=True)

UPLOAD_ERRORS = {
    401: "Authentication failed (401). Please log in again.",
    409: "The server rejected this report as a conflict (409).",
    413: "The report is too large for the server (413).",
    422: "The server could not validate this report (422).",
}


def config_path() -> Path:
    return Path.home() / ".ourtool.json"


def _show_version(value: bool) -> None:
    if value:
        typer.echo("0.1.0")
        raise typer.Exit()


@app.callback()
def cli(
    version: bool = typer.Option(
        False,
        "--version",
        callback=_show_version,
        is_eager=True,
        help="Show the CLI version.",
    ),
) -> None:
    del version


def scan_project(
    project_dir: str,
    *,
    use_llm: bool = False,
    verify: bool = True,
    frontend: bool = False,
) -> dict[str, Any]:
    from engine.pipeline import scan_project as run_scan

    return run_scan(project_dir, use_llm=use_llm, verify=verify, frontend=frontend)


def render_fix_md(report: dict[str, Any]) -> str:
    try:
        from engine.report import render_fix_md as render
    except ModuleNotFoundError as exc:
        if exc.name != "engine.report":
            raise
        raise RuntimeError("engine.report.render_fix_md is not available yet") from exc

    return render(report)


@app.command()
def login(
    server: str = typer.Option(..., help="SecureFix server URL."),
    token: str = typer.Option(..., help="Authentication token."),
) -> None:
    path = config_path()
    try:
        descriptor = os.open(
            path,
            os.O_WRONLY | os.O_CREAT | os.O_TRUNC,
            0o600,
        )
        with os.fdopen(descriptor, "w", encoding="utf-8") as config_file:
            json.dump({"server": server.rstrip("/"), "token": token}, config_file)
            config_file.write("\n")
        if os.name != "nt":
            os.chmod(path, 0o600)
    except OSError as exc:
        typer.echo(f"Could not save configuration: {exc}", err=True)
        raise typer.Exit(code=1) from exc

    typer.echo("Saved.")


def _load_config() -> dict[str, str]:
    try:
        with config_path().open(encoding="utf-8") as config_file:
            config = json.load(config_file)
    except FileNotFoundError as exc:
        raise RuntimeError(
            "Not logged in. Run 'python -m cli.main login --server URL --token TOKEN'."
        ) from exc
    except (OSError, json.JSONDecodeError) as exc:
        raise RuntimeError("Could not read ~/.ourtool.json.") from exc

    if not isinstance(config, dict) or not config.get("server") or not config.get("token"):
        raise RuntimeError("~/.ourtool.json must contain server and token values.")
    return {"server": str(config["server"]).rstrip("/"), "token": str(config["token"])}


def _summary(report: dict[str, Any]) -> str:
    bugs = report.get("bugs", [])
    counts: dict[str, int] = {}
    for bug in bugs:
        status = str(bug.get("status", "unknown"))
        counts[status] = counts.get(status, 0) + 1

    rows = ["Status       Count"]
    rows.extend(f"{status:<12} {count}" for status, count in sorted(counts.items()))
    isolation = report.get("scan", {}).get("isolation", "unknown")
    rows.append(f"Isolation    {isolation}")
    return "\n".join(rows)


def _ingest_payload(report: dict[str, Any]) -> dict[str, Any]:
    scan = report.get("scan") or {}
    return {
        "schema_version": report.get("schema_version", 1),
        "scan_id": scan.get("id", report.get("scan_id")),
        "started_at": scan.get("started_at", report.get("started_at")),
        "duration_s": scan.get("duration_s", report.get("duration_s", 0)),
        "isolation": scan.get("isolation", report.get("isolation", "unknown")),
        "tool_version": scan.get(
            "tool_version",
            report.get("tool_version", "0.1.0"),
        ),
        "summary": report.get("summary", {}),
        "revision": report.get("revision"),
        "bugs": [{k: v for k, v in b.items() if k not in {"trace", "message", "related_files"}}
                 for b in report.get("bugs", [])],
    }


def _upload(report: dict[str, Any], config: dict[str, str]) -> None:
    try:
        response = requests.post(
            f"{config['server']}/api/ingest",
            json=_ingest_payload(report),
            headers={"Authorization": f"Bearer {config['token']}"},
            timeout=30,
        )
    except requests.RequestException:
        typer.echo("Could not reach the SecureFix server.", err=True)
        raise typer.Exit(code=1)

    if response.status_code in UPLOAD_ERRORS:
        typer.echo(UPLOAD_ERRORS[response.status_code], err=True)
        raise typer.Exit(code=1)
    if not response.ok:
        typer.echo(f"Upload failed (HTTP {response.status_code}).", err=True)
        raise typer.Exit(code=1)

    typer.echo("Report uploaded.")


def clean_revision(project: Path) -> str | None:
    def git(*args):
        return subprocess.check_output(["git", *args], cwd=project,
                                       stderr=subprocess.DEVNULL, text=True).strip()
    try:
        if not git("rev-parse", "--show-prefix") and git("status", "--porcelain") in {"", "?? fix.md"}:
            return git("rev-parse", "HEAD")
    except (OSError, subprocess.CalledProcessError):
        pass
    return None


@app.command()
def scan(
    project_dir: Path = typer.Argument(..., exists=True, file_okay=False, dir_okay=True),
    no_upload: bool = typer.Option(False, "--no-upload", help="Keep the report local."),
    metadata_only: bool = typer.Option(
        False,
        "--metadata-only",
        help="Remove diffs and evidence before uploading.",
    ),
    frontend: bool = typer.Option(False, "--frontend", help="Verify marked JS and JSX failures with browser tests."),
    ai_fallback: bool = typer.Option(False, "--ai-fallback", help="Allow AI only for unmatched failures."),
    no_verify: bool = typer.Option(False, "--no-verify", help="Detect only. No edits or AI calls."),
) -> None:
    resolved_project = project_dir.resolve()
    require_docker = require_docker or os.environ.get("REQUIRE_DOCKER", "").strip().lower() in {
        "1", "true", "yes", "on"
    }
    if require_docker and not docker_available():
        typer.secho(
            "Docker is required, but Docker or the securefix-sandbox image is unavailable. "
            "Start Docker Desktop and build the image with: "
            "docker build -t securefix-sandbox -f engine/Dockerfile.sandbox engine",
            fg=typer.colors.RED,
            err=True,
        )
        raise typer.Exit(code=1)
    typer.echo("Scanning project...", err=True)
    revision = clean_revision(resolved_project) if not no_upload and not metadata_only else None
    report = scan_project(
        str(resolved_project),
        use_llm=ai_fallback and not no_verify,
        verify=not no_verify,
        frontend=frontend,
    )

    if revision and revision == clean_revision(resolved_project):
        report["revision"] = revision
    elif not no_upload and not metadata_only:
        typer.echo("PR creation skipped. Scan a clean Git repository root.", err=True)

    try:
        fix_markdown = render_fix_md(report)
        fix_path = resolved_project / "fix.md"
        fix_path.write_text(fix_markdown, encoding="utf-8")
    except (OSError, RuntimeError) as exc:
        typer.echo(f"Could not write fix.md: {exc}", err=True)
        raise typer.Exit(code=1) from exc

    typer.echo(f"Fix report: {fix_path}")
    typer.echo(_summary(report))
    metrics = report.get("summary", {})
    typer.echo(f"AI calls: {metrics.get('calls', 0)} | Verified rule fixes: {metrics.get('verified_by_rule', 0)}")

    if no_upload:
        typer.echo("Upload skipped.")
        return

    if metadata_only:
        for bug in report.get("bugs", []):
            for field in ("diff", "evidence_before", "evidence_after", "root_cause", "design_note", "verify_reason"):
                bug[field] = ""

    try:
        config = _load_config()
    except RuntimeError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(code=1) from exc
    _upload(report, config)


if __name__ == "__main__":
    app()
