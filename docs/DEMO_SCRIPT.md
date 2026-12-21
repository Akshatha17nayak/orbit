# SecureFix: five-minute demo

## Slide outline

1. **Problem and pitch:** AI-generated patches need evidence before they are trusted.
2. **Architecture:** local scan/copy/test/verify flow on one side; report-only dashboard on the other.
3. **Verification flow:** reproduce, propose, apply to a copy, and re-run the failing test.
4. **This run's results:** actual findings, proposals, verification outcomes, and manual review notes.
5. **Limitations and roadmap:** the small Python scope, hosted-model/redaction risks, and stronger isolation/integration next.

## Before the timer

From the repository root, start the seeded dashboard in Terminal 1:

```text
python -m server.seed
python -m uvicorn server.main:app --reload --host 127.0.0.1 --port 8000
```

Copy the one-time project token printed by `server.seed`. In Terminal 2, configure the CLI and the provider key, then log in:

**Windows PowerShell**

```powershell
$env:LLM_API_KEY = "<YOUR_PROVIDER_KEY>"
```

**macOS / Linux**

```bash
export LLM_API_KEY="<YOUR_PROVIDER_KEY>"
```

Then log in:

```text
python -m cli.main login --server http://127.0.0.1:8000 --token "<PROJECT_TOKEN>"
```

Keep the dashboard open at <http://127.0.0.1:8000/login>; use `lead@demo.com` / `demo123` for the lead view.

## 0:00–0:40 — Problem and pitch

**Show:** Slide 1, problem and pitch.

**Say:** “AI can suggest a patch quickly, but a suggestion is not proof. SecureFix checks whether a failure reproduces, applies a proposed fix only to a copy, and reports what happened so a person can review it.”

## 0:40–1:20 — Architecture

**Show:** Slide 2, local analysis and dashboard zones.

**Say:** “The CLI copies the project before running tests and proposed changes. It sends a report to the dashboard for review; the dashboard does not modify the source project.”

## 1:20–2:30 — Run the demo

**Show:** Terminal 2. From the repository root, run the baseline tests:

```text
cd demo/shop_app
python -m pytest -q --tb=short
```

**Say:** “This small sample has six deliberately seeded failing cases and five passing cases. The failures are test fixtures for the demo, not a claim about a real codebase.”

Return to the repository root and run the scan:

```text
cd ..\..
python -m cli.main scan demo/shop_app
```

**Say:** “SecureFix runs pytest on a copy, detects the static secret finding, asks the configured model for proposals, and checks proposed fixes by re-running the tests. The CLI shows the isolation mode and each finding’s status.”

## 2:30–4:00 — Human review

**Show:** The dashboard at <http://127.0.0.1:8000/login>. Open the seeded Shop App project, inspect a bug’s before/after evidence and diff, and show its verification status. If the run contains the shipping finding, assign it to the junior and then sign in as `junior@demo.com` / `demo123` to show assigned-only visibility.

**Say:** “The report exposes the failure, proposed change, and verification result. A lead or senior reviews the diff before approving or rejecting it. A bug without a safe verified fix stays a human decision.”

Only claim that a test passed if the dashboard shows `test_verified` and you have reviewed the diff. If a patch failed verification, show the `fix_failed` status instead of presenting it as fixed.

## 4:00–4:30 — Results

**Show:** A results slide populated from this run.

**Say:** “For this run, the LLM produced **N** patches; **M** did not pass verification. We also reviewed any test-verified diffs for changes that could pass the tests but still be wrong.”

Replace **N** and **M** with the actual run counts. Do not invent counts; note that wrong-but-verified is a manual review result.

## 4:30–5:00 — Limitations and next steps

**Show:** Slide 5, limitations and roadmap.

**Say:** “This is a small Python-only demo. A hosted model sees redacted files, and regex redaction is brittle. Test-verified does not mean correct, and tests can be gamed. Next steps are a stronger sandbox, more languages, and carefully scoped integrations.”
