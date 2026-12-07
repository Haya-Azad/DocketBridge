# DocketBridge

[![CI](https://github.com/Haya-Azad/DocketBridge/actions/workflows/ci.yml/badge.svg)](https://github.com/Haya-Azad/DocketBridge/actions/workflows/ci.yml)

**An evidence-driven integration engine for legal portal data.**

DocketBridge is a runnable Python portfolio project that shows how to reverse-engineer,
document, and safely integrate with web portals using **synthetic fixtures only**. It
combines a FastAPI application, two local mock portals (court and GST), HAR analysis,
restricted request replay, schema-validated endpoint verification, PDF metadata
extraction, a live dashboard, tests, Docker, and an optional AWS Lambda scaffold.

The central idea is simple: **never claim an integration works unless you can show the
evidence.** Every endpoint is tracked in one of four explicit states:

| State | Meaning |
| --- | --- |
| `VERIFIED` | Executed against the local portal, response matched the expected schema, evidence saved. |
| `PENDING_CAPTURE` | No implementation or captured response exists. It must not be reported as working. |
| `AUTH_REQUIRED` | The portal rejected the session/credentials during the test. |
| `FAILED` | The request ran but the response was missing, malformed, or failed validation. |

## What is real and what is simulated

**Real and working**

- FastAPI API with OpenAPI docs, consistent error envelopes, and request validation.
- Two synthetic portals with sessions, CSRF, OTP login, bearer tokens, pagination,
  hearing history, PDF order generation, and rate limiting.
- HAR parsing: host grouping, endpoint inventory, repeated calls, failures, timings,
  payload field names, and secret redaction.
- Restricted replay with host allow-listing, manual redirect validation, and
  auth/CSRF injection.
- Verification engine with JSON Schema checks, evidence records, and status transitions.
- Verification Ledger v1.1: persisted verification runs (`VerificationRun` + per-endpoint `VerificationRunItem`), deterministic SHA-256 response fingerprints, cross-run drift detection, an append-only SHA-256 hash chain over redacted evidence, integrity verification, and downloadable JSON audit bundles.
- PDF text extraction with conservative regexes and explicit `null` for uncertain fields.
- Dashboard backed entirely by the live API (including run history, drift table, chain integrity badge, and audit bundle export).
- 62 automated tests, all passing locally.

**Simulated or design-only**

- Court and GST portals are local fixtures. **No real government or court portal is
  contacted.**
- `bulk_order_export` (court) and `reconciliation_report` (GST) have no implementation or
  captured response, so they stay `PENDING_CAPTURE`.
- OCR is not implemented. Scanned PDFs are detected and reported as unsupported rather
  than guessed.
- AWS Secrets Manager loading is a design field, not an active runtime loader.
- SQLite is used for local evidence storage; production durability is out of scope. The verification ledger and SHA-256 evidence chain provide local tamper detection for synthetic verification runs, not a legally certified audit system.

## Quick start

Requires Python 3.11+ and PowerShell, Bash, or any terminal.

```powershell
cd D:\DocketBridge
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt

python scripts/generate_samples.py
python scripts/seed.py
python scripts/run_all.py
```

Open:

- Dashboard: <http://127.0.0.1:8000/>
- API docs: <http://127.0.0.1:8000/docs>
- Synthetic court portal: <http://127.0.0.1:9000/login>
- Synthetic portal API docs: <http://127.0.0.1:9000/portal-docs>

On macOS/Linux, create the environment with `python3 -m venv .venv` and activate it with
`source .venv/bin/activate`. Everything else is identical.

### Demo credentials

These credentials are development fixtures and are intentionally public:

| Portal | Username / client | Password / secret | Extra |
| --- | --- | --- | --- |
| Court | `advocate` | `bridgepass123` | OTP `246810` |
| GST | `docketbridge-dev-client` | `docketbridge-dev-secret` | Bearer token |

### Prove it works

1. Click **Run verification** on the dashboard. A full run against both local portals
   produces **8 VERIFIED** and **2 PENDING_CAPTURE**.
2. Open **HAR Analysis**, upload `fixtures/har/sample_portal_session.har`, and confirm
   that secrets are redacted while endpoint names and payload field names remain.
3. Open **Cases**, search for `meridian`, view a case, and download its order PDF.
4. Open **Documents**, upload `fixtures/pdf/sample_order.pdf`, and inspect extracted
   fields. Upload `fixtures/pdf/scanned_like.pdf` to see the OCR limitation reported.
5. Upload a JSON export and confirm invalid uploads are rejected with a readable error.

## Testing

```powershell
python -m pytest -q
```

The suite starts a real synthetic portal on an ephemeral port, resets the database and
portal state for each test, and exercises the adapters, HAR parser, replay security,
verification transitions, PDF extraction, dashboard, and API error shapes. It does not
need internet access.

```text
62 passed
```

## Project layout

```text
app/
  adapters/              Court and GST adapters plus registry
  api/                   FastAPI route modules
  document_processing/   PDF text extraction and field parsing
  har/                   HAR parser and redaction summary
  models/                SQLAlchemy endpoint, evidence, activity models
  schemas/               Pydantic request/response models
  security/              Central secret redaction
  services/              Replay execution, activity logging, shared helpers
  static/                Dashboard CSS and JavaScript
  templates/             Dashboard HTML
  verification/          Endpoint registry, schema validator, engine
  config.py              Environment settings
  database.py            Engine/session setup and seeding
  lambda_handler.py      Mangum handler for container-image Lambda
mock_portal/
  main.py                Synthetic court and GST portal application
  security.py            In-memory sessions, CSRF, OTP, rate limiting
  templates/             Portal pages
scripts/
  generate_samples.py    Regenerates HAR/PDF/JSON fixtures
  seed.py                Creates the SQLite database and verifies endpoints exist
  run_all.py             Runs API and portals together
fixtures/                Synthetic HAR, PDF, and JSON samples
tests/                   Pytest suite
aws/                     Optional SAM template and deployment notes
```

## Verification matrix

| Provider | Endpoint | Local implementation | Expected state after run |
| --- | --- | --- | --- |
| court | `login` | Yes | `VERIFIED` |
| court | `case_search` | Yes | `VERIFIED` |
| court | `case_detail` | Yes | `VERIFIED` |
| court | `hearings` | Yes | `VERIFIED` |
| court | `order_pdf` | Yes | `VERIFIED` |
| court | `csrf_enforcement` | Yes | `VERIFIED` |
| court | `bulk_order_export` | No | `PENDING_CAPTURE` |
| gst | `token` | Yes | `VERIFIED` |
| gst | `returns_lookup` | Yes | `VERIFIED` |
| gst | `reconciliation_report` | No | `PENDING_CAPTURE` |

A `VERIFIED` state requires a live request, a schema match, and a stored evidence record.
Editing the registry does not mark an endpoint verified.

## Verification ledger, drift detection, and audit trail

Every `POST /api/verification/run` execution persists a first-class local verification ledger:

- **Run ledger (`verification_runs` and `verification_run_items`)** — Records a `run_id`, provider scope, summary counts, and one item per endpoint (including `PENDING_CAPTURE` endpoints, which receive no synthetic evidence or fingerprint). Implemented responses receive a deterministic SHA-256 `response_fingerprint` computed over canonical JSON of the redacted response summary.
- **Drift detection** — Compares a run against the most recent earlier run with the same `provider` scope (or an explicit `base_run_id`), reporting `status_change`, `response_change` (when status is unchanged but the response fingerprint changed), `new`, and `removed` endpoints.
- **Evidence hash chain (`evidence_chain`)** — Links persisted, already-redacted evidence records with `sha256(previous_hash + canonical_json(payload))` starting from a 64-zero genesis hash. Exposed via `GET /api/verification/integrity` and downloadable per-run JSON bundles (`GET /api/verification/runs/{run_id}/export`).

Ledger routes:

- `GET /api/verification/runs` — List recent runs (optional `provider` and `limit` 1–100).
- `GET /api/verification/runs/{run_id}` — Run metadata, per-endpoint items with drift flags, and evidence.
- `GET /api/verification/runs/{run_id}/diff` — Drift diff against the previous same-scope run or `base_run_id`.
- `GET /api/verification/integrity` — Recompute and verify the entire SHA-256 evidence chain.
- `GET /api/verification/runs/{run_id}/export` — Download a JSON audit bundle with redacted evidence, chain hashes, and integrity status.

> **Note:** This is a local verification ledger for synthetic fixture testing, not a legally certified or compliance-audited system.

## HAR analysis

`POST /api/har/analyse` accepts a HAR file and returns:

- Summary counts and total timing.
- Host groups with methods, endpoints, and status counts.
- A de-duplicated endpoint inventory.
- Repeated endpoints and failed requests.
- Per-entry request summaries with safe replay hints.
- A redaction count.

Sensitive headers, cookies, query parameters, and payload values are redacted. Names are
preserved so an engineer can still understand the flow. The sample HAR is entirely
synthetic and contains no real tokens.

## Restricted replay

Replay is deliberately narrow:

- Only `http`, `https`, and `host:port` targets on the configured allow-list.
- No credentials embedded in URLs.
- No user-supplied `Host`, `Cookie`, or `Authorization` headers.
- Redirects are validated hop by hop; off-list redirects are rejected.
- Authentication can be injected by the adapters (`portal_login`, `gst_token`).
- Response bodies are previewed and redacted; secrets are never echoed.

This is a diagnostic tool for fixtures, not a way to bypass access controls. CAPTCHA,
MFA, rate limits, and authorisation checks are never circumvented.

## Document extraction

`POST /api/documents/extract` extracts court name, case number, title, parties, order
date, hearing date, and judge from a text-based PDF. If a value is missing or ambiguous,
it is returned as `null` and listed in `pending_verification`; the extractor never invents
metadata. OCR is explicitly unsupported and reported.

## Configuration

All application settings use the `DOCKETBRIDGE_` prefix and can be supplied through the
environment or a `.env` file. Copy `.env.example` to `.env` to customise local values.

Key settings:

| Variable | Default | Purpose |
| --- | --- | --- |
| `DOCKETBRIDGE_ENVIRONMENT` | `development` | Environment label in health/version output |
| `DOCKETBRIDGE_DATABASE_URL` | `sqlite:///./docketbridge.db` | Evidence/activity storage |
| `DOCKETBRIDGE_MOCK_PORTAL_URL` | `http://127.0.0.1:9000` | Court adapter base URL |
| `DOCKETBRIDGE_GST_PORTAL_URL` | `http://127.0.0.1:9000/gst` | GST adapter base URL |
| `DOCKETBRIDGE_ALLOWED_REPLAY_HOSTS` | local hosts | Replay allow-list |
| `DOCKETBRIDGE_MAX_HAR_BYTES` | `5000000` | HAR upload limit |
| `DOCKETBRIDGE_MAX_UPLOAD_BYTES` | `10000000` | PDF upload limit |
| `PORTAL_RATE_LIMIT_MAX` | `60` | Synthetic portal requests per window |

See `.env.example` for the full list.

## Docker

```powershell
docker compose up --build
```

The container runs both the API and the synthetic portals, persists the SQLite database
in a named volume, and exposes ports `8000` and `9000`.

## AWS

`aws/template.yaml` and `Dockerfile.lambda` provide an optional SAM container-image
Lambda deployment with an HTTP API, a Secrets Manager secret, and a least-privilege
`GetSecretValue` policy. Read `aws/README.md` first: the Lambda target is a scaffold, not
a production architecture, and a local portal at `127.0.0.1:9000` is not reachable from
Lambda.

## Documentation

- [Architecture](ARCHITECTURE.md) — components, flows, state machine, and trade-offs.
- [API reference](API_REFERENCE.md) — routes, request/response examples, error shapes.
- [Contributing](CONTRIBUTING.md) — development workflow and safety rules.
- [AWS notes](aws/README.md) — deployment caveats.

## Known limitations

- Synthetic portals only; no real portal credentials or endpoints are included.
- SQLite is not durable for Lambda or multi-instance deployments.
- Rate limiting is in-memory and per-process.
- PDF extraction uses text heuristics, not OCR or an ML model.
- The dashboard is server-rendered HTML plus vanilla JavaScript by design; there is no
  SPA build step.
- Replay supports a narrow set of body types and auth strategies.

## Legal and ethical use

Use this project only with systems you own or have written permission to test. Do not use
it to bypass authentication, CAPTCHA, MFA, rate limits, or access controls; do not scrape
real court or tax portals; and do not present synthetic evidence as production proof.
See [LICENSE](LICENSE).
