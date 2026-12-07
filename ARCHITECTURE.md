# Architecture

DocketBridge is a single Python repository with three runnable surfaces:

1. **Application API and dashboard** on port `8000`.
2. **Synthetic court portal** on port `9000`.
3. **Synthetic GST portal** mounted at `/gst` on port `9000`.

All three surfaces can run in one process via `scripts/run_all.py` or as separate Uvicorn
commands. The application never needs internet access.

## High-level diagram

```text
Browser
  │
  ▼
FastAPI app (app/main.py)
  ├── dashboard HTML + static assets
  ├── /api/cases, /api/documents, /api/har, /api/replay, /api/verification
  │
  ├── adapters (app/adapters)
  │     ├── CourtAdapter ──► synthetic court portal (:9000)
  │     └── GSTAdapter   ──► synthetic GST portal   (:9000/gst)
  │
  ├── verification engine (app/verification)
  │     ├── registry of 10 endpoint specs
  │     ├── JSON Schema validator
  │     └── evidence recorder ──► SQLite
  │
  ├── HAR parser (app/har)
  └── PDF extractor (app/document_processing)
```

## Request flows

### Case search and detail

1. The browser calls `POST /api/cases/search`.
2. The route builds adapters from settings and calls `CourtAdapter.search_cases`.
3. The adapter lazily logs in: fetch login page, extract CSRF token, submit password,
   submit the fixed development OTP, keep the session cookie.
4. The adapter sends the search request with the CSRF header where required.
5. The route records an activity row and returns a typed response.

The GST adapter follows the same pattern but logs in with a client id/secret and uses a
bearer token.

### Verification run

1. `POST /api/verification/run` builds fresh adapters.
2. For each endpoint spec, the engine selects a verifier or marks it
   `PENDING_CAPTURE` if no verifier exists.
3. The verifier performs a real request against the local portal.
4. The response is validated against a JSON Schema subset.
5. The engine stores a status, a safe request/response summary, and an evidence row.
6. The API returns a report grouped by provider.

Status transitions:

```text
                 no verifier
PENDING_CAPTURE ◄──────────── spec.implemented = false
      │
      │ verifier exists
      ▼
   run attempt
   ├── success + schema match ──► VERIFIED
   ├── AdapterAuthError       ──► AUTH_REQUIRED
   └── any other failure      ──► FAILED
```

A successful re-run can move `AUTH_REQUIRED` or `FAILED` back to `VERIFIED`. An
unimplemented endpoint is forced back to `PENDING_CAPTURE` every time the registry is
seeded.

### HAR analysis

1. Uploaded bytes are size-checked.
2. The parser validates the HAR envelope and limits entries.
3. Each entry is normalised into a request/response summary.
4. Secrets are redacted centrally.
5. Aggregations produce host groups, endpoint inventory, repeats, failures, and timings.
6. A replay hint preserves method, URL, safe headers, query names, and payload field
   names without leaking values.

### Restricted replay

1. The request is validated by Pydantic.
2. URL scheme, host, port, and embedded credentials are checked against the allow-list.
3. Unsafe headers are removed.
4. Optional portal authentication is performed through an adapter.
5. Redirects are followed manually and every hop is re-validated.
6. The response body is previewed and redacted before returning.

## Components

### `app/config.py`

`pydantic-settings` model with the `DOCKETBRIDGE_` prefix. It builds the replay allow-list
and exposes portal URLs, limits, and credential fixtures. Portal runtime settings
(`PORTAL_*`) are read separately by the mock portal.

### `app/adapters`

- `BaseAdapter` defines the shared HTTP session, timeout, health check, and error
  taxonomy.
- `CourtAdapter` implements the CSRF + OTP login, authenticated GET/POST helpers, case
  search/detail/hearings, and PDF download.
- `GSTAdapter` implements token authentication and returns lookup.
- `registry.py` builds and closes adapters per request so sessions do not leak across
  requests.

Adapters normalise portal payloads into application schemas. Routes do not parse raw
portal HTML.

### `app/security/redaction.py`

One redaction implementation used by HAR analysis, replay, and activity details. It
matches header names, cookie names, query parameter names, and payload field names, then
replaces values with `[REDACTED]`. It also redacts token-like substrings in free text.

### `app/har`

`parser.py` is intentionally dependency-light and deterministic. It handles declared HAR
resource types before heuristics, extracts multipart field names without values, and
never stores raw cookies or authorization headers.

### `app/verification`

- `registry.py` is the source of truth for the 10 endpoint specs.
- `validator.py` implements the JSON Schema subset used by the project (types, required
  keys, constants, min lengths/items, nested objects and arrays).
- `engine.py` performs verification, failure classification, evidence recording, and
  report assembly.

### `app/document_processing`

`extractor.py` opens a PDF with PyMuPDF, extracts text, detects scanned-like documents,
and applies conservative regexes. Ambiguous or missing values become `None` and are
listed in `pending_verification`. The output includes evidence strings and limitations.

### `app/models` and SQLite

Three tables:

- `endpoints` — registry metadata, state, last result, evidence reference.
- `evidence` — one row per verification attempt with redacted summaries and schema result.
- `activity_log` — recent application actions for the dashboard.

SQLite keeps the demo self-contained. A production deployment should move evidence to a
durable, encrypted store.

### `mock_portal`

The portal is a deliberately realistic target:

- In-memory sessions with TTL.
- CSRF token generated per session and required on state-changing requests.
- Password + fixed development OTP flow.
- Pagination and synthetic case data.
- PDF generation for orders.
- Fixed-window rate limiting.
- GST bearer-token issuance and returns lookup.

State is process-local. Tests call `reset_state()` between cases.

### Dashboard

Server-rendered HTML with vanilla JavaScript. The page injects a small config object and
talks to the same public API a third-party client would use. It includes loading, empty,
error, and success states; it does not fabricate data when an API call fails.

## Design decisions

- **Verification over assertion.** The registry is data, not a marketing claim. Evidence
  rows and schema checks gate `VERIFIED`.
- **Explicit pending states.** Missing implementations stay visible as
  `PENDING_CAPTURE` instead of being quietly omitted.
- **Adapters at the boundary.** Portal quirks stay in adapters; API contracts stay stable.
- **Central redaction.** One implementation reduces the chance that a new route leaks
  secrets.
- **Narrow replay.** Allow-list, header filtering, credential rejection, and hop-by-hop
  redirect validation are deliberate friction.
- **No OCR guessing.** A scanned PDF is reported as unsupported; null fields are honest.
- **Fixture-first testing.** The suite runs real HTTP against local Uvicorn, not mocks of
  the adapter layer.

## Scaling and production gaps

- In-memory portal state and rate limiting are per process.
- SQLite is single-writer and not durable on Lambda.
- Verification runs are synchronous; long integrations need a job queue.
- Replay handles JSON, form, and multipart bodies, but not streaming uploads or browser
  automation.
- Authentication/authorisation for the DocketBridge API itself is not implemented; put it
  behind an identity-aware proxy or add auth before exposing it.
- Secrets Manager is provisioned in the SAM template but not loaded by the application.

These gaps are documented rather than hidden. The project is a portfolio-quality local
prototype, not a production integration platform.
