# Demo notes

## Architecture and trust boundary

- The original project directory is the source zone. `scan_project()` copies it
  to a disposable working directory; baseline tests, static checks, proposals,
  and report generation operate on that copy.
- Verification creates another temporary copy, hashes `tests/` and test
  configuration files before and after applying a proposal, then runs the
  tests and removes the copy. The reported diff is evidence of the candidate
  change; the pipeline does not patch the original project.
- Docker mode disables networking and constrains the container. Its root
  filesystem is read-only, but `/work` is a writable mount of the disposable
  copy. When Docker is unavailable, the explicitly reduced mode runs pytest
  directly on the host. That fallback is not a security boundary and should
  not be used for untrusted projects.

## Interpreting `test_verified`

`test_verified` means the target test was collected and passed in the
verification run, with no newly failing tests outside the known baseline
failures and the target. It is not a proof that the defect is fixed in every
case, that the project is bug-free, or that untested behavior has no
regressions. Results depend on the quality and coverage of the available tests.

## Current limitations and demo guardrails

- Docker is available and the network-isolation test passes. The full suite
  now runs without the reduced-isolation fallback.
- `engine.redact` and `engine.static_rules` are present. Redaction is
  regex-based and can miss formats it does not recognize; review before
  sending sensitive project data to a hosted model.
- The replay-cache check used a mocked provider and made no network calls.
  There is currently no `LLM_API_KEY`, `local.env`, or `.llm_cache` in this
  workspace, so the provider-backed demo runs have not been performed.
  `engine.llm` requires `LLM_API_KEY`; `LLM_PROVIDER` defaults to `gemini`,
  `LLM_BASE_URL` can override its provider endpoint, and `LLM_MODEL` defaults
  to `gemini-2.5-flash` for Gemini. `LLM_CACHE=off` skips cache reads; the
  adapter still writes replies after a provider call.
- Root pytest discovery is restricted to `tests/`; the `demo/` directories are
  independent sample projects with their own deliberately failing tests.
- Post-merge suite result with Docker: 99 passed, no skips. Starlette emits
  one `httpx` deprecation warning from `TestClient`.

## What was verified

- The sandbox runner's passing, failing, timeout, and Docker network-isolation
  tests passed with Docker.
- Parser, mocked fixer validation, patcher, verifier, RBAC, and the isolated
  ingest `TestClient` cases passed in the full suite. The ingest tests use an
  isolated test database, not `server/securefix.db`.
- A no-LLM scan of `demo/shop_app/` ran with Docker and reported six reproduced
  test failures and one static finding. It generated no proposals and
  performed no verification.
- No live LLM repair or replay-cache run was recorded: no provider key or
  replay cache was configured. No live upload to the seeded server was run.

## Demo run log

The CLI and `demo/shop_app/` are now present. Provider-backed run results below
remain blank until they are actually run; expected outcomes are not recorded
results.

### Offline validation — no LLM, no upload

- Isolation mode: Docker.
- Observed report summary: 7 total; 6 reproduced test failures and 1 detected
  static finding (`shop/config.py`).
- No proposals or verification outcomes were produced.

### Run A — `--no-verify --no-upload`

- Not run: no provider key or replay cache; no patch statuses to report.

### Run B — `--no-upload`

- Not run: no provider key or replay cache; no verification or manual review
  outcomes to report.

## Judge Q&A

- **What is the two-zone boundary?** The original project is kept separate
  from a disposable scan copy; proposed changes are applied and tested on a
  second disposable verification copy. Neither process applies a patch to the
  original project.
- **What does `test_verified` mean?** The target test was collected and passed,
  and no new failing tests appeared outside the recorded baseline and target.
  It does not prove the project is bug-free or cover untested behaviors.
- **What hardening is used in Docker mode?** `--network none`, `--read-only`,
  `/tmp` tmpfs capped at 64 MiB, 512 MiB memory and swap limits, one CPU,
  128 PIDs, all capabilities dropped, and `no-new-privileges`. `/work` is
  deliberately writable but contains only the disposable copy.
- **What does the verifier check?** Condition A: the target test must be
  collected and pass. Condition B: no new failed tests outside
  `baseline_failed | {bug.test_id}`. It also SHA-256 hashes `tests/` and the
  root test configuration files before and after applying the proposal.
- **What happens when a patch fails?** Edits require a single exact match and
  pass path/test/config blocklists before any write. Files are staged before
  replacement; if a replacement fails, already replaced files are restored
  when possible, and incomplete rollback is surfaced. Failed verification gets
  one retry, then is reported as `fix_failed`.
- **What if Docker is unavailable?** The runner uses reduced isolation on the
  host. That mode is not safe for untrusted tests and must be called out in the
  demo.

## Demo backup and final guardrail

After a provider-backed full scan succeeds, record a local screen capture as a
backup. Keep the capture free of credentials and review the redaction behavior
before sending sensitive project data to a hosted model.

Before submitting the team's fork URL through the organizers' form, rerun
`python -m pytest -v`, inspect the last five commits, and repeat the token
prefix plus `.env`/`.db` tracking checks.

## Submission

The root README describes a feature-branch pull request targeting the team's
fork, not the organizers' repository. Final submission is through the
organizers' form, which asks for the team's fork URL along with the other
required materials.
