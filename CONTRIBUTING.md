# Contributing

Thanks for improving DocketBridge. This project is a local, fixture-driven portfolio
application. Contributions must preserve that boundary.

## Ground rules

- **Synthetic targets only.** Do not add URLs, credentials, captured traffic, or fixtures
  from real court, tax, or government portals.
- **No access-control bypass.** CAPTCHA, MFA, rate limits, and authorisation checks must
  not be circumvented. Replay is diagnostic and allow-listed on purpose.
- **Evidence over claims.** New endpoints start as `PENDING_CAPTURE`. Only a real local
  run with schema validation may produce `VERIFIED`.
- **Never commit secrets.** Fixture credentials are intentionally public and development
  only; real secrets must not appear in code, tests, logs, or HAR output.
- **Redact before displaying.** Route new response summaries through
  `app/security/redaction.py`.

## Setup

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python scripts/generate_samples.py
python scripts/seed.py
python -m pytest -q
```

For a live run:

```powershell
python scripts/run_all.py
```

## Development workflow

1. Create a focused branch.
2. Add or adjust tests under `tests/`.
3. Run `python -m pytest -q`.
4. Run `python -m compileall -q app mock_portal scripts`.
5. Manually exercise the dashboard when changing API shapes or static assets.
6. Keep documentation and the verification matrix honest.

## Adding a provider endpoint

1. Add an `EndpointSpec` in `app/verification/registry.py` with a real expected schema.
2. Implement the adapter method and normalise the response in `app/adapters/`.
3. Add a verifier in `app/verification/engine.py`.
4. Add tests that cover success, authentication failure, and malformed/missing data.
5. Run verification against the local portal and confirm the state and evidence.
6. If there is no implementation or captured response, set `implemented=False` and leave
   the endpoint pending. Do not add a fake verifier.

## Adding a provider

1. Subclass `BaseAdapter` and implement `authenticate`, `health_check`, and capabilities.
2. Register it in `app/adapters/registry.py`.
3. Add synthetic fixture routes under `mock_portal/`.
4. Add endpoint specs, verifiers, API tests, and documentation.

## Code style

- Python 3.11+ type hints on public functions.
- Pydantic models for API boundaries.
- Small route functions that delegate to services/adapters.
- No comments that restate the code; explain non-obvious decisions instead.
- Keep redaction central. Do not write ad-hoc masking in routes.

## Tests

- Prefer real HTTP against the ephemeral local portal over mocked adapters.
- Reset database and portal state per test.
- Assert on statuses, state transitions, and absence of secrets.
- Avoid network-dependent tests.
- When changing verification ledger, drift, or hash-chain code, include tests for state transitions, `PENDING_CAPTURE` preservation, tamper detection (`verify_chain`), and secret-free audit bundle exports.

## Ledger and evidence hash-chain rules

- Add new tables additively; `Base.metadata.create_all` must work against an existing SQLite database without dropping data.
- Never hash or export raw passwords, cookies, CSRF tokens, bearer tokens, or API keys—hash only persisted, already-redacted evidence fields.
- Keep `PENDING_CAPTURE` endpoints as `PENDING_CAPTURE` with `evidence_id=None` and `response_fingerprint=None`.
- Describe the ledger as a local verification ledger for synthetic fixtures, not a legally certified audit system.

## Security reports

If you find a security issue in this repository, open a private report rather than a
public issue with exploit details. Do not test against systems you do not own.
