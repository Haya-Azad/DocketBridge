"""Legal PDF extraction tests."""

from __future__ import annotations

from pathlib import Path

import pytest

try:
    import pymupdf as fitz
except ImportError:  # pragma: no cover
    import fitz  # type: ignore

from app.document_processing.extractor import DocumentExtractionError, extract_order_pdf

ROOT = Path(__file__).resolve().parents[1]
SAMPLE = ROOT / "fixtures" / "pdf" / "sample_order.pdf"
SCANNED = ROOT / "fixtures" / "pdf" / "scanned_like.pdf"


def _pdf_bytes(lines: list[str]) -> bytes:
    document = fitz.open()
    page = document.new_page()
    y = 64.0
    for line in lines:
        if line:
            page.insert_text((64, y), line, fontsize=11, fontname="helv")
            y += 17
        else:
            y += 8
    data = document.tobytes()
    document.close()
    return data


def test_extracts_complete_sample_order():
    result = extract_order_pdf(SAMPLE.read_bytes(), "sample_order.pdf")
    fields = result["fields"]
    assert fields["court_name"] == "HIGH COURT OF DELHI AT NEW DELHI"
    assert fields["case_number"] == "CWP 1042/2024"
    assert fields["case_title"].startswith("Meridian Legal Technologies")
    assert fields["party_names"] == [
        "Meridian Legal Technologies Pvt. Ltd.",
        "Northstar Infra Ltd.",
    ]
    assert fields["order_date"] == "2025-03-12"
    assert fields["hearing_date"] == "2025-04-28"
    assert fields["judge_name"] == "Hon'ble Ms. Justice Ananya Rao"
    assert result["pending_verification"] == []
    assert result["ocr_supported"] is False
    assert result["page_count"] == 1
    assert result["limitations"]


def test_missing_fields_are_null_and_pending():
    data = _pdf_bytes(
        [
            "IN THE HIGH COURT OF DELHI AT NEW DELHI",
            "Case Number: CWP 11/2025",
            "Order Date: 2 January 2025",
            "ORDER",
            "The application is disposed of.",
        ]
    )
    result = extract_order_pdf(data, "missing.pdf")
    fields = result["fields"]
    assert fields["case_number"] == "CWP 11/2025"
    assert fields["order_date"] == "2025-01-02"
    assert fields["hearing_date"] is None
    assert fields["judge_name"] is None
    assert fields["party_names"] is None
    assert fields["case_title"] is None
    assert "hearing_date" in result["pending_verification"]
    assert "judge_name" in result["pending_verification"]
    assert "party_names" in result["pending_verification"]


def test_ambiguous_date_is_null_not_invented():
    data = _pdf_bytes(
        [
            "IN THE HIGH COURT OF DELHI AT NEW DELHI",
            "Case Number: CWP 12/2025",
            "Order Date: 2 January 2025",
            "Order Date: 3 February 2025",
        ]
    )
    result = extract_order_pdf(data, "ambiguous.pdf")
    assert result["fields"]["order_date"] is None
    assert "order_date" in result["pending_verification"]
    assert any("order date" in warning.lower() for warning in result["warnings"])


def test_scanned_pdf_reports_ocr_limitation_without_inventing_values():
    result = extract_order_pdf(SCANNED.read_bytes(), "scanned.pdf")
    assert result["ocr_supported"] is False
    assert result["character_count"] == 0
    assert all(value is None for value in result["fields"].values())
    assert result["pending_verification"]
    assert any("OCR" in warning for warning in result["warnings"])


def test_invalid_pdf_rejected():
    with pytest.raises(DocumentExtractionError) as excinfo:
        extract_order_pdf(b"not a pdf", "bad.pdf")
    assert excinfo.value.code == "invalid_pdf"


def test_document_api_upload_and_errors(client):
    response = client.post(
        "/api/documents/extract",
        files={"file": ("sample_order.pdf", SAMPLE.read_bytes(), "application/pdf")},
    )
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["fields"]["case_number"] == "CWP 1042/2024"
    assert payload["ocr_supported"] is False

    invalid = client.post(
        "/api/documents/extract",
        files={"file": ("bad.pdf", b"not-a-pdf", "application/pdf")},
    )
    assert invalid.status_code == 422
    assert invalid.json()["error"]["code"] == "invalid_pdf"

    empty = client.post(
        "/api/documents/extract",
        files={"file": ("empty.pdf", b"", "application/pdf")},
    )
    assert empty.status_code == 400
    assert empty.json()["error"]["code"] == "empty_document"
