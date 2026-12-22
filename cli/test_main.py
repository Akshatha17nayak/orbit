import json
from pathlib import Path

from typer.testing import CliRunner

from cli import main

runner = CliRunner()


def _report():
    return {
        "schema_version": 1,
        "scan": {
            "id": "8c3a61d8-4d0f-4ca8-9e3e-1a589f9ee2b0",
            "started_at": "2026-12-21T09:15:00Z",
            "duration_s": 1.25,
            "isolation": "reduced",
            "tool_version": "0.1.0",
        },
        "summary": {"total": 1, "fix_failed": 1},
        "bugs": [
            {
                "id": "5d208393-7731-4bde-824d-e074275fe700",
                "category": "IndexError",
                "severity": "medium",
                "file": "shop/cart.py",
                "line": 2,
                "function": "last_item",
                "test_id": "tests/test_cart.py::test_last_item",
                "status": "fix_failed",
                "diff": "patch",
                "evidence_before": "before",
                "evidence_after": "after",
            }
        ],
    }


def test_login_saves_configuration(monkeypatch, tmp_path):
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    monkeypatch.setattr(Path, "home", lambda: tmp_path)

    result = runner.invoke(
        main.app,
        ["login", "--server", "http://localhost:8000/", "--token", "local-token"],
    )

    assert result.exit_code == 0
    assert result.stdout.strip() == "Saved."
    assert json.loads((tmp_path / ".ourtool.json").read_text()) == {
        "server": "http://localhost:8000",
        "token": "local-token",
    }


def test_version_option():
    result = runner.invoke(main.app, ["--version"])

    assert result.exit_code == 0
    assert result.stdout.strip() == "0.1.0"


def test_metadata_only_blanks_uploaded_evidence(monkeypatch, tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    (tmp_path / ".ourtool.json").write_text(
        json.dumps({"server": "http://localhost:8000", "token": "local-token"})
    )
    report = _report()
    posted = {}
    monkeypatch.setattr(main, "scan_project", lambda *args, **kwargs: report)
    monkeypatch.setattr(main, "render_fix_md", lambda _report: "# Fixes\n")

    def fake_post(url, **kwargs):
        posted["url"] = url
        posted.update(kwargs)

        class Response:
            status_code = 200
            ok = True

        return Response()

    monkeypatch.setattr(main.requests, "post", fake_post)
    result = runner.invoke(main.app, ["scan", str(project), "--metadata-only"])

    assert result.exit_code == 0
    assert posted["json"]["bugs"][0]["diff"] == ""
    assert posted["json"]["bugs"][0]["evidence_before"] == ""
    assert posted["json"]["bugs"][0]["evidence_after"] == ""
    assert posted["url"] == "http://localhost:8000/api/ingest"
    assert posted["timeout"] == 30
    assert posted["json"]["scan_id"] == "8c3a61d8-4d0f-4ca8-9e3e-1a589f9ee2b0"
    assert posted["json"]["isolation"] == "reduced"
    assert "scan" not in posted["json"]


def test_upload_payload_matches_dashboard_contract():
    from server.main import IngestReport

    IngestReport.model_validate_json(json.dumps(main._ingest_payload(_report())))


def test_unauthorized_upload_has_friendly_message(monkeypatch, tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    (tmp_path / ".ourtool.json").write_text(
        json.dumps({"server": "http://localhost:8000", "token": "local-token"})
    )
    monkeypatch.setattr(main, "scan_project", lambda *args, **kwargs: _report())
    monkeypatch.setattr(main, "render_fix_md", lambda _report: "# Fixes\n")

    class Response:
        status_code = 401
        ok = False

    monkeypatch.setattr(main.requests, "post", lambda *args, **kwargs: Response())
    result = runner.invoke(main.app, ["scan", str(project)])

    assert result.exit_code == 1
    assert "Authentication failed (401)." in result.output
    assert "Traceback" not in result.output


def test_no_upload_makes_no_network_call(monkeypatch, tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    monkeypatch.setattr(main, "scan_project", lambda *args, **kwargs: _report())
    monkeypatch.setattr(
        main.requests,
        "post",
        lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("unexpected upload")),
    )

    result = runner.invoke(main.app, ["scan", str(project), "--no-upload"])

    assert result.exit_code == 0
    assert "Upload skipped." in result.output
    assert (project / "fix.md").read_text().startswith(
        "These fixes are test-verified, not guaranteed correct."
    )


def test_require_docker_stops_before_scanning_when_unavailable(monkeypatch, tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    monkeypatch.setattr(main, "docker_available", lambda: False)
    monkeypatch.setattr(
        main,
        "scan_project",
        lambda *args, **kwargs: (_ for _ in ()).throw(
            AssertionError("scan should not run without Docker")
        ),
    )

    result = runner.invoke(main.app, ["scan", str(project), "--require-docker"])

    assert result.exit_code == 1
    assert "Docker is required" in result.output
    assert "Traceback" not in result.output
