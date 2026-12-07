"""Adapter behaviour tests against the live synthetic portals."""

from __future__ import annotations

import pytest

from app.adapters.base import AdapterAuthError, AdapterNotFoundError
from app.adapters.registry import build_adapters, close_adapters
from app.config import settings


@pytest.fixture()
def adapters():
    instances = build_adapters(settings)
    yield instances
    close_adapters(instances)


def test_court_adapter_full_flow(adapters):
    court = adapters["court"]
    auth = court.authenticate()
    assert auth["authenticated"] is True
    assert auth["csrf_obtained"] is True

    search = court.search_cases("meridian", 1, 5)
    assert search["pagination"]["total"] >= 1
    first = search["cases"][0]
    assert first["case_id"] and first["case_number"] and first["title"]

    detail = court.get_case(first["case_id"])
    assert detail["provider"] == "court"
    assert detail["parties"]
    assert detail["orders"]

    hearings = court.get_hearings(first["case_id"])
    assert hearings and hearings[0]["hearing_date"]

    document = court.download_order(first["case_id"])
    assert document["content"].startswith(b"%PDF")
    assert document["size_bytes"] == len(document["content"])
    assert document["filename"].endswith(".pdf")


def test_court_adapter_rejects_bad_credentials():
    instances = build_adapters(settings)
    try:
        court = instances["court"]
        court.password = "not-the-password"
        with pytest.raises(AdapterAuthError):
            court.authenticate(force=True)
    finally:
        close_adapters(instances)


def test_court_adapter_missing_case(adapters):
    court = adapters["court"]
    with pytest.raises(AdapterNotFoundError):
        court.get_case("DOES-NOT-EXIST")


def test_gst_adapter_flow(adapters):
    gst = adapters["gst"]
    auth = gst.authenticate()
    assert auth["token_obtained"] is True
    listing = gst.search_records("meridian")
    assert listing["count"] >= 1
    record = gst.get_record(listing["records"][0]["gstin"])
    assert record["provider"] == "gst"
    assert record["filing_periods"]
    with pytest.raises(AdapterNotFoundError):
        gst.get_record("00AAAAA0000A1Z0")


def test_gst_adapter_rejects_bad_client_secret():
    instances = build_adapters(settings)
    try:
        gst = instances["gst"]
        gst.client_secret = "wrong"
        with pytest.raises(AdapterAuthError):
            gst.authenticate(force=True)
    finally:
        close_adapters(instances)


def test_adapter_health_checks(adapters):
    assert adapters["court"].health_check()["reachable"] is True
    assert adapters["gst"].health_check()["reachable"] is True
