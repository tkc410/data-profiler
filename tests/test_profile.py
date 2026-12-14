"""Tests for the deterministic profiler, the PII detectors, and the model-free narrator.

Includes the load-bearing check that no raw sensitive value ever appears in the JSON output.
"""
import json
from pathlib import Path

import pytest

from dataprofiler import narrate, profile, profile_file
from dataprofiler.detect import is_card, is_ssn, luhn_ok

ROOT = Path(__file__).resolve().parent.parent
SAMPLES = ROOT / "samples"

# Raw sensitive values that live in customers.csv — none of these may surface in the output.
RAW_SECRETS = [
    "ada.testwood@example.test", "ben.fakeman@example.test",
    "078-05-1120", "219-09-9998", "457-55-5462",
    "(312) 555-0101", "312-555-0102", "312.555.0104",
]


@pytest.fixture(scope="module")
def customers():
    return profile_file(str(SAMPLES / "customers.csv"))


@pytest.fixture(scope="module")
def events():
    return profile_file(str(SAMPLES / "events.json"))


@pytest.fixture(scope="module")
def clean():
    return profile_file(str(SAMPLES / "clean.csv"))


def col(p, name):
    return next(c for c in p["schema"] if c["name"] == name)


# --------------------------------------------------------------------------- type inference

def test_type_inference(customers):
    assert col(customers, "id")["type"] == "integer"
    assert col(customers, "balance")["type"] == "float"
    assert col(customers, "signup_date")["type"] == "date"
    assert col(customers, "email")["type"] == "email"
    assert col(customers, "region")["type"] == "string"


def test_boolean_and_numeric_types(clean):
    assert col(clean, "in_stock")["type"] == "boolean"
    assert col(clean, "units_sold")["type"] == "integer"
    assert col(clean, "unit_price")["type"] == "float"
    assert col(clean, "added_on")["type"] == "date"


# --------------------------------------------------------------------------- stats

def test_overview(customers):
    assert customers["rows"] == 30
    assert customers["columns"] == 11
    assert customers["format"] == "csv"


def test_null_and_cardinality_stats(customers):
    bal = col(customers, "balance")
    assert bal["null_count"] == 3                     # three empty balances
    ident = col(customers, "id")
    assert ident["distinct_count"] == 30 and ident["cardinality"] == 1.0
    country = col(customers, "country")
    assert country["distinct_count"] == 1


def test_numeric_min_max(customers):
    bal = col(customers, "balance")
    assert bal["min"] == -5.0 and bal["max"] == 9999.99


def test_date_min_max(customers):
    d = col(customers, "signup_date")
    assert d["min"] == "2024-01-15" and d["max"] == "2024-06-11"


# --------------------------------------------------------------------------- quality flags

def _issues(p, name):
    return {q["issue"] for q in p["quality"] if q["column"] == name}


def test_constant_column_flagged(customers):
    assert "constant column" in _issues(customers, "country")


def test_candidate_key_flagged(customers):
    assert "likely unique (candidate key)" in _issues(customers, "id")


def test_high_null_rate_flagged(customers):
    assert "high null rate" in _issues(customers, "notes")


def test_whitespace_flagged(customers):
    assert "leading/trailing whitespace" in _issues(customers, "region")


def test_inconsistent_casing_flagged(customers):
    assert "inconsistent casing" in _issues(customers, "region")


def test_numeric_outliers_flagged(customers):
    assert "numeric outliers" in _issues(customers, "balance")   # 9999.99 is an outlier


# --------------------------------------------------------------------------- PII detection

def _sens(p):
    return {s["column"]: s for s in p["sensitive"]}


def test_pii_columns_flagged(customers):
    s = _sens(customers)
    assert s["email"]["kind"] == "email"
    assert s["phone"]["kind"] == "phone"
    assert s["ssn"]["kind"] == "ssn"
    assert s["first_name"]["kind"] == "name" and s["last_name"]["kind"] == "name"


def test_recommendations(customers):
    s = _sens(customers)
    assert s["ssn"]["recommendation"] == "drop"
    assert s["email"]["recommendation"] == "mask"
    assert s["first_name"]["recommendation"] == "review"


def test_card_column_flagged_with_luhn():
    text = "id,card\n1,4111111111111111\n2,5555555555554444\n3,378282246310005\n"
    p = profile(text, "csv")
    s = _sens(p)
    assert s["card"]["kind"] == "credit_card" and "Luhn" in s["card"]["validator"]


def test_ip_column_flagged(events):
    s = _sens(events)
    assert s["ip_address"]["kind"] == "ip_address"


def test_clean_flags_nothing(clean):
    assert clean["sensitive"] == []


def test_luhn_rejects_bad_card():
    assert luhn_ok("4111111111111111") is True
    assert luhn_ok("4111111111111112") is False        # last digit broken
    assert is_card("4111 1111 1111 1111") is True
    assert is_card("1234 5678 9012 3456") is False


def test_ssn_validator_ranges():
    assert is_ssn("078-05-1120") is True
    assert is_ssn("666-12-3456") is False               # area 666 never issued
    assert is_ssn("123-00-4567") is False               # group 00 never issued


# --------------------------------------------------------------------------- no leak

def test_no_raw_sensitive_value_in_output(customers):
    blob = json.dumps(customers, default=str)
    for raw in RAW_SECRETS:
        assert raw not in blob, f"raw sensitive value leaked: {raw}"
    # the full email/ssn/phone columns must carry no raw values anywhere
    email = col(customers, "email")
    assert email["min"] is None and email["max"] is None
    for sample in email["samples"]:
        assert "@***." in sample and "example" not in sample
    ssn = col(customers, "ssn")
    assert all(set(s) <= {"*"} for s in ssn["samples"])


def test_no_raw_value_in_markdown(customers):
    text = narrate(customers)
    for raw in RAW_SECRETS:
        assert raw not in text


# --------------------------------------------------------------------------- JSON profiling + narrator

def test_json_profiling(events):
    assert events["format"] == "json"
    assert events["rows"] == 20
    assert col(events, "event_id")["type"] == "string"
    assert col(events, "user_id")["type"] == "integer"
    assert col(events, "context")["type"] == "string"   # nested object stringified


def test_narrator_is_grounded(customers):
    md = narrate(customers)
    assert md.startswith("# Data profile: `customers.csv`")
    assert "## Schema" in md and "## Sensitive columns" in md and "## Suggested next steps" in md
    assert "{" not in md


def test_profile_rejects_bad_format():
    with pytest.raises(ValueError):
        profile("a,b\n1,2", "xml")


def test_json_must_be_array_of_objects():
    with pytest.raises(ValueError):
        profile('{"a": 1}', "json")
