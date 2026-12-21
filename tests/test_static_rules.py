import json
from pathlib import Path

import pytest

from engine.static_rules import scan_static


@pytest.mark.parametrize(
    ("source", "expected_name", "expected_function", "secret"),
    [
        (
            'API_KEY = "demo_key_abcdef123456"\n',
            "API_KEY",
            "",
            "demo_key_abcdef123456",
        ),
        (
            'def configure():\n    password = "safe-example-value"\n',
            "password",
            "configure",
            "safe-example-value",
        ),
        (
            'refresh_token = "refresh-token-value"\n',
            "refresh_token",
            "",
            "refresh-token-value",
        ),
        (
            'def load():\n    apiKey = "another-example-secret"\n',
            "apiKey",
            "load",
            "another-example-secret",
        ),
        (
            'DB_SECRET: str = "database-secret-value"\n',
            "DB_SECRET",
            "",
            "database-secret-value",
        ),
    ],
)
def test_finds_literal_secrets_and_redacts_values(
    tmp_path, source, expected_name, expected_function, secret
):
    source_file = tmp_path / "module.py"
    source_file.write_text(source, encoding="utf-8")

    bugs = scan_static(str(tmp_path))

    assert len(bugs) == 1
    bug = bugs[0]
    assert bug.category == "HardcodedSecret"
    assert bug.severity == "high"
    assert bug.file == "module.py"
    assert bug.function == expected_function
    assert bug.test_id == ""
    assert bug.status == "detected"
    assert bug.root_cause == (
        f"Hardcoded secret in {expected_name}. Move it to an environment "
        "variable (os.environ[...]) and rotate the key."
    )
    assert f"{secret[:4]}..." in bug.message
    assert secret not in json.dumps(bug.to_dict())


@pytest.mark.parametrize(
    ("relative_path", "source"),
    [
        ("module.py", 'username = "ordinary long value"\n'),
        ("module.py", 'password = ""\n'),
        ("module.py", 'token = os.environ["T"]\n'),
        ("module.py", 'secret = "changeme"\n'),
        ("tests/test_key.py", 'API_KEY = "test-only-example-value"\n'),
        (".venv/lib/key.py", 'API_KEY = "virtual-environment-value"\n'),
    ],
)
def test_ignores_non_secrets_and_excluded_paths(tmp_path, relative_path, source):
    source_file = tmp_path / relative_path
    source_file.parent.mkdir(parents=True, exist_ok=True)
    source_file.write_text(source, encoding="utf-8")

    assert scan_static(str(tmp_path)) == []


def test_demo_shop_app_has_one_hardcoded_secret():
    project_dir = Path(__file__).parent.parent / "demo" / "shop_app"
    bugs = scan_static(project_dir)

    assert len(bugs) == 1
    assert bugs[0].category == "HardcodedSecret"
    assert bugs[0].file == "shop/config.py"
