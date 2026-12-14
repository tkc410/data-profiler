"""Per-column PII / sensitive-data detection. No model, no network, standard library only.

A column is flagged by proposing a kind (email, phone, credit-card, SSN, IBAN, IP, name, postal
code, API key, date-of-birth), running a validator over the non-null values, and keeping the kind
whose match rate clears its threshold. Validators are written fresh here (Luhn for cards, a
mod-97 check for IBAN, range checks for SSNs) in the spirit of piishield, but this package is
standalone — it imports nothing from it.

Nothing in here returns a raw value: callers get a kind, a match rate and a validator string, and
the profiler redacts any sample it shows. Detected sensitive values are never echoed.
"""
from __future__ import annotations

import ipaddress
import math
import re
from collections import Counter

# --------------------------------------------------------------------------- validators


def luhn_ok(digits: str) -> bool:
    """The Luhn checksum used by payment-card numbers. Rejects anything non-numeric or too short."""
    if not digits.isdigit() or not 12 <= len(digits) <= 19:
        return False
    total = 0
    for i, ch in enumerate(reversed(digits)):
        d = int(ch)
        if i % 2 == 1:
            d *= 2
            if d > 9:
                d -= 9
        total += d
    return total % 10 == 0


CARD_RE = re.compile(r"^\d(?:[ -]?\d){11,18}$")


def is_card(v: str) -> bool:
    v = v.strip()
    if not CARD_RE.match(v):
        return False
    return luhn_ok(re.sub(r"[ -]", "", v))


SSN_RE = re.compile(r"^(\d{3})-?(\d{2})-?(\d{4})$")


def is_ssn(v: str) -> bool:
    m = SSN_RE.match(v.strip())
    if not m:
        return False
    area, group, serial = m.group(1), m.group(2), m.group(3)
    a = int(area)
    if a == 0 or a == 666 or a >= 900:
        return False
    return group != "00" and serial != "0000"


IBAN_RE = re.compile(r"^[A-Z]{2}\d{2}[A-Z0-9]{10,30}$")
IBAN_LENGTHS = {
    "AD": 24, "AT": 20, "BE": 16, "BG": 22, "CH": 21, "CY": 28, "CZ": 24, "DE": 22, "DK": 18,
    "EE": 20, "ES": 24, "FI": 18, "FR": 27, "GB": 22, "GR": 27, "HR": 21, "HU": 28, "IE": 22,
    "IS": 26, "IT": 27, "LI": 21, "LT": 20, "LU": 20, "LV": 21, "MC": 27, "MT": 31, "NL": 18,
    "NO": 15, "PL": 28, "PT": 25, "RO": 24, "SE": 24, "SI": 19, "SK": 24,
}


def is_iban(v: str) -> bool:
    compact = re.sub(r"\s", "", v.strip()).upper()
    if not IBAN_RE.match(compact):
        return False
    cc = compact[:2]
    if cc not in IBAN_LENGTHS or len(compact) != IBAN_LENGTHS[cc]:
        return False
    rearranged = compact[4:] + compact[:4]
    try:
        num = int("".join(str(int(c, 36)) for c in rearranged))
    except ValueError:
        return False
    return num % 97 == 1


EMAIL_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9._%+-]{0,62}[A-Za-z0-9_%+-])?@"
                      r"(?:[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?\.)+[A-Za-z]{2,24}$")


def is_email(v: str) -> bool:
    return bool(EMAIL_RE.match(v.strip()))


PHONE_RE = re.compile(r"^(?:\+?1[ .-]?)?(?:\(\d{3}\)|\d{3})[ .-]?\d{3}[ .-]?\d{4}$")


def is_phone(v: str) -> bool:
    v = v.strip()
    if not PHONE_RE.match(v):
        return False
    digits = re.sub(r"\D", "", v)
    if len(digits) == 11:
        digits = digits[1:]
    if len(digits) != 10:
        return False
    return digits[0] not in "01" and digits[3] not in "01"


def is_ip(v: str) -> bool:
    try:
        ipaddress.ip_address(v.strip())
        return True
    except ValueError:
        return False


POSTAL_RE = re.compile(r"^\d{5}(?:-\d{4})?$")


def is_postal(v: str) -> bool:
    return bool(POSTAL_RE.match(v.strip()))


API_KEY_PREFIX = re.compile(r"^(?:sk-[A-Za-z0-9_-]{16,}|gh[pousr]_[A-Za-z0-9]{20,}|"
                            r"github_pat_[A-Za-z0-9_]{30,}|AKIA[0-9A-Z]{16}|xox[abposr]-[A-Za-z0-9-]{10,})$")


def _shannon_entropy(s: str) -> float:
    if not s:
        return 0.0
    n = len(s)
    return -sum(c / n * math.log2(c / n) for c in Counter(s).values())


def is_api_key(v: str) -> bool:
    v = v.strip()
    if API_KEY_PREFIX.match(v):
        return True
    if len(v) < 24 or re.search(r"\s", v) or not re.fullmatch(r"[A-Za-z0-9_+/=-]+", v):
        return False
    if re.fullmatch(r"[0-9a-fA-F-]+", v):          # hex / UUID -> hash, not a key
        return False
    up = sum(c.isupper() for c in v)
    lo = sum(c.islower() for c in v)
    dg = sum(c.isdigit() for c in v)
    return up >= 2 and lo >= 2 and dg >= 2 and _shannon_entropy(v) >= 4.0


_DATE_FORMATS = ("%Y-%m-%d", "%Y/%m/%d", "%m/%d/%Y", "%d/%m/%Y", "%m-%d-%Y",
                 "%d-%m-%Y", "%b %d, %Y", "%B %d, %Y", "%d %b %Y", "%Y-%m-%dT%H:%M:%S",
                 "%Y-%m-%d %H:%M:%S")


def parse_date(v: str):
    from datetime import datetime
    s = v.strip()
    if s.endswith("Z"):
        s = s[:-1]
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(s, fmt)
        except ValueError:
            continue
    return None


def is_date(v: str) -> bool:
    return parse_date(v) is not None


NAME_SHAPE = re.compile(r"^[A-Z][a-z'’]+(?:[ -][A-Z][a-z'’]+){0,3}\.?$")


def looks_like_name(v: str) -> bool:
    return bool(NAME_SHAPE.match(v.strip()))


# --------------------------------------------------------------------------- column-name hints

NAME_HINTS = re.compile(r"(?i)(?:^|_)(?:name|first_?name|last_?name|firstname|lastname|"
                        r"first|last|surname|given|middle|fullname|full_name|contact)(?:$|_)")
DOB_HINTS = re.compile(r"(?i)(?:^|_)(?:dob|birth|birthday|birthdate|date_of_birth|bday)(?:$|_)")
POSTAL_HINTS = re.compile(r"(?i)(?:^|_)(?:zip|zipcode|postal|postal_?code|postcode)(?:$|_)")

# kind -> (validator label, base confidence, recommendation, match threshold)
KINDS = {
    "email": ("regex + TLD shape", 0.95, "mask", 0.6),
    "credit_card": ("Luhn checksum + length", 0.99, "drop", 0.6),
    "ssn": ("US SSN pattern + issued-range check", 0.97, "drop", 0.6),
    "iban": ("ISO 13616 length + mod-97 check", 0.98, "mask", 0.6),
    "ip_address": ("inet address parse", 0.9, "mask", 0.6),
    "phone": ("NANP 10-digit + area/exchange rules", 0.85, "mask", 0.6),
    "api_key": ("known key prefix / high entropy", 0.9, "drop", 0.4),
    "postal_code": ("US ZIP shape + column-name hint", 0.6, "review", 0.6),
    "name": ("column-name hint + name-shaped values", 0.6, "review", 0.5),
    "date_of_birth": ("column-name hint + parseable date", 0.75, "mask", 0.6),
}

# Checked in this order; the first kind that clears its threshold wins (strong validators first).
_VALUE_CHECKS = (
    ("email", is_email),
    ("credit_card", is_card),
    ("ssn", is_ssn),
    ("iban", is_iban),
    ("ip_address", is_ip),
    ("phone", is_phone),
    ("api_key", is_api_key),
)


def detect_column(name: str, values: list[str]) -> dict | None:
    """Return a finding dict for the strongest sensitive kind in a column, or None.

    `values` are the non-null, stripped cell values. The returned dict carries counts and a
    match rate only — never a raw value.
    """
    vals = [v for v in values if v != ""]
    n = len(vals)
    if n == 0:
        return None

    best = None  # (score, finding)

    for kind, fn in _VALUE_CHECKS:
        matches = sum(1 for v in vals if fn(v))
        rate = matches / n
        label, conf, rec, thresh = KINDS[kind]
        if rate >= thresh:
            score = rate * conf
            if best is None or score > best[0]:
                best = (score, _finding(name, kind, conf, rate, label, rec))

    # column-name-driven kinds (need a hint plus a supporting value shape)
    if NAME_HINTS.search(name):
        rate = sum(1 for v in vals if looks_like_name(v)) / n
        label, conf, rec, thresh = KINDS["name"]
        if rate >= thresh:
            score = rate * conf + 0.001        # prefer the name reading on a tie with a weak value match
            if best is None or score > best[0]:
                best = (score, _finding(name, "name", conf, rate, label, rec))
    if DOB_HINTS.search(name):
        rate = sum(1 for v in vals if is_date(v)) / n
        label, conf, rec, thresh = KINDS["date_of_birth"]
        if rate >= thresh:
            score = rate * conf + 0.002        # a dob hint outranks a plain date column
            if best is None or score > best[0]:
                best = (score, _finding(name, "date_of_birth", conf, rate, label, rec))
    if POSTAL_HINTS.search(name):
        rate = sum(1 for v in vals if is_postal(v)) / n
        label, conf, rec, thresh = KINDS["postal_code"]
        if rate >= thresh:
            score = rate * conf
            if best is None or score > best[0]:
                best = (score, _finding(name, "postal_code", conf, rate, label, rec))

    return best[1] if best else None


def _finding(column: str, kind: str, confidence: float, match_rate: float, validator: str, rec: str) -> dict:
    return {
        "column": column,
        "kind": kind,
        "confidence": round(confidence, 3),
        "match_rate": round(match_rate, 3),
        "validator": validator,
        "recommendation": rec,
    }
