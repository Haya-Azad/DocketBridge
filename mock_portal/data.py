"""Synthetic, entirely fictional legal records for the mock court portal."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

_COURT = "High Court of Delhi at New Delhi"
_TRIBUNAL = "Delhi District Consumer Disputes Redressal Commission"


def _hearing(hid: str, date: str, purpose: str, room: str, status: str, judge: str | None) -> dict[str, Any]:
    return {
        "hearing_id": hid,
        "hearing_date": date,
        "purpose": purpose,
        "courtroom": room,
        "judge": judge,
        "status": status,
    }


def _order(oid: str, date: str, title: str, summary: str) -> dict[str, Any]:
    return {
        "order_id": oid,
        "order_date": date,
        "title": title,
        "summary": summary,
        "download_endpoint": f"/api/cases/__CASE__/order.pdf",
    }


CASES: list[dict[str, Any]] = [
    {
        "case_id": "DLHC-2024-0001",
        "case_number": "CWP 1042/2024",
        "title": "Meridian Legal Technologies Pvt. Ltd. v. Northstar Infra Ltd.",
        "court": _COURT,
        "jurisdiction": "Delhi",
        "case_type": "Civil Writ Petition",
        "status": "Pending Hearing",
        "filing_date": "2024-02-14",
        "judge": "Hon'ble Ms. Justice Ananya Rao",
        "next_hearing_date": "2025-04-28",
        "parties": [
            {"name": "Meridian Legal Technologies Pvt. Ltd.", "role": "Petitioner"},
            {"name": "Northstar Infra Ltd.", "role": "Respondent"},
        ],
        "orders": [
            _order(
                "ORD-2024-0001-1",
                "2024-03-04",
                "Interim Direction on Interim Injunction",
                "The respondent is directed to maintain the status quo in respect of the disputed escrow account until the next date of hearing.",
            ),
            _order(
                "ORD-2024-0001-2",
                "2025-03-12",
                "Order on Application for Discovery",
                "The petitioner's application for discovery is allowed in part. The respondent shall file an affidavit of documents within four weeks.",
            ),
        ],
        "hearings": [
            _hearing("HRG-2024-0001-1", "2024-03-04", "Admission and interim relief", "Courtroom 12", "Completed", "Hon'ble Ms. Justice Ananya Rao"),
            _hearing("HRG-2024-0001-2", "2024-07-18", "Reply and rejoinder", "Courtroom 12", "Completed", "Hon'ble Ms. Justice Ananya Rao"),
            _hearing("HRG-2024-0001-3", "2025-04-28", "Final arguments", "Courtroom 12", "Scheduled", "Hon'ble Ms. Justice Ananya Rao"),
        ],
    },
    {
        "case_id": "DLHC-2024-0002",
        "case_number": "CS(COMM) 388/2024",
        "title": "Aurelia Botanics LLP v. Verdant Retail Ventures",
        "court": _COURT,
        "jurisdiction": "Delhi",
        "case_type": "Commercial Suit",
        "status": "Evidence",
        "filing_date": "2024-04-02",
        "judge": "Hon'ble Mr. Justice Vikram Sethi",
        "next_hearing_date": "2025-05-09",
        "parties": [
            {"name": "Aurelia Botanics LLP", "role": "Plaintiff"},
            {"name": "Verdant Retail Ventures", "role": "Defendant"},
        ],
        "orders": [
            _order(
                "ORD-2024-0002-1",
                "2024-06-21",
                "Order on Interim Application",
                "The defendant is restrained from using the impugned mark until further orders. Compliance affidavit be filed within two weeks.",
            )
        ],
        "hearings": [
            _hearing("HRG-2024-0002-1", "2024-06-21", "Interim injunction", "Courtroom 8", "Completed", "Hon'ble Mr. Justice Vikram Sethi"),
            _hearing("HRG-2024-0002-2", "2025-05-09", "Cross-examination", "Courtroom 8", "Scheduled", "Hon'ble Mr. Justice Vikram Sethi"),
        ],
    },
    {
        "case_id": "DLHC-2024-0003",
        "case_number": "W.P.(C) 2210/2024",
        "title": "Harbourline Logistics Pvt. Ltd. v. Delhi Port Authority",
        "court": _COURT,
        "jurisdiction": "Delhi",
        "case_type": "Writ Petition (Civil)",
        "status": "Disposed",
        "filing_date": "2024-01-19",
        "judge": "Hon'ble Dr. Justice Meera Kulkarni",
        "next_hearing_date": None,
        "parties": [
            {"name": "Harbourline Logistics Pvt. Ltd.", "role": "Petitioner"},
            {"name": "Delhi Port Authority", "role": "Respondent"},
        ],
        "orders": [
            _order(
                "ORD-2024-0003-1",
                "2024-11-08",
                "Final Judgment",
                "The impugned demand notice is quashed. The respondent shall refund the excess charge within eight weeks with interest at six percent per annum.",
            )
        ],
        "hearings": [
            _hearing("HRG-2024-0003-1", "2024-05-16", "Arguments", "Courtroom 3", "Completed", "Hon'ble Dr. Justice Meera Kulkarni"),
            _hearing("HRG-2024-0003-2", "2024-11-08", "Judgment", "Courtroom 3", "Completed", "Hon'ble Dr. Justice Meera Kulkarni"),
        ],
    },
    {
        "case_id": "DLDC-2024-0101",
        "case_number": "CC/442/2024",
        "title": "Rohan Mehta v. Clearview Home Services",
        "court": _TRIBUNAL,
        "jurisdiction": "Delhi",
        "case_type": "Consumer Complaint",
        "status": "Pending Hearing",
        "filing_date": "2024-08-11",
        "judge": "Ms. Kavita Nair, President",
        "next_hearing_date": "2025-06-02",
        "parties": [
            {"name": "Rohan Mehta", "role": "Complainant"},
            {"name": "Clearview Home Services", "role": "Opposite Party"},
        ],
        "orders": [
            _order(
                "ORD-2024-0101-1",
                "2025-01-15",
                "Order on Maintainability",
                "The complaint is held maintainable. Notice be issued to the opposite party for the next date.",
            )
        ],
        "hearings": [
            _hearing("HRG-2024-0101-1", "2025-01-15", "Maintainability", "Commission Hall 2", "Completed", "Ms. Kavita Nair, President"),
            _hearing("HRG-2024-0101-2", "2025-06-02", "Evidence", "Commission Hall 2", "Scheduled", "Ms. Kavita Nair, President"),
        ],
    },
    {
        "case_id": "DLDC-2024-0102",
        "case_number": "CC/519/2024",
        "title": "Sana Qureshi v. Bluepeak Travels",
        "court": _TRIBUNAL,
        "jurisdiction": "Delhi",
        "case_type": "Consumer Complaint",
        "status": "Evidence",
        "filing_date": "2024-09-27",
        "judge": "Mr. Arjun Bhatia, Member",
        "next_hearing_date": "2025-05-21",
        "parties": [
            {"name": "Sana Qureshi", "role": "Complainant"},
            {"name": "Bluepeak Travels", "role": "Opposite Party"},
        ],
        "orders": [],
        "hearings": [
            _hearing("HRG-2024-0102-1", "2025-02-06", "Filing of evidence", "Commission Hall 1", "Completed", "Mr. Arjun Bhatia, Member"),
            _hearing("HRG-2024-0102-2", "2025-05-21", "Final hearing", "Commission Hall 1", "Scheduled", "Mr. Arjun Bhatia, Member"),
        ],
    },
    {
        "case_id": "DLHC-2024-0004",
        "case_number": "FAO(OS) 77/2024",
        "title": "Crestline Media Network v. Registrar of Publications",
        "court": _COURT,
        "jurisdiction": "Delhi",
        "case_type": "First Appeal",
        "status": "Pending Hearing",
        "filing_date": "2024-05-30",
        "judge": "Hon'ble Mr. Justice Devansh Kapoor",
        "next_hearing_date": "2025-04-30",
        "parties": [
            {"name": "Crestline Media Network", "role": "Appellant"},
            {"name": "Registrar of Publications", "role": "Respondent"},
        ],
        "orders": [
            _order(
                "ORD-2024-0004-1",
                "2024-10-10",
                "Order on Stay",
                "The operation of the impugned order shall remain stayed until the next date of hearing.",
            )
        ],
        "hearings": [
            _hearing("HRG-2024-0004-1", "2024-10-10", "Stay application", "Courtroom 5", "Completed", "Hon'ble Mr. Justice Devansh Kapoor"),
            _hearing("HRG-2024-0004-2", "2025-04-30", "Substantial questions of law", "Courtroom 5", "Scheduled", "Hon'ble Mr. Justice Devansh Kapoor"),
        ],
    },
    {
        "case_id": "DLHC-2024-0005",
        "case_number": "CRL.A. 312/2024",
        "title": "State (NCT of Delhi) v. Imran Sheikh",
        "court": _COURT,
        "jurisdiction": "Delhi",
        "case_type": "Criminal Appeal",
        "status": "Pending Hearing",
        "filing_date": "2024-07-08",
        "judge": "Hon'ble Ms. Justice Leela Fernandes",
        "next_hearing_date": "2025-05-14",
        "parties": [
            {"name": "State (NCT of Delhi)", "role": "Appellant"},
            {"name": "Imran Sheikh", "role": "Respondent"},
        ],
        "orders": [
            _order(
                "ORD-2024-0005-1",
                "2024-12-02",
                "Order on Suspension of Sentence",
                "The sentence is suspended during the pendency of the appeal subject to the appellant furnishing a bail bond.",
            )
        ],
        "hearings": [
            _hearing("HRG-2024-0005-1", "2024-12-02", "Suspension of sentence", "Courtroom 9", "Completed", "Hon'ble Ms. Justice Leela Fernandes"),
            _hearing("HRG-2024-0005-2", "2025-05-14", "Final hearing", "Courtroom 9", "Scheduled", "Hon'ble Ms. Justice Leela Fernandes"),
        ],
    },
    {
        "case_id": "DLHC-2024-0006",
        "case_number": "W.P.(C) 6644/2024",
        "title": "GreenAxis Renewables v. Municipal Energy Board",
        "court": _COURT,
        "jurisdiction": "Delhi",
        "case_type": "Writ Petition (Civil)",
        "status": "Pending Hearing",
        "filing_date": "2024-09-03",
        "judge": "Hon'ble Dr. Justice Meera Kulkarni",
        "next_hearing_date": "2025-06-11",
        "parties": [
            {"name": "GreenAxis Renewables", "role": "Petitioner"},
            {"name": "Municipal Energy Board", "role": "Respondent"},
        ],
        "orders": [],
        "hearings": [
            _hearing("HRG-2024-0006-1", "2024-11-21", "Admission", "Courtroom 3", "Completed", "Hon'ble Dr. Justice Meera Kulkarni"),
            _hearing("HRG-2024-0006-2", "2025-06-11", "Counter affidavit", "Courtroom 3", "Scheduled", "Hon'ble Dr. Justice Meera Kulkarni"),
        ],
    },
    {
        "case_id": "DLHC-2024-0007",
        "case_number": "O.M.P.(I) 115/2024",
        "title": "Kestrel Analytics v. Silvergrove Partners",
        "court": _COURT,
        "jurisdiction": "Delhi",
        "case_type": "Arbitration Petition",
        "status": "Disposed",
        "filing_date": "2024-03-22",
        "judge": "Hon'ble Mr. Justice Vikram Sethi",
        "next_hearing_date": None,
        "parties": [
            {"name": "Kestrel Analytics", "role": "Petitioner"},
            {"name": "Silvergrove Partners", "role": "Respondent"},
        ],
        "orders": [
            _order(
                "ORD-2024-0007-1",
                "2024-08-19",
                "Order Appointing Arbitrator",
                "Justice R. P. Malhotra (Retd.) is appointed as the sole arbitrator. The arbitration shall be conducted under the Delhi International Arbitration Centre rules.",
            )
        ],
        "hearings": [
            _hearing("HRG-2024-0007-1", "2024-08-19", "Appointment of arbitrator", "Courtroom 8", "Completed", "Hon'ble Mr. Justice Vikram Sethi"),
        ],
    },
    {
        "case_id": "DLDC-2024-0103",
        "case_number": "CC/733/2024",
        "title": "Priya Anand v. Horizon Fitness Studio",
        "court": _TRIBUNAL,
        "jurisdiction": "Delhi",
        "case_type": "Consumer Complaint",
        "status": "Pending Hearing",
        "filing_date": "2024-11-05",
        "judge": "Ms. Kavita Nair, President",
        "next_hearing_date": "2025-07-08",
        "parties": [
            {"name": "Priya Anand", "role": "Complainant"},
            {"name": "Horizon Fitness Studio", "role": "Opposite Party"},
        ],
        "orders": [
            _order(
                "ORD-2024-0103-1",
                "2025-02-20",
                "Order on Interim Relief",
                "The opposite party is directed to restore the complainant's membership during the pendency of the complaint.",
            )
        ],
        "hearings": [
            _hearing("HRG-2024-0103-1", "2025-02-20", "Interim relief", "Commission Hall 3", "Completed", "Ms. Kavita Nair, President"),
            _hearing("HRG-2024-0103-2", "2025-07-08", "Evidence", "Commission Hall 3", "Scheduled", "Ms. Kavita Nair, President"),
        ],
    },
    {
        "case_id": "DLHC-2024-0008",
        "case_number": "CS(OS) 910/2024",
        "title": "Lumen Interiors v. Grandview Estates",
        "court": _COURT,
        "jurisdiction": "Delhi",
        "case_type": "Civil Suit",
        "status": "Mediation",
        "filing_date": "2024-10-17",
        "judge": "Hon'ble Mr. Justice Devansh Kapoor",
        "next_hearing_date": "2025-04-22",
        "parties": [
            {"name": "Lumen Interiors", "role": "Plaintiff"},
            {"name": "Grandview Estates", "role": "Defendant"},
        ],
        "orders": [],
        "hearings": [
            _hearing("HRG-2024-0008-1", "2025-01-09", "Reference to mediation", "Mediation Room 2", "Completed", "Hon'ble Mr. Justice Devansh Kapoor"),
            _hearing("HRG-2024-0008-2", "2025-04-22", "Mediation report", "Courtroom 5", "Scheduled", "Hon'ble Mr. Justice Devansh Kapoor"),
        ],
    },
    {
        "case_id": "DLHC-2024-0009",
        "case_number": "W.P.(C) 8890/2024",
        "title": "Mosaic Heritage Trust v. Heritage Conservation Committee",
        "court": _COURT,
        "jurisdiction": "Delhi",
        "case_type": "Writ Petition (Civil)",
        "status": "Pending Hearing",
        "filing_date": "2024-12-01",
        "judge": "Hon'ble Ms. Justice Ananya Rao",
        "next_hearing_date": "2025-05-27",
        "parties": [
            {"name": "Mosaic Heritage Trust", "role": "Petitioner"},
            {"name": "Heritage Conservation Committee", "role": "Respondent"},
        ],
        "orders": [],
        "hearings": [
            _hearing("HRG-2024-0009-1", "2025-03-18", "Admission", "Courtroom 12", "Completed", "Hon'ble Ms. Justice Ananya Rao"),
            _hearing("HRG-2024-0009-2", "2025-05-27", "Reply", "Courtroom 12", "Scheduled", "Hon'ble Ms. Justice Ananya Rao"),
        ],
    },
]

for _case in CASES:
    for _o in _case["orders"]:
        _o["download_endpoint"] = _o["download_endpoint"].replace("__CASE__", _case["case_id"])

CASE_BY_ID: dict[str, dict[str, Any]] = {case["case_id"]: case for case in CASES}


def search_cases(query: str) -> list[dict[str, Any]]:
    """Case-insensitive search across case number, title, court and parties."""

    needle = (query or "").strip().lower()
    if not needle:
        return list(CASES)

    results: list[dict[str, Any]] = []
    for case in CASES:
        haystack = " ".join(
            [
                case["case_id"],
                case["case_number"],
                case["title"],
                case["court"],
                case["case_type"],
                " ".join(party["name"] for party in case["parties"]),
            ]
        ).lower()
        if needle in haystack:
            results.append(case)
    return results


def case_summary(case: dict[str, Any]) -> dict[str, Any]:
    return {
        "case_id": case["case_id"],
        "case_number": case["case_number"],
        "title": case["title"],
        "court": case["court"],
        "case_type": case["case_type"],
        "status": case["status"],
        "filing_date": case["filing_date"],
        "next_hearing_date": case["next_hearing_date"],
    }


_GST_FIXTURE = Path(__file__).resolve().parent.parent / "fixtures" / "gst" / "returns.json"


def load_gst_records() -> list[dict[str, Any]]:
    try:
        with _GST_FIXTURE.open("r", encoding="utf-8") as handle:
            payload = json.load(handle)
        records = payload.get("records", payload) if isinstance(payload, dict) else payload
        if isinstance(records, list):
            return records
    except (OSError, json.JSONDecodeError):
        pass
    return [
        {
            "gstin": "07AABCM1234F1Z5",
            "legal_name": "Meridian Legal Technologies Pvt. Ltd.",
            "trade_name": "Meridian Legal",
            "state": "Delhi",
            "registration_status": "Active",
            "filing_periods": [
                {"period": "2024-11", "return_type": "GSTR-3B", "filed_on": "2024-12-20", "status": "Filed"},
            ],
        }
    ]


GST_RECORDS: list[dict[str, Any]] = load_gst_records()
GST_BY_GSTIN: dict[str, dict[str, Any]] = {record["gstin"]: record for record in GST_RECORDS}
