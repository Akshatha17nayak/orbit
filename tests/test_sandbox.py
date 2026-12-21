from pathlib import Path

import pytest

from engine.sandbox import docker_available, run_tests


def test_passing_project(tmp_path: Path):
    (tmp_path / "test_ok.py").write_text("def test_add():\n    assert 1 + 1 == 2\n", encoding="utf-8")
    res = run_tests(str(tmp_path), timeout=20)
    assert res.exit_code == 0
    assert res.timed_out is False


def test_failing_project_writes_junit(tmp_path: Path):
    (tmp_path / "test_fail.py").write_text("def test_boom():\n    assert 1 == 2\n", encoding="utf-8")
    res = run_tests(str(tmp_path), timeout=20)
    assert res.exit_code == 1
    assert res.junit_path is not None
    assert Path(res.junit_path).exists()


def test_timeout_triggers(tmp_path: Path):
    (tmp_path / "test_hang.py").write_text("def test_hang():\n    while True:\n        pass\n", encoding="utf-8")
    res = run_tests(str(tmp_path), timeout=5)
    assert res.timed_out is True


@pytest.mark.skipif(not docker_available(), reason="Docker sandbox image not available")
def test_docker_blocks_network(tmp_path: Path):
    (tmp_path / "test_net.py").write_text(
        "import socket\n"
        "def test_no_net():\n"
        "    try:\n"
        "        socket.create_connection(('1.1.1.1', 80), timeout=3)\n"
        "        assert False, 'network should be blocked'\n"
        "    except OSError:\n"
        "        assert True\n",
        encoding="utf-8",
    )
    res = run_tests(str(tmp_path), timeout=25)
    assert res.isolation == "docker"
    assert res.exit_code == 0
