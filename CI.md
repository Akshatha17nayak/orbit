# SecureFix CI and Playwright

## Run locally

Use the repository root and your existing virtual environment. Install Playwright
only in browser test environments. On macOS the tests use an installed Chrome
when available. Otherwise install Chromium with the second command.

```bash
.venv/bin/python -m pip install -r requirements-browser.txt
.venv/bin/python -m playwright install chromium
npm ci --prefix browser_tests/react-tools --ignore-scripts --no-audit --no-fund
.venv/bin/python -m pytest -q browser_tests --junitxml=playwright.xml
.venv/bin/python -m scripts.github_demo --local --junit playwright.xml --open
```

Sign in with the temporary credentials in Terminal. Open **Cart demo → Recent scans**
or **Workspace → Scans** and select the CI run. The dashboard imports your XML
alongside the sample cart repair. No persistent database, model key or Docker
installation is needed for trusted local tests. The browser checks launch a
temporary server on an unused port and a fresh profile with synthetic data.

## Monitor an existing workflow

After committing and publishing this code to your own GitHub repository, pin
the action to its reviewed commit SHA. For a checkout containing the integration
you can use the relative path shown below. Run after the existing test step.
This example uses the Playwright Test JUnit reporter in a Node project.

```yaml
- name: Browser tests
  run: npx playwright test --reporter=junit
  env:
    PLAYWRIGHT_JUNIT_OUTPUT_FILE: results.xml
- name: SecureFix
  if: always()
  uses: ./integrations/github
  with:
    test-report: results.xml
    gate: fail
```

For external repos replace the relative action path with
`OWNER/REPO/integrations/github@REVIEWED_COMMIT_SHA`. Python 3.10+ and Bash
are required on the runner. The collector also accepts pytest JUnit XML.
It parses reports up to 16 MB, sends no failure bodies or traces, and includes
suite names and test names. Keep sensitive data out of these identifiers.
The dashboard groups repeated parameter cases, caps details at 500 groups
and retains full result counts. Each upload creates a separate scan.

Without a token the action writes only a GitHub job summary. To connect the
dashboard, run `python -m scripts.issue_ci_token PROJECT_ID` on the trusted
server using its database settings. Rotation invalidates the previous project
upload credential. Store the token in the Actions secret SECUREFIX_PROJECT_TOKEN
and the HTTPS origin in variable SECUREFIX_SERVER. The included workflow only
supplies the token on pushes to the default branch. Never supply credentials
to untrusted code. Use an isolated trusted reporting job for external contributions.

The gate returns 1 on failed tests or 2 on invalid, empty or entirely skipped
reports and upload errors. Use gate: observe to report test failures without
adding a second failure. Preserve the original test step's failure. Configure
the browser job as a required check before deploying. This action does not
deploy, rerun tests or create patches. Server-side worker scans use the
configured branch, triggered separately by the dashboard or push webhook.
Browser failures are monitoring evidence, not proof of a Python repair.

## Optional AI

```bash
.venv/bin/python -m cli.main scan demo/shop_app --no-upload
.venv/bin/python -m cli.main scan demo/shop_app --no-upload --ai-fallback
```

The default runs deterministic last-element and standard-library import rules
on applicable Python failures. Both require an independent test rerun and
review. Unknown failures remain visible. Sensitive paths and high-severity
failures are reserved for humans. The optional fallback shares a default
three-call budget per scan, including retries. Set SECUREFIX_CALL_LIMIT to
change it. Worker AI requires SECUREFIX_AI_MODE=fallback and LLM_API_KEY.
The --no-verify option is detection-only. No model is used for CI collection,
gating, verification, or rendering. Model-assisted findings may include a
model-generated explanation from the original proposal.

## Frontend repair preview

Run the built-in browser example with Chrome on macOS or installed Playwright Chromium.
Use the existing Python environment after installing requirements-browser.txt.
The React regression fixture additionally needs the locked npm dependencies above.

```bash
.venv/bin/python -m scripts.github_demo --local --browser --open
.venv/bin/python -m cli.main scan examples/browser_cart --frontend --no-upload
```

The example deliberately fails on the original code. The scanner edits a
disposable copy only. The CLI writes a reviewable fix.md in the project.
For a project of your own, use pytest with Python Playwright to exercise the
actual local source. Mark each relevant test with one source property.

```python
def test_cart(record_property):
    record_property("securefix_source", "src/cart.js")
    # Exercise the application and assert visible behaviour with Playwright.
```

See examples/browser_cart/tests/test_browser_cart.py for a complete test.
Use --frontend only for trusted local projects. This runs the whole pytest
suite and skips node_modules when copying. Install or bundle build tooling
outside the checkout, or provide a prebuilt test image. A standalone Node
Playwright XML file supports monitoring only. The marker is a developer
assertion linking a file with a test. It does not prove browser execution.

JS001 covers a small list of incorrectly cased document methods including
getElementByID. JSX001 handles six incorrectly cased event attributes on
lowercase JSX elements such as onclick on button. The rules only apply to a
single unambiguous candidate in a UTF-8 file under src/ ending in .js or .jsx,
up to 256000 bytes, with LF endings and a trailing newline. TypeScript, custom
component props, protected paths and ambiguous edits stay manual. No model
is used for these rules, including when AI fallback is enabled.

A verified browser patch must pass the complete suite twice on fresh copies
with identical diffs, unchanged test files, no skipped cases and no missing
tests. Every such patch needs reviewer approval. The local demo cannot open
a frontend PR. In production set SECUREFIX_FRONTEND_1=1 for the project on
the web and worker hosts, replacing 1 with the project ID. Keep the Python
image and build the additional browser image on the dedicated Docker worker:

```bash
docker build -t securefix-browser -f engine/Dockerfile.browser engine
```

The additional image supplies Chromium, Python Playwright and pytest. It has
no project-specific dependencies. The worker runs it offline with a read-only
checkout and a writable test results file. Validate the image and permissions
on a staging host before enabling publication. Requiring CI on the eventual
PR remains necessary.
