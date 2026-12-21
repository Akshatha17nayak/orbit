# SecureFix

SecureFix is a Python command-line tool that scans projects for failing pytest cases and hardcoded secrets. It asks a configured language model for small fixes, applies proposals only to a temporary copy, and re-runs tests to check them. It sends a redacted JSON report to a dashboard where a human can review, assign, and approve or reject findings.

## Architecture

The diagram shows the two main zones: local analysis and human review. Project files are copied before tests or proposed fixes run; the dashboard receives reports and does not send changes back to the project.

```mermaid
flowchart LR
    Project["Python project"] --> CLI["SecureFix CLI"]
    CLI --> Copy["Temporary project copy"]
    Copy --> Tests["Sandboxed pytest"]
    Copy --> Rules["AST secret scan"]
    Tests --> Fixer["LLM proposal<br/>redacted prompt"]
    Rules --> Report["JSON report"]
    Fixer --> Verify["Apply to copy<br/>and re-run tests"]
    Verify --> Report
    Report -->|HTTPS/HTTP POST| Dashboard["Review dashboard"]
    Dashboard --> Human["Lead / senior review"]
```

## Prerequisites

- Python 3.11 or newer and `pip`
- Git
- A browser for the dashboard
- Docker is optional. Without the `securefix-sandbox` image, tests run locally in reduced isolation.
- A provider API key is needed for live LLM fixes. The default provider is Gemini; configure `LLM_API_KEY` in your environment or in an untracked `local.env` file. Never commit real credentials.

## Setup

Clone the team's repository, replacing the URL and folder placeholders with the team's actual fork details. Then create and activate a virtual environment and install dependencies from the repository root.

```text
git clone <TEAM_REPOSITORY_URL>
cd <REPOSITORY_DIRECTORY>
```

**Windows PowerShell**

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

**macOS / Linux**

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

For Docker isolation, build the test image once:

```text
docker build -t securefix-sandbox -f engine/Dockerfile.sandbox engine
```

If Docker is unavailable, SecureFix prints a warning and uses reduced isolation.

## Start the dashboard

In Terminal 1, from the repository root:

```text
python -m server.seed
python -m uvicorn server.main:app --reload --host 127.0.0.1 --port 8000
```

Seeding resets the local database and prints a project token once. Keep that token for the CLI login step. Open <http://127.0.0.1:8000/login> and sign in with one of these local demo accounts (password for each is `demo123`):

| Email | Role |
| --- | --- |
| `lead@demo.com` | Lead |
| `senior@demo.com` | Senior |
| `junior@demo.com` | Junior |

The lead and senior can assign and approve/reject findings. A junior sees only findings assigned to them and cannot approve or reject.

## Configure and run the CLI

In Terminal 2, from the repository root, save the project token printed by the seed command:

```text
python -m cli.main login --server http://127.0.0.1:8000 --token "<PROJECT_TOKEN>"
```

The CLI stores this configuration in `~/.ourtool.json` (mode `0600` where supported).

For a live scan, configure the LLM key without putting it in source control. For example, in PowerShell:

```powershell
$env:LLM_API_KEY = "<YOUR_PROVIDER_KEY>"
$env:LLM_PROVIDER = "gemini"
$env:LLM_MODEL = "gemini-2.5-flash"
```

Or in macOS/Linux:

```bash
export LLM_API_KEY="<YOUR_PROVIDER_KEY>"
export LLM_PROVIDER="gemini"
export LLM_MODEL="gemini-2.5-flash"
```

Then run a scan and upload the report:

```text
python -m cli.main scan demo/shop_app
```

The CLI writes `demo/shop_app/fix.md`, displays progress and a status/isolation summary, and uploads the report to `/api/ingest`. Options:

```text
python -m cli.main scan demo/shop_app --no-upload
python -m cli.main scan demo/shop_app --metadata-only
python -m cli.main scan demo/shop_app --no-verify
python -m cli.main --version
```

`--no-upload` keeps the report local; `--metadata-only` blanks diffs and before/after evidence in the uploaded JSON; `--no-verify` skips re-running tests after a proposed fix. A scan that asks the LLM for fixes needs a configured key or a matching replay-cache entry.

## Run the tests

From the repository root, run the engine, dashboard, and CLI tests:

```text
python -m pytest -q tests cli/test_main.py
```

Run the demo app's baseline tests separately:

```text
cd demo/shop_app
python -m pytest -q --tb=short
```

The demo is deliberately seeded with six bugs, so its baseline is **6 failing and 5 passing tests**. Those failures are expected for the demo and should not be treated as a passing test suite.

## Reset the demo

Stop the dashboard first. The reset restores `demo/shop_app/` from `demo/pristine/shop_app/`, deletes `server/securefix.db`, and seeds a fresh database and project token. It is destructive to local demo state; inspect the plan first if needed:

```text
python scripts/reset_demo.py --dry-run
python scripts/reset_demo.py --yes
```

Save the new token printed by the script and use it for the next CLI login.

## Limitations

- The scope is intentionally small; this is a hackathon prototype, not a general repair system.
- A hosted LLM sees redacted project files and test context when live fixes are requested.
- Regex-based redaction is brittle and cannot guarantee that all sensitive data is removed.
- A test-verified patch is not necessarily correct; a human must inspect the change.
- An AI can game or overfit tests, so passing the available tests is not proof of correctness.
- The demo app uses only the Python standard library, unlike many real projects with third-party dependencies.
- Only Python projects are supported.
- Docker improves isolation but is not a perfect sandbox; reduced isolation is used when Docker is unavailable.
