# API reference

Base URL: `http://127.0.0.1:8000`

Interactive docs: `/docs` (Swagger UI) and `/redoc`.

The API is JSON-first. Binary responses are returned only for order PDFs. Every error
uses the same envelope:

```json
{
  "error": {
    "code": "not_found",
    "message": "No case with id DOES-NOT-EXIST",
    "details": null
  }
}
```

Validation errors use `code: "validation_error"` with a list of field errors in
`details`. The examples below use `curl.exe` for Windows PowerShell; `Invoke-RestMethod`
works equally well.

## System

### `GET /health`

Returns service, database, and portal reachability.

```powershell
curl.exe http://127.0.0.1:8000/health
```

```json
{
  "status": "ok",
  "service": "DocketBridge",
  "version": "1.0.0",
  "environment": "development",
  "database": "ok",
  "mock_portal": {
    "court": {"reachable": true, "status_code": 200},
    "gst": {"reachable": true, "status_code": 200}
  },
  "timestamp": "2026-12-07T12:00:00+00:00"
}
```

`status` is `degraded` only when the database check fails.

### `GET /api/providers`

Returns provider descriptors and per-status endpoint counts.

```json
{
  "providers": [
    {
      "name": "court",
      "display_name": "Synthetic Court Portal",
      "description": "...",
      "capabilities": ["auth", "search", "detail", "hearings", "pdf"],
      "configured": true,
      "base_url": "http://127.0.0.1:9000",
      "endpoint_counts": {"VERIFIED": 6, "PENDING_CAPTURE": 1},
      "auth_state": "not_checked"
    }
  ],
  "count": 2
}
```

### `GET /api/endpoints`

Optional query parameters: `provider`, `status`.

```powershell
curl.exe "http://127.0.0.1:8000/api/endpoints?provider=court&status=VERIFIED"
```

Unknown status returns `400` with `code: "invalid_status"`.

### `GET /api/endpoints/{endpoint_id}`

Returns one registry row. Missing ids return `404` with `code: "endpoint_not_found"`.

### `GET /api/activity`

Optional query parameters: `limit` (1–200, default 30), `category`, `level`.

```json
{
  "items": [
    {
      "id": 12,
      "created_at": "2026-12-07T12:01:00",
      "category": "cases",
      "level": "info",
      "message": "Case search for 'meridian'",
      "details": {"query": "meridian", "page": 1, "total": 3},
      "provider": "court",
      "status": "success"
    }
  ],
  "count": 1
}
```

## Cases

### `POST /api/cases/search`

```powershell
curl.exe -X POST http://127.0.0.1:8000/api/cases/search `
  -H "Content-Type: application/json" `
  -d '{"query":"meridian","page":1,"page_size":5}'
```

```json
{
  "query": "meridian",
  "cases": [
    {
      "case_id": "DLHC-2024-1042",
      "case_number": "CWP 1042/2024",
      "title": "Meridian Legal Technologies Pvt. Ltd. v. Northstar Infra Ltd.",
      "court": "High Court of Delhi",
      "case_type": "Writ Petition",
      "status": "Pending",
      "filing_date": "2024-08-19",
      "next_hearing_date": "2025-04-28"
    }
  ],
  "pagination": {"page": 1, "page_size": 5, "total": 3, "total_pages": 1},
  "provider": "court",
  "generated_at": "2026-12-07T12:00:00+00:00"
}
```

`page` is 1-based; `page_size` is 1–20. Portal authentication failures return `401` with
code `auth_required`. Rate limits return `429` with `Retry-After`.

### `GET /api/cases/{case_id}`

Returns case metadata, parties, and orders. Missing cases return `404` with
`code: "not_found"`.

### `GET /api/cases/{case_id}/hearings`

```json
{
  "case_id": "DLHC-2024-1042",
  "hearings": [
    {
      "hearing_id": "H-1042-03",
      "hearing_date": "2025-04-28",
      "purpose": "Arguments",
      "courtroom": "Courtroom 12",
      "judge": "Hon'ble Ms. Justice Ananya Rao",
      "status": "Scheduled"
    }
  ],
  "provider": "court"
}
```

### `GET /api/cases/{case_id}/order`

Returns a synthetic PDF with `Content-Type: application/pdf` and a
`Content-Disposition: attachment` header. UTF-8 filenames are URL-encoded. The response is
never cached (`Cache-Control: no-store`).

## Documents

### `POST /api/documents/extract`

Multipart upload with field name `file`.

```powershell
curl.exe -X POST http://127.0.0.1:8000/api/documents/extract `
  -F "file=@fixtures/pdf/sample_order.pdf;type=application/pdf"
```

```json
{
  "filename": "sample_order.pdf",
  "size_bytes": 3719,
  "page_count": 1,
  "fields": {
    "court_name": "HIGH COURT OF DELHI AT NEW DELHI",
    "case_number": "CWP 1042/2024",
    "case_title": "Meridian Legal Technologies Pvt. Ltd. v. Northstar Infra Ltd.",
    "party_names": [
      "Meridian Legal Technologies Pvt. Ltd.",
      "Northstar Infra Ltd."
    ],
    "parties": [
      {"name": "Meridian Legal Technologies Pvt. Ltd.", "role": "Petitioner"},
      {"name": "Northstar Infra Ltd.", "role": "Respondent"}
    ],
    "order_date": "2025-03-12",
    "hearing_date": "2025-04-28",
    "judge_name": "Hon'ble Ms. Justice Ananya Rao"
  },
  "pending_verification": [],
  "field_evidence": {"case_number": "Case Number: CWP 1042/2024"},
  "warnings": [],
  "ocr_supported": false,
  "limitations": ["..."],
  "text_preview": "...",
  "character_count": 1284,
  "metadata": {"producer": "PyMuPDF"}
}
```

Missing or ambiguous fields are `null` and appear in `pending_verification`. Empty
uploads return `400` (`empty_document`). Oversized uploads return `413`
(`document_too_large`). Invalid PDFs return `422` (`invalid_pdf`).

## HAR analysis

### `POST /api/har/analyse`

Multipart upload with field name `file`.

```powershell
curl.exe -X POST http://127.0.0.1:8000/api/har/analyse `
  -F "file=@fixtures/har/sample_portal_session.har;type=application/json"
```

Top-level response:

```json
{
  "filename": "sample_portal_session.har",
  "bytes_received": 30450,
  "analysis": {
    "summary": {
      "total_requests": 14,
      "xhr_fetch_count": 13,
      "host_count": 1,
      "failed_count": 4,
      "repeated_endpoint_count": 2,
      "inventory_endpoint_count": 10,
      "total_timing_ms": 1242.5
    },
    "hosts": [],
    "endpoint_inventory": [],
    "repeated_endpoints": [],
    "failed_requests": [],
    "entries": [],
    "warnings": [],
    "redactions_applied": 38
  }
}
```

Each entry contains a safe request summary (header names and redacted values, cookie
names, CSRF header names, query names/values, payload field names), a response summary,
timing, and a replay hint. Secrets are never returned in clear text.

Errors: `400 empty_har`, `413 har_too_large`, `422 har_parse_error`.

## Replay

### `POST /api/replay`

```powershell
curl.exe -X POST http://127.0.0.1:8000/api/replay `
  -H "Content-Type: application/json" `
  -d '{
    "method":"GET",
    "url":"http://127.0.0.1:9000/api/cases/search?q=meridian",
    "headers":{"Accept":"application/json"},
    "auth":{"strategy":"portal_login"}
  }'
```

```json
{
  "outcome": "success",
  "request": {
    "method": "GET",
    "url": "http://127.0.0.1:9000/api/cases/search?q=meridian",
    "headers": {"Accept": "application/json"},
    "payload_type": "none",
    "payload_field_names": [],
    "auth_strategy": "portal_login"
  },
  "response": {
    "status": 200,
    "status_text": "OK",
    "content_type": "application/json",
    "size_bytes": 812,
    "headers": {"content-type": "application/json"},
    "body_preview": "{\"query\":\"meridian\",...}",
    "json_body": {"query": "meridian", "cases": [], "total": 3},
    "auth_failure": false,
    "redirected": false,
    "final_url": "http://127.0.0.1:9000/api/cases/search?q=meridian",
    "elapsed_ms": 42.1
  },
  "redirects": []
}
```

Request body options:

```json
{
  "method": "POST",
  "url": "http://127.0.0.1:9000/api/cases/search",
  "headers": {"Content-Type": "application/json"},
  "body": {"type": "json", "json": {"query": "meridian"}},
  "auth": {"strategy": "none"},
  "timeout_seconds": 10,
  "allow_redirects": true
}
```

Supported auth strategies: `none`, `portal_login`, `gst_token`.

Rejections return `400` (`replay_rejected`) for unsafe URL schemes, non-allow-listed
hosts/ports, embedded credentials, or unsafe redirects. Timeouts return `504`
(`replay_timeout`); connection failures return `502` (`replay_connection_failed`); auth
failures return `401` (`auth_required`).

## Verification

### `GET /api/verification/report`

Optional `provider` query parameter. Returns the registry, current states, evidence, and
summary counts. Before any run, every endpoint is `PENDING_CAPTURE`.

```json
{
  "generated_at": "2026-12-07T12:00:00+00:00",
  "summary": {
    "total": 10,
    "verified": 0,
    "pending_capture": 10,
    "auth_required": 0,
    "failed": 0
  },
  "providers": {},
  "endpoints": [],
  "evidence": [],
  "notes": []
}
```

### `POST /api/verification/run`

Body is optional:

```json
{"provider": "court"}
```

Omit `provider` to run every endpoint. Each attempted endpoint gets a status, a redacted
request/response summary, a schema validation result, and an evidence reference.

```json
{
  "summary": {
    "total": 7,
    "verified": 6,
    "pending_capture": 1,
    "auth_required": 0,
    "failed": 0
  },
  "providers": {
    "court": {
      "total": 7,
      "verified": 6,
      "pending_capture": 1,
      "auth_required": 0,
      "failed": 0
    }
  }
}
```

Unknown providers return `400` (`invalid_provider`). A run never marks an unimplemented
endpoint as verified.

## Status codes

| Status | Meaning |
| --- | --- |
| `200` | Success |
| `400` | Invalid query/body or unsafe replay request |
| `401` | Portal authentication required or rejected |
| `404` | Case, endpoint, or route not found |
| `413` | Upload exceeds configured limit |
| `422` | Request validation or PDF/HAR parse failure |
| `429` | Synthetic portal rate limit; inspect `Retry-After` |
| `502` | Portal returned an unexpected response or connection failed |
| `503` | Portal unavailable |
| `504` | Replay timeout |
