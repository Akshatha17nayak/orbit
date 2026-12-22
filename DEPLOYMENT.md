# SecureFix deployment and pilot guide

## Local demo on macOS

Double-click **Start SecureFix.command** in the repository or use Terminal.

```bash
cd /Users/akshathanayak/Securefix/orbit
.venv/bin/python -m scripts.github_demo --local --open
```

On a fresh clone first run `python3 -m venv .venv` and
`.venv/bin/python -m pip install -r requirements.txt`. Keep Terminal open.
Use the temporary credentials printed there at http://127.0.0.1:8765/login.
Stop with Ctrl+C. Each demo creates a disposable database. The default demo
runs a real failing test, applies a deterministic proposal to a copy and
retests. Add `--mode ai` for a provider-backed run with your local.env settings.
No GitHub writes occur with --local. The GitHub demo in README uses an empty
test repository and makes real changes. Never use it on a business repository.

Without Docker only run trusted code. The reduced environment strips scanner
credentials but tests run as your user and can access your files and network.
Keep local servers on loopback. Production disables reduced isolation and
password login. Do not set production secrets in the demo environment.

## Topology and deployment

This release is a staging candidate for trusted Python/pytest repositories.
The web service, a PostgreSQL database and a separate Linux worker are required.
The Render Blueprint covers the web service only. Configure a paid plan that
supports pre-deploy commands. The worker needs a dedicated host with a local
Docker daemon and a shared connection to the database. Do not expose a Docker
socket to web requests or test containers. Treat Docker group membership as
host administrator access. Limit host egress and disk usage, rotate credentials,
and use separate infrastructure per trust boundary. Hostile repository support
requires a stronger boundary such as ephemeral isolated VMs.

1. Review changes and push to a private branch. Run CI. Set up managed PostgreSQL
   with backups, encrypted connections and access restricted to the web and
   worker networks. Use a staging database first. Take a snapshot before upgrading.
2. Register a GitHub OAuth App for login with callback
   `https://YOUR-DOMAIN/auth/callback`. Register a separate GitHub App for
   repository access. Grant Contents and Pull requests read/write and Metadata
   read. Install on selected repositories only. Keep the App key private.
   Protect each target branch with required independent reviews and CI checks.
   Restrict writes to securefix/* to the publishing App. Never allow automatic
   merge or protected-branch bypass for the App.
3. Deploy render.yaml as a Blueprint using the environment table below. Use
   the final public domain for SECUREFIX_ORIGIN. The health endpoint is
   /health. Check /ready through the configured domain for database and login
   configuration. On other hosts use Python 3.13 and Git, then run the commands
   below. Supply secrets via the platform secret manager. Do not commit them.
4. Provision users from a secure administrative shell with production settings.
   Repeat for each member with lead, senior or junior. The command prints the
   project ID and does not reset data. Set matching project variables on both
   hosts. Restart after configuration changes. Identity mappings use numeric
   IDs from GitHub, never unverified email claims. Remove a mapping to revoke
   access. CLI ingest is report-only in production. The provisioning command
   intentionally does not issue a usable upload token.
5. On a dedicated Linux host check out the same reviewed version into
   /opt/securefix, install Git, Docker and the production requirements in .venv.
   Build the sandbox and start the worker. Use deploy/securefix-worker.service
   as a systemd template with a restricted service user and root-owned mode
   0600 /etc/securefix-worker.env. Run a single worker initially. For project
   dependencies build an audited image ahead of time. The supplied image has
   only Python and pytest. Repositories requiring symlinks, writable source
   directories, network access or custom services are unsupported.
6. Sign in as a lead, open the project and check the connection. Click Run scan.
   Monitor worker activity. A successful read check does not prove write access.
   For optional automatic scans register a repository push webhook with JSON at
   /hooks/github/PROJECT_ID and configure a unique matching webhook secret.
   Only pushes to the configured branch trigger a scan. Requests coalesce while
   a scan is active. Rescan if a newer revision arrived mid-run.

```bash
python -m pip install -r requirements-production.txt
python -m alembic upgrade head
python -m scripts.provision "Example Co" "Cart" lead@example.org --role lead
python -m uvicorn server.main:app --host 0.0.0.0 --port 8000 --no-access-log
```

Worker commands on the dedicated host:

```bash
docker build -t securefix-sandbox -f engine/Dockerfile.sandbox engine
.venv/bin/python -m server.worker
```

| Variable | Scope and meaning |
|---|---|
| SECUREFIX_ENV | Both hosts, production |
| DATABASE_URL | Both, postgresql:// with TLS verification and restricted roles |
| SECUREFIX_ORIGIN | Both, canonical HTTPS origin without a path |
| SESSION_SECRET | Both, independently generated random strings of 48+ bytes. Web replicas must agree |
| GITHUB_CLIENT_ID, GITHUB_CLIENT_SECRET | Web, OAuth App credentials |
| SECUREFIX_IDENTITIES | Web, JSON such as `{"123456":"lead@example.org"}` using the actual numeric GitHub ID |
| GITHUB_APP_ID, GITHUB_APP_PRIVATE_KEY | Both, repository App ID and PEM with literal or escaped newlines |
| SECUREFIX_GITHUB_1, GITHUB_INSTALLATION_1 | Both, OWNER/REPO:main and installation ID. Replace 1 with project ID |
| GITHUB_WEBHOOK_SECRET_1 | Web, optional high-entropy push secret per project |
| LLM_API_KEY, LLM_PROVIDER, LLM_MODEL | Optional worker settings. Opt in with SECUREFIX_AI_MODE=fallback and configure an approved provider and model. Confirm permission to transmit source snippets |
| LLM_BASE_URL | Optional worker HTTPS endpoint for a compatible provider |
| SECUREFIX_CALL_LIMIT | Worker and CLI, default 3 calls per scan, up to ten findings considered |
| INPUT_USD_PER_MILLION, OUTPUT_USD_PER_MILLION | Worker, optional per-million token rates for estimates. Missing provider usage is counted as zero |

## Review policy and operations

Sensitive filenames and large file sets skip generation. A large proposal
identified after generation is withheld. Size is a heuristic, not proof of
simplicity. High severity, hard edits and confidence under 0.60 require a
human. Medium severity, medium complexity or confidence below 0.90 require
approval. Remaining verified fixes can open PRs. Final review occurs on GitHub.
Only trusted worker scans can originate production publications. Rejection
cannot retract a branch or PR already sent to GitHub. Close it there.
Duplicate matching PRs, including closed ones, are linked. Rescan a changed
base. Reject incomplete verification and review unexpected test skips.

Monitor /health, /ready, worker logs, queue age, failed tasks, GitHub limits,
provider spend, database storage and backup freshness. No external alert
destination is configured. Notifications appear in Workspace. Crashed jobs
are reclaimable after ten minutes, up to three attempts. For terminal failures
check worker logs, correct the configuration and rescan or retry publication.
If pausing, stop the workers, disable webhooks and revoke App access when
needed. Review queued tasks before restarting. Avoid logging OAuth query
strings at the reverse proxy. Set request limits and rate limits at ingress.

## Pilot acceptance and rollback

- Run CI with PostgreSQL and Docker. Confirm Docker-only network and timeout
  tests actually ran. Verify worker operation on the same host as Docker.
- Use a disposable private repository and staging App installation. Verify
  sign-in, cross-company denial and revoked identities. Test the dashboard
  scan, inspect the exact branch diff and require independent CI and review.
- Exercise approval, rejection, manual routing, secret filtering, changed base,
  duplicate deliveries, expired credentials and worker restarts. Measure false
  positives, missed regressions, latency and costs on representative projects.
- Confirm alerts, backup restoration and incident ownership with the team.
  Stop deployment on unexpected writes or sensitive data exposure.
- For rollback stop web and worker writes, restore the pre-upgrade database
  snapshot to a separate instance, verify counts, deploy the matching prior
  release and redirect traffic. GitHub branches and PRs require separate review.

References: [GitHub App installation tokens](https://docs.github.com/en/apps/creating-github-apps/authenticating-with-a-github-app/generating-an-installation-access-token-for-a-github-app),
[OAuth login](https://docs.github.com/en/apps/oauth-apps/building-oauth-apps/authorizing-oauth-apps),
[Render Blueprint](https://render.com/docs/blueprint-spec).

### Optional browser verification

See the frontend repair section of CI.md for the opt-in browser image, marker,
review policy and local test example. Keep SECUREFIX_FRONTEND_<project-id>
unset until the dedicated image has passed the staging checks.
