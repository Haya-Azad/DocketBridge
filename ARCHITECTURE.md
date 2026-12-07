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
  │     └── evidence recorder + ledger + SHA-256 chain ──► SQLite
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

### Verification run and ledger flow

1. `POST /api/verification/run` builds fresh adapters and calls `VerificationService.run(provider)`.
2. Before appending new evidence, `ensure_evidence_chain(db)` backfills any pre-existing unhashed evidence rows ordered by `id`.
3. A `VerificationRun` header row is created with a 32-character hex `run_id`, `started_at`, `provider` scope (`None` for all providers), and `trigger="manual"`.
4. For each endpoint spec, the engine selects a verifier or marks it `PENDING_CAPTURE` if no verifier exists (still recording a `VerificationRunItem` with `evidence_id=None` and `response_fingerprint=None`).
5. Implemented verifiers perform a real request against the local portal and validate the response against a JSON Schema subset.
6. The engine stores a status, a redacted request/response summary (`Evidence`), appends an `EvidenceChain` row, computes a SHA-256 `response_fingerprint` over canonical JSON of the redacted response summary, and stores a `VerificationRunItem`.
7. At the end of the run, summary counts and `completed_at` are persisted atomically on `VerificationRun`, and the API returns a report with `run_id` grouped by provider.

### Hash chain and drift semantics

- **Hash chain (`app/services/evidence_chain.py`)**:
  - `GENESIS_HASH` is 64 zeros (`"0" * 64`).
  - Canonical JSON uses `json.dumps(..., sort_keys=True, separators=(",", ":"), ensure_ascii=True, default=str)`.
  - Each `EvidenceChain` row stores `sequence`, `algorithm="sha256"`, `previous_hash`, and `record_hash = sha256(previous_hash + canonical_json(payload))`.
  - The hashed payload contains only persisted, already-redacted fields: `evidence_id`, `endpoint_id`, `provider`, `endpoint_name`, `status`, `tested_at` (UTC ISO-8601), `request_summary`, `response_summary`, `schema_validation`, `evidence_ref`, and `error_details`.
  - `verify_chain(db)` recomputes every link in sequence order and reports `ok: true` only when `broken_count == 0` and `unhashed_count == 0`. This provides local tamper-evident verification, not a legally certified audit system.
- **Drift detection (`app/services/verification_history.py`)**:
  - Runs are compared against the most recent earlier run sharing the same `provider` scope (or an explicit `base_run_id`).
  - Items are matched by `(provider, endpoint_name)` and classified as:
    - `status_change`: `status` changed between runs.
    - `response_change`: `status` is unchanged, while `response_fingerprint` changed (including null vs non-null).
    - `new`: endpoint appears only in the current run.
    - `removed`: endpoint appears only in the base run.
  - The first run in a scope has no base run and returns an empty `changes` list.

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

Six tables (new ledger tables are additive and created by `Base.metadata.create_all` without altering or dropping existing SQLite data):

- `endpoints` — registry metadata, state, last result, evidence reference.
- `verification_evidence` — one row per verification attempt with redacted summaries and schema result.
- `verification_runs` — ledger header per run (`run_id`, timestamps, provider scope, trigger, counts).
- `verification_run_items` — per-endpoint outcome per run, response fingerprint, and evidence link.
- `evidence_chain` — append-only SHA-256 hash chain over `verification_evidence` rows.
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
