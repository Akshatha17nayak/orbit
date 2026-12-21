# SecureFix report contract

This document describes the version 1 JSON emitted by `engine.pipeline.scan_project` and accepted by `POST /api/ingest`. The request uses `Authorization: Bearer <project_token>` and is limited to 2 MiB.

## 6.1 Version 1 report payload

The top-level object contains required `schema_version` (integer `1`), `scan` (object), `bugs` (array, possibly empty), and `summary` (object).

The `scan` object matches the engine pipeline output:

| Field | Type | Requirement |
|---|---|---|
| `id` | UUID string | Required; unique scan ID |
| `started_at` | ISO 8601 datetime | Required |
| `duration_s` | number | Required; zero or greater |
| `isolation` | string | Required (`docker` or `reduced` are currently produced) |
| `tool_version` | string | Required |

Each bug object requires `id` (UUID string), `category` (string), `severity` (`low`, `medium`, or `high`), `file` (string), and `status` (`detected`, `reproduced`, `fix_generated`, `test_verified`, or `fix_failed`). The following fields are optional: `line` (integer or null), `function`, `test_id`, `root_cause`, `design_note`, `evidence_before`, `evidence_after`, `diff`, `verify_reason` (strings), `attempts` (integer, default `0`), and `llm_confidence` (number or null). Missing optional strings default to an empty string.

The engine bug model also emits `message`, `trace`, and `related_files`; the server ignores these extra fields. Unknown fields are ignored for forward compatibility. Invalid JSON or field types return HTTP 422. A duplicate scan ID returns HTTP 409. A successful response is `{"scan_id":"...","bugs":N}`. New bugs begin with decision `none` and no assignee.

`docs/sample_report.json` shows the engine's nested `scan` object and is the canonical example.
