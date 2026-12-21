# SecureFix report contract

This document defines the version 1 report accepted by `POST /api/ingest`. The report is sent as JSON with `Authorization: Bearer <project_token>`. A report belongs to the project identified by that token. The request body limit is 2 MiB.

## 6.1 Version 1 report payload

The top-level object contains:

| Field | Type | Requirement |
|---|---|---|
| `schema_version` | integer | Required; must equal `1` |
| `scan_id` | UUID string | Required; unique across scans |
| `started_at` | ISO 8601 datetime | Required |
| `duration_s` | number | Required; zero or greater |
| `isolation` | string | Required |
| `tool_version` | string | Required |
| `summary` | object | Required; retained as JSON |
| `bugs` | array of bug objects | Required; may be empty |

Each bug object contains:

| Field | Type | Requirement |
|---|---|---|
| `id` | UUID string | Required; unique bug identifier |
| `category` | string | Required |
| `severity` | string | Required; `low`, `medium`, or `high` |
| `file` | string | Required |
| `line` | integer or null | Optional; defaults to null |
| `function` | string | Optional; defaults to empty string |
| `test_id` | string | Optional; defaults to empty string |
| `status` | string | Required; `detected`, `reproduced`, `fix_generated`, `test_verified`, or `fix_failed` |
| `root_cause` | string | Optional; defaults to empty string |
| `design_note` | string | Optional; defaults to empty string |
| `evidence_before` | string | Optional; defaults to empty string |
| `evidence_after` | string | Optional; defaults to empty string |
| `diff` | string | Optional; defaults to empty string |
| `verify_reason` | string | Optional; defaults to empty string |
| `attempts` | integer | Optional; defaults to zero |
| `llm_confidence` | number or null | Optional; defaults to null |

Unknown fields are ignored for forward compatibility. Invalid JSON or invalid field types return HTTP 422. A repeated `scan_id` returns HTTP 409. A successful ingest returns `{"scan_id":"...","bugs":N}`. New bugs start with decision `none` and no assignee.

`docs/sample_report.json` is the canonical example payload for this contract.
