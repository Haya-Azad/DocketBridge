"""Extract structured metadata from text-based synthetic court order PDFs.

This module performs text-layer extraction with PyMuPDF followed by explicit
regular-expression matching.  It does not implement OCR: scanned image-only
PDFs are reported as unsupported and every field remains pending verification.
Missing or ambiguous values are returned as ``None`` rather than invented.
"""

from __future__ import annotations

import re
from datetime import datetime
from typing import Any

try:  # PyMuPDF's preferred module name.
    import pymupdf as fitz
except ImportError:  # pragma: no cover
    import fitz  # type: ignore

MAX_PAGES = 30

LIMITATIONS = [
    "Only embedded PDF text layers are read. OCR is not implemented.",
    "Image-only or scanned court orders will not yield reliable fields.",
    "Regex extraction is intentionally conservative; ambiguous values are null.",
    "Extracted values are candidates for human verification, not legal advice.",
]


class DocumentExtractionError(ValueError):
    def __init__(self, message: str, *, code: str = "document_extraction_failed") -> None:
        super().__init__(message)
        self.code = code


def _clean_line(value: str) -> str:
    return re.sub(r"\s+", " ", value or "").strip()


def _parse_date(value: str | None) -> str | None:
    if not value:
        return None
    cleaned = _clean_line(value)
    cleaned = re.sub(r"(\d+)(st|nd|rd|th)", r"\1", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"^on\s+", "", cleaned, flags=re.IGNORECASE)
    cleaned = cleaned.strip(" .,;")
    formats = [
        "%d %B %Y",
        "%d %B, %Y",
        "%d %b %Y",
        "%d %b, %Y",
        "%B %d, %Y",
        "%b %d, %Y",
        "%Y-%m-%d",
        "%d/%m/%Y",
        "%d-%m-%Y",
    ]
    for fmt in formats:
        try:
            return datetime.strptime(cleaned, fmt).date().isoformat()
        except ValueError:
            continue
    return None


def _single_labelled_value(text: str, labels: list[str]) -> tuple[str | None, str]:
    """Return a single explicit value and a status string.

    Status is ``found``, ``ambiguous`` or ``not_found``.
    """

    values: list[str] = []
    for label in labels:
        pattern = re.compile(rf"(?im)^\s*{label}\s*[:\-]\s*(.+?)\s*$")
        values.extend(_clean_line(match.group(1)) for match in pattern.finditer(text))
    values = [value for value in values if value]
    if not values:
        return None, "not_found"
    if len({value.lower() for value in values}) > 1:
        return None, "ambiguous"
    return values[0], "found"


def _extract_court(text: str) -> str | None:
    for line in text.splitlines():
        candidate = _clean_line(line)
        if not candidate:
            continue
        if candidate.upper().startswith("IN THE ") and "COURT" in candidate.upper():
            return candidate[7:].strip()
        if re.match(r"(?i)^(high court|district court|family court|consumer disputes)", candidate):
            return candidate
    return None


def _extract_case_number(text: str) -> str | None:
    patterns = [
        r"(?im)^\s*Case\s+Number\s*[:\-]\s*([A-Za-z0-9][A-Za-z0-9\-/\.\(\) ]{2,50})\s*$",
        r"(?im)^\s*Case\s+No\.?\s*[:\-]\s*([A-Za-z0-9][A-Za-z0-9\-/\.\(\) ]{2,50})\s*$",
        r"(?im)\b(?:CWP|W\.P\.\(C\)|CS\(COMM\)|CS\(OS\)|CC|CRL\.A\.|FAO\(OS\)|O\.M\.P\.\(I\))\s*\d+\s*/\s*\d{4}\b",
    ]
    for pattern in patterns:
        match = re.search(pattern, text)
        if match:
            value = match.group(1) if match.lastindex else match.group(0)
            return _clean_line(value)
    return None


def _extract_parties(text: str) -> list[dict[str, str]]:
    pattern = re.compile(
        r"(?im)^\s*(Petitioner|Respondent|Plaintiff|Defendant|Appellant|Complainant|Opposite Party)"
        r"\s*[:\-]\s*(.+?)\s*$"
    )
    parties: list[dict[str, str]] = []
    seen: set[tuple[str, str]] = set()
    for match in pattern.finditer(text):
        role = _clean_line(match.group(1)).title()
        name = _clean_line(match.group(2))
        key = (role.lower(), name.lower())
        if name and key not in seen:
            seen.add(key)
            parties.append({"role": role, "name": name})
    return parties


def extract_order_pdf(pdf_bytes: bytes, filename: str = "upload.pdf") -> dict[str, Any]:
    """Extract conservative structured fields from a PDF byte string."""

    if not pdf_bytes:
        raise DocumentExtractionError("Uploaded document is empty", code="empty_document")
    if not pdf_bytes.startswith(b"%PDF"):
        raise DocumentExtractionError(
            "Uploaded file does not have a PDF signature", code="invalid_pdf"
        )

    try:
        document = fitz.open(stream=pdf_bytes, filetype="pdf")
    except Exception as exc:  # PyMuPDF raises several exception types
        raise DocumentExtractionError(
            f"PDF could not be opened: {exc.__class__.__name__}", code="invalid_pdf"
        ) from exc

    try:
        if document.needs_pass:
            raise DocumentExtractionError("Encrypted PDFs are not supported", code="encrypted_pdf")
        if document.page_count == 0:
            raise DocumentExtractionError("PDF contains no pages", code="empty_document")

        pages = min(document.page_count, MAX_PAGES)
        page_texts: list[str] = []
        pages_with_text = 0
        for page_index in range(pages):
            text = document.load_page(page_index).get_text("text") or ""
            page_texts.append(text)
            if len(re.sub(r"\s+", "", text)) >= 20:
                pages_with_text += 1
    finally:
        document.close()

    full_text = "\n".join(page_texts)
    compact = re.sub(r"\s+", "", full_text)
    warnings: list[str] = []
    field_evidence: dict[str, str] = {}

    if len(compact) < 30:
        warnings.append(
            "No usable text layer was found. OCR is not supported, so scanned PDFs cannot be extracted."
        )
        fields = {
            "court_name": None,
            "case_number": None,
            "case_title": None,
            "party_names": None,
            "parties": None,
            "order_date": None,
            "hearing_date": None,
            "judge_name": None,
        }
        pending = list(fields.keys())
        field_evidence = {key: "not_found_no_text_layer" for key in fields}
        return {
            "filename": filename,
            "size_bytes": len(pdf_bytes),
            "page_count": pages,
            "fields": fields,
            "pending_verification": pending,
            "field_evidence": field_evidence,
            "warnings": warnings,
            "ocr_supported": False,
            "limitations": LIMITATIONS,
            "text_preview": "",
            "character_count": 0,
            "metadata": {
                "extraction_engine": "PyMuPDF text layer + conservative regex",
                "pages_with_text": pages_with_text,
                "encrypted": False,
            },
        }

    court_name = _extract_court(full_text)
    case_number = _extract_case_number(full_text)
    case_title, title_status = _single_labelled_value(full_text, ["Case Title", "Title"])
    order_date_raw, order_date_status = _single_labelled_value(full_text, ["Order Date"])
    hearing_date_raw, hearing_date_status = _single_labelled_value(full_text, ["Hearing Date"])
    judge_name, judge_status = _single_labelled_value(full_text, ["Judge", "Coram"])

    order_date = _parse_date(order_date_raw) if order_date_raw else None
    hearing_date = _parse_date(hearing_date_raw) if hearing_date_raw else None
    if order_date_raw and not order_date:
        order_date_status = "ambiguous"
        warnings.append("Order date was present but could not be parsed unambiguously.")
    if hearing_date_raw and not hearing_date:
        hearing_date_status = "ambiguous"
        warnings.append("Hearing date was present but could not be parsed unambiguously.")
    if title_status == "ambiguous":
        warnings.append("Multiple differing case title values were found; value set to null.")
    if order_date_status == "ambiguous":
        warnings.append("Multiple differing order dates were found; value set to null.")
    if hearing_date_status == "ambiguous":
        warnings.append("Multiple differing hearing dates were found; value set to null.")
    if judge_status == "ambiguous":
        warnings.append("Multiple differing judge values were found; value set to null.")

    parties = _extract_parties(full_text)
    party_names = [party["name"] for party in parties] or None
    if not parties:
        warnings.append("No explicitly labelled parties were found.")
    elif len(parties) < 2:
        warnings.append("Fewer than two explicitly labelled parties were found.")

    fields = {
        "court_name": court_name,
        "case_number": case_number,
        "case_title": case_title,
        "party_names": party_names,
        "parties": parties or None,
        "order_date": order_date,
        "hearing_date": hearing_date,
        "judge_name": judge_name,
    }
    field_evidence = {
        "court_name": "regex:court_heading" if court_name else "not_found",
        "case_number": "regex:case_number" if case_number else "not_found",
        "case_title": f"regex:case_title:{title_status}",
        "party_names": "regex:labelled_party_lines" if party_names else "not_found",
        "parties": "regex:labelled_party_lines" if parties else "not_found",
        "order_date": f"regex:order_date:{order_date_status}",
        "hearing_date": f"regex:hearing_date:{hearing_date_status}",
        "judge_name": f"regex:judge:{judge_status}",
    }
    pending = [key for key, value in fields.items() if value in (None, [])]

    return {
        "filename": filename,
        "size_bytes": len(pdf_bytes),
        "page_count": pages,
        "fields": fields,
        "pending_verification": pending,
        "field_evidence": field_evidence,
        "warnings": warnings,
        "ocr_supported": False,
        "limitations": LIMITATIONS,
        "text_preview": full_text.strip()[:1200],
        "character_count": len(compact),
        "metadata": {
            "extraction_engine": "PyMuPDF text layer + conservative regex",
            "pages_with_text": pages_with_text,
            "encrypted": False,
        },
    }
