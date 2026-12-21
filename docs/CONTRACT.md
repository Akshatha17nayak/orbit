# Engine contract

This document records the current D1-D6 interfaces used by the engine. Tests and
callers should treat these shapes and behaviors as the compatibility contract.

## Sandbox runner (D1)

`engine.sandbox.RunResult` has these fields:

- `exit_code: int`
- `stdout: str`
- `stderr: str`
- `junit_path: str | None`
- `timed_out: bool`
- `isolation: str` (`"docker"` or `"reduced"`)

`docker_available() -> bool` reports whether Docker is reachable and the
`securefix-sandbox` image exists. `run_tests(project_dir, timeout=60) ->
RunResult` runs pytest and writes `.junit.xml` in the supplied directory when
pytest produces a report. Docker mode disables networking and applies read-only
container root, resource limits, dropped capabilities, and `no-new-privileges`.
Without Docker, it prints a warning and runs in explicitly reduced isolation.

Callers should pass a temporary project copy to `run_tests`; the runner mounts
the supplied directory into the container.

## Bug model and JUnit parser (D2)

`engine.models.Bug` is a dataclass with the following fields and defaults:

- `id: str` — generated UUID
- `category: str` — `"TestFailure"`
- `severity: str` — `"medium"`
- `file: str` — `""`
- `line: int` — `0`
- `function: str` — `""`
- `test_id: str` — `""`
- `message: str` — `""`
- `trace: str` — `""`
- `related_files: list[str]` — empty list
- `status: str` — `"reproduced"`
- `root_cause: str` — `""`
- `design_note: str` — `""`
- `evidence_before: str` — `""`
- `evidence_after: str` — `""`
- `diff: str` — `""`
- `verify_reason: str` — `""`
- `attempts: int` — `0`
- `llm_confidence: float` — `0.0`

`Bug.to_dict()` returns a dictionary containing all fields.
`parse_junit(xml_path, project_dir) -> list[Bug]` extracts failures and errors
from pytest JUnit XML. Each result includes the exception category, mapped
severity, selected source location, test ID, traceback, and related project
files detected from traceback frames and imports in the test module. Passing
testcases produce no `Bug`.

## LLM adapter and fixer (D3)

`engine.llm.complete(system, user) -> str` sends an OpenAI-compatible chat
completion request at temperature zero. It reads `LLM_API_KEY`, with optional
`LLM_PROVIDER`, `LLM_MODEL`, and `LLM_BASE_URL`; `local.env` and `.env` are
loaded at import. `LLM_CACHE=off` skips cache reads. Otherwise replies are
replayed from `.llm_cache/<sha256>.txt`; fresh replies are written there.
The built-in provider URLs are selected by `LLM_PROVIDER=gemini|openrouter|groq`.
Gemini defaults to `gemini-2.5-flash`; OpenRouter and Groq require `LLM_MODEL`.
Set `LLM_BASE_URL` to override a provider URL or use another OpenAI-compatible
endpoint; custom endpoints also require `LLM_MODEL`.

`engine.fixer.propose_fix(bug, project_dir, extra_hint="") -> FixProposal`
returns:

- `root_cause: str`
- `severity: str` (`"low"`, `"medium"`, or `"high"`)
- `confidence: float` clamped to 0–1
- `edits: list[dict]`, each with string `file`, `old`, and `new` keys
- `design_note: str`

Edits must name an allowed related file and may not target `tests/`. Empty edits,
malformed responses, missing root cause, and disallowed file paths raise
`FixError`. A response is retried once when its JSON or schema is invalid.
Proposals are not applied by D3.

Prompt construction includes the bug details, traceback, existing failing test
when found, and existing allowed related files. Text is passed through
`engine.redact.redact` when that module is available. Until then, the unredacted
fallback emits a runtime warning; callers should not send sensitive project
content to an external provider while redaction is unavailable.

## Patch applier (D4)

`engine.patcher.apply_edits(project_dir, edits) -> list[str]` applies exact
search/replace edits to existing UTF-8 project files. Each edit must contain a
relative `file`, `old`, and `new` string. The old text must match exactly once.
Absolute paths, traversal, paths resolving outside the project root, `tests/`,
`.github/`, and test configuration files are rejected with `PatchError`.

All edits are validated and staged before writes begin. Writes use same-directory
temporary files and replacements; if a replacement fails, already replaced
files are restored from staged backups. CRLF files are matched with normalized
line endings and retain CRLF after the edit. The function returns changed
relative paths in edit order. `make_diff(before_dir, after_dir, changed) -> str`
returns a unified diff for those paths.

## Verifier (D5)

`engine.verifier.VerifyResult` contains `verified: bool`, `reason: str`,
`after_log: str`, and `diff: str`. `verify_fix(original_dir, bug, proposal,
baseline_failed) -> VerifyResult` copies the project to a disposable temporary
directory, excluding VCS, virtual-environment, bytecode, JUnit, and LLM-cache
files. It hashes `tests/` and root test configuration files before and after
applying the proposal; any change rejects verification.

The verifier runs tests through `engine.sandbox.run_tests` on the temporary
copy and parses its JUnit report. A fix is verified only when the target test
was collected and passed, and no failing test exists outside
`baseline_failed | {bug.test_id}`. Results include the unified diff and last 40
stdout lines when available. The temporary copy is removed on every return or
exception path.

## Scan pipeline (D6)

`engine.pipeline.scan_project(project_dir, use_llm=True, verify=True) -> dict`
returns a version 1 report with this shape:

- `schema_version: 1`
- `scan`: `id`, `started_at`, `duration_s`, `isolation`, and `tool_version`
- `bugs`: serialized `Bug` records, including runtime and static findings
- `summary`: `total`, `test_verified`, `fix_failed`, `detected`, `reproduced`,
  and `fix_generated` counts

The original project is copied to a temporary directory before the baseline
test run and static scan. Runtime failures receive redacted `evidence_before`
when the redactor is available. If `engine.static_rules` is not installed,
static findings are omitted with a warning. With `use_llm=True`, reproduced
failures may receive a fix proposal. With `verify=True`, proposals go through
the verifier and one retry is allowed after a failed verification. With
`verify=False`, proposals remain `fix_generated` and are not verified. Progress
is written to stderr; the CLI writes the JSON report to stdout.
