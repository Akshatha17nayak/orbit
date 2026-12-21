# SecureFix report contract

`POST /api/ingest` accepts the flat version 1 upload payload produced by `cli._ingest_payload`. The engine pipeline produces nested scan metadata; the CLI converts that metadata to these top-level API fields. Requests use `Authorization: Bearer <project_token>` and are limited to 2 MiB.

## 6.1 Version 1 API payload

The required top-level fields are:

| Field | Type | Requirement |
|---|---|---|
| `schema_version` | integer | Must equal `1` |
| `scan_id` | UUID string | Unique scan identifier |
| `started_at` | ISO 8601 datetime | Scan start time |
| `duration_s` | number | Zero or greater |
| `isolation` | string | Engine isolation mode |
| `tool_version` | string | Engine version |
| `summary` | object | Scan summary retained as JSON |
| `bugs` | array | May be empty |

Each bug requires `id` (UUID string), `category` (string), `severity` (`low`, `medium`, or `high`), `file` (string), and `status` (`detected`, `reproduced`, `fix_generated`, `test_verified`, or `fix_failed`). Optional fields are `line` (integer or null), `function`, `test_id`, `root_cause`, `design_note`, `evidence_before`, `evidence_after`, `diff`, `verify_reason`, `attempts` (integer, defaults to `0`), and `llm_confidence` (number or null). Missing optional strings default to empty strings.

The engine bug model also emits `message`, `trace`, and `related_files`. These fields are ignored by the server because they are outside the dashboard storage contract. Unknown fields are ignored. Invalid JSON or field types return HTTP 422. Duplicate scan IDs return HTTP 409. A successful response is `{"scan_id":"...","bugs":N}`. New bugs have decision `none` and no assignee.

`docs/sample_report.json` shows the flat CLI-to-server request payload.
