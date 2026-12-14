"""Deterministic profile of a tabular file: the facts an engineer wants about a customer data dump.

No network, no LLM, standard library only (`csv` and `json`) — so it runs the same in the browser
via Pyodide and nothing leaves the machine. Given a CSV or JSON-array-of-objects file (or that text
directly) it returns a plain dict: overview, a per-column schema with types and stats, data-quality
issues, and a PII/sensitive flag per column with a recommendation.

Sensitive values are never returned. For a column flagged sensitive, the min/max and the sample
values are redacted; only counts, lengths and a match rate survive.
"""
from __future__ import annotations

import csv
import io
import json
from collections import Counter

from dataprofiler.detect import detect_column, parse_date

NUMERIC = {"integer", "float"}
BOOL_WORDS = {"true", "false", "yes", "no", "t", "f", "y", "n"}
_INT_CHARS = set("+-0123456789")


def _is_integer(v: str) -> bool:
    return len(v) > 0 and set(v) <= _INT_CHARS and v.lstrip("+-").isdigit()


def _is_float(v: str) -> bool:
    try:
        float(v)
        return True
    except ValueError:
        return False


def _classify(v: str) -> str:
    """Primitive type of a single non-empty cell value."""
    low = v.lower()
    if low in BOOL_WORDS:
        return "boolean"
    if _is_integer(v):
        return "integer"
    if _is_float(v):
        return "float"
    if parse_date(v) is not None:
        return "date"
    from dataprofiler.detect import is_email
    if is_email(v):
        return "email"
    return "string"


def _column_type(kinds: Counter) -> tuple[str, bool]:
    """Collapse the per-value kinds into one column type, and say whether the column is mixed."""
    present = set(kinds)
    if not present:
        return "empty", False
    merged = {("number" if k in NUMERIC else k) for k in present}
    mixed = len(merged) > 1
    if present <= {"integer"}:
        return "integer", False
    if present <= {"integer", "float"}:
        return "float", False
    dominant = kinds.most_common(1)[0][0]
    return dominant, mixed


# --------------------------------------------------------------------------- redaction


def _redact(kind: str, value: str) -> str:
    """A safe, lossy preview of a sensitive value: enough to recognise the shape, not the value."""
    value = value.strip()
    if kind == "email" and "@" in value:
        local, _, domain = value.partition("@")
        tld = domain.rsplit(".", 1)[-1] if "." in domain else "***"
        head = local[0] if local else "*"
        return f"{head}***@***.{tld}"
    if kind in ("credit_card", "ssn", "iban", "api_key"):
        return "*" * 8
    if kind in ("phone", "ip_address", "postal_code"):
        return (value[0] if value else "*") + "***"
    if kind in ("name", "date_of_birth"):
        return (value[0] if value else "*") + "***"
    return "***"


# --------------------------------------------------------------------------- loading


def _load_csv(text: str) -> tuple[list[str], list[list[str]]]:
    reader = csv.reader(io.StringIO(text))
    rows = list(reader)
    if not rows:
        raise ValueError("empty CSV: no header row")
    header = [h.strip() for h in rows[0]]
    body = rows[1:]
    width = len(header)
    norm = [(r + [""] * width)[:width] for r in body]
    return header, norm


def _cell(value) -> str | None:
    """Normalise a JSON value into the string form the profiler works with (None stays None)."""
    if value is None:
        return None
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return repr(value) if isinstance(value, float) else str(value)
    if isinstance(value, str):
        return value
    return json.dumps(value, separators=(",", ":"), sort_keys=True)


def _load_json(text: str) -> tuple[list[str], list[list]]:
    data = json.loads(text)
    if not isinstance(data, list) or not data or not all(isinstance(r, dict) for r in data):
        raise ValueError("JSON must be a non-empty array of objects")
    header: list[str] = []
    seen = set()
    for row in data:
        for k in row:
            if k not in seen:
                seen.add(k)
                header.append(k)
    body = [[_cell(row.get(k)) for k in header] for row in data]
    return header, body


# --------------------------------------------------------------------------- column profiling


def _profile_column(name: str, raw_cells: list) -> dict:
    total = len(raw_cells)
    # None (JSON null) or whitespace-only -> null/empty
    def is_null(c):
        return c is None or (isinstance(c, str) and c.strip() == "")

    nulls = sum(1 for c in raw_cells if is_null(c))
    present_raw = [c for c in raw_cells if not is_null(c)]
    stripped = [c.strip() for c in present_raw]
    non_null = len(stripped)

    kinds = Counter(_classify(v) for v in stripped)
    ctype, mixed = _column_type(kinds)

    distinct = sorted(set(stripped))
    distinct_count = len(distinct)
    cardinality = round(distinct_count / non_null, 3) if non_null else 0.0

    col = {
        "name": name,
        "type": ctype,
        "count": total,
        "non_null": non_null,
        "null_count": nulls,
        "null_pct": round(nulls / total, 3) if total else 0.0,
        "distinct_count": distinct_count,
        "cardinality": cardinality,
        "min": None, "max": None,
        "min_length": None, "max_length": None,
        "samples": [],
        "flags": [],
        "sensitive": None,
    }

    if non_null:
        lengths = [len(v) for v in stripped]
        col["min_length"] = min(lengths)
        col["max_length"] = max(lengths)
        if ctype in NUMERIC:
            nums = [float(v) for v in stripped if _is_float(v)]
            if nums:
                col["min"] = min(nums)
                col["max"] = max(nums)
        elif ctype in ("date", "date_of_birth"):
            dates = [(parse_date(v), v) for v in stripped]
            dates = [d for d in dates if d[0] is not None]
            if dates:
                col["min"] = min(dates)[1]
                col["max"] = max(dates)[1]

    # sensitive detection, then quality flags, then redact if sensitive
    col["sensitive"] = detect_column(name, stripped)
    col["flags"] = _quality_flags(col, kinds, mixed, present_raw, stripped, distinct)

    if col["sensitive"]:
        col["samples"] = [_redact(col["sensitive"]["kind"], v) for v in distinct[:4]]
        col["min"] = col["max"] = None       # never expose the extreme raw values of a sensitive column
    else:
        col["samples"] = distinct[:5]
    return col


def _quality_flags(col, kinds, mixed, present_raw, stripped, distinct) -> list[dict]:
    flags = []
    total, non_null = col["count"], col["non_null"]

    if col["null_pct"] >= 0.5 and non_null < total:
        flags.append({"issue": "high null rate", "detail": f"{col['null_count']}/{total} values empty ({col['null_pct']:.0%})"})
    if non_null and col["distinct_count"] == 1:
        flags.append({"issue": "constant column", "detail": "a single distinct value"})
    if non_null > 1 and col["distinct_count"] == non_null and non_null >= 0.9 * total:
        flags.append({"issue": "likely unique (candidate key)", "detail": "every value distinct"})
    if mixed:
        kinds_str = ", ".join(f"{k}×{n}" for k, n in kinds.most_common())
        flags.append({"issue": "mixed types", "detail": kinds_str})
    if any(isinstance(c, str) and c != c.strip() for c in present_raw):
        n = sum(1 for c in present_raw if isinstance(c, str) and c != c.strip())
        flags.append({"issue": "leading/trailing whitespace", "detail": f"{n} value(s) padded"})
    # inconsistent casing: the same value appears under more than one capitalisation
    if col["type"] in ("string", "boolean"):
        lowered = Counter(v.lower() for v in distinct)
        clashes = [v for v, c in lowered.items() if c > 1]
        if clashes:
            flags.append({"issue": "inconsistent casing", "detail": f"{len(clashes)} value(s) vary only by case"})
    # numeric outliers via a simple IQR fence
    if col["type"] in NUMERIC and non_null >= 4:
        nums = sorted(float(v) for v in stripped if _is_float(v))
        out = _iqr_outliers(nums)
        if out:
            flags.append({"issue": "numeric outliers", "detail": f"{out} value(s) outside the 1.5×IQR fence"})
    return flags


def _percentile(sorted_nums: list[float], q: float) -> float:
    if not sorted_nums:
        return 0.0
    pos = q * (len(sorted_nums) - 1)
    lo = int(pos)
    hi = min(lo + 1, len(sorted_nums) - 1)
    frac = pos - lo
    return sorted_nums[lo] * (1 - frac) + sorted_nums[hi] * frac


def _iqr_outliers(sorted_nums: list[float]) -> int:
    q1 = _percentile(sorted_nums, 0.25)
    q3 = _percentile(sorted_nums, 0.75)
    iqr = q3 - q1
    if iqr == 0:
        return 0
    lo, hi = q1 - 1.5 * iqr, q3 + 1.5 * iqr
    return sum(1 for n in sorted_nums if n < lo or n > hi)


# --------------------------------------------------------------------------- top level


def profile(text: str, fmt: str = "csv", source: str = "(input)") -> dict:
    """Profile tabular `text` as CSV or JSON array-of-objects. Returns a plain, JSON-safe dict."""
    fmt = (fmt or "csv").lower()
    if fmt == "csv":
        header, body = _load_csv(text)
    elif fmt == "json":
        header, body = _load_json(text)
    else:
        raise ValueError("format must be 'csv' or 'json'")

    columns = []
    for i, name in enumerate(header):
        cells = [row[i] for row in body]
        columns.append(_profile_column(name or f"column_{i + 1}", cells))

    quality = [{"column": c["name"], **f} for c in columns for f in c["flags"]]
    sensitive = [c["sensitive"] for c in columns if c["sensitive"]]

    return {
        "source": source,
        "format": fmt,
        "rows": len(body),
        "columns": len(header),
        "schema": columns,
        "quality": quality,
        "sensitive": sensitive,
        "next_steps": _next_steps(columns, sensitive, quality),
    }


def profile_file(path: str) -> dict:
    """Profile a CSV or JSON file on disk, choosing the format from the extension."""
    import os
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    fmt = "json" if path.lower().endswith(".json") else "csv"
    return profile(text, fmt, source=os.path.basename(path))


def _next_steps(columns, sensitive, quality) -> list[str]:
    steps = []
    to_mask = [s["column"] for s in sensitive if s["recommendation"] in ("mask", "drop")]
    if to_mask:
        shown = ", ".join(f"`{c}`" for c in to_mask)
        steps.append(f"Mask or drop {len(to_mask)} sensitive column(s) before sending this anywhere "
                     f"(including to any model): {shown}.")
    review = [s["column"] for s in sensitive if s["recommendation"] == "review"]
    if review:
        steps.append("Have a human review " + ", ".join(f"`{c}`" for c in review) +
                     " — flagged as possibly personal, lower confidence.")
    keys = [c["name"] for c in columns if any(f["issue"].startswith("likely unique") for f in c["flags"])]
    if keys:
        steps.append("Likely join/primary keys: " + ", ".join(f"`{c}`" for c in keys) +
                     " — confirm before using them to join datasets.")
    if any(f["issue"] == "high null rate" for f in quality):
        steps.append("Decide how to handle the high-null columns (impute, drop, or treat empty as a category).")
    if any(f["issue"] in ("mixed types", "leading/trailing whitespace", "inconsistent casing") for f in quality):
        steps.append("Clean up whitespace, casing and mixed-type columns before loading or analysis.")
    steps.append("Confirm with the customer what each column means and which are authoritative.")
    return steps


if __name__ == "__main__":
    import sys
    print(json.dumps(profile_file(sys.argv[1]), indent=2, default=str))
