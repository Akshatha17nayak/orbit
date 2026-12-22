import subprocess
from unittest.mock import Mock

from scripts import github_demo
from server import pulls


def test_demo_pushes_verified_branch(tmp_path, monkeypatch, capsys):
    remote = tmp_path / "remote.git"
    subprocess.run(["git", "init", "--bare", "-b", "main", str(remote)], check=True)
    root = tmp_path / "fixture"
    root.mkdir()
    report = github_demo.prepare(root, "low")
    run = subprocess.run

    def local_git(args, *rest, **kwargs):
        if isinstance(args, list) and args[0] == "git":
            args = [str(remote) if arg == "https://github.com/test/cart.git" else arg for arg in args]
        return run(args, *rest, **kwargs)

    monkeypatch.setattr(subprocess, "run", local_git)
    monkeypatch.setenv("SECUREFIX_GITHUB_TOKEN", "fake-token")
    monkeypatch.setenv("SECUREFIX_GITHUB_1", "test/cart:main")
    monkeypatch.setattr(pulls.requests, "get", Mock(return_value=Mock(json=lambda: [])))
    url = "https://github.com/test/cart/pull/1"
    create = Mock(return_value=Mock(json=lambda: {"html_url": url}))
    monkeypatch.setattr(pulls.requests, "post", create)
    monkeypatch.setattr(github_demo.uvicorn, "run", Mock())
    github_demo.push_initial(root, "test/cart", "fake-token")
    github_demo.serve(tmp_path, report)
    output = capsys.readouterr().out
    assert url in output and "fake-token" not in output
    payload = create.call_args.kwargs["json"]
    assert payload["base"] == "main"
    for ref, expression in [("main", "price + quantity"), (payload["head"], "price * quantity")]:
        assert expression in subprocess.check_output(["git", "show", ref + ":cart.py"], cwd=remote, text=True)
