# data-profiler

A fast **profile of a messy data dump** — the tool a forward-deployed engineer reaches for when a
customer hands over a CSV or JSON file and asks "what is this?" It answers: *what are the columns and
their types, how good is the data, and — before anything leaves the laptop — which columns hold PII
or secrets that must be masked or dropped?*

**Everything is local. Nothing is uploaded. Sensitive values are never printed** — the profiler
reports counts, a match rate, and at most a redacted sample (`j***@***.test`), and flags each column.

- **Deterministic profile** (`dataprofiler/profile.py`): per-column type inference (integer, float,
  boolean, date, email, string), null/empty counts, distinct count & cardinality, min/max or
  min/max length, a few redacted samples, and data-quality flags (high null %, constant column,
  likely-unique candidate key, mixed types, leading/trailing whitespace, inconsistent casing,
  numeric IQR outliers). Standard library only (`csv` and `json`) — no pandas, no numpy, no network —
  so it is safe to run on a customer file and gives the same numbers every time.
- **PII / sensitive detection** (`dataprofiler/detect.py`): email, phone, credit-card (Luhn), SSN
  (US pattern + issued-range check), IBAN (mod-97), IP address, name (column-name hint + value
  shape), postal code, API key, date-of-birth. Each flagged column reports
  `{column, kind, confidence, match_rate, validator, recommendation}` where the recommendation is
  **mask**, **drop** or **review**. Detected values are never echoed.
- **Claude Code skill** (`.claude/skills/data-profiler/`): runs the profile, then has the model read
  the columns it points to and write the narrative — what the dataset likely is, the join keys, the
  quality blockers, and what must be masked before use. The deterministic profile is the gate.
- **Browser view** (`ui/`): profiles the three bundled sample datasets, or paste your own CSV/JSON,
  so you can see the output with no setup.

Requirements: Python 3.11+ and `uv` (it creates the virtualenv on first run). No runtime
dependencies — standard library only. `pytest` is the only dev dependency.

## Use it

```
# in Claude Code: /data-profiler <file>, or directly:
uv run python .claude/skills/data-profiler/run.py <file.csv|file.json> --markdown   # model-free profile
uv run python .claude/skills/data-profiler/run.py <file.csv|file.json> --json       # raw profile

make test                # unit tests
make profile-customers   # profile the sample customer CSV (flags the PII columns)
make profile-clean       # profile the tidy CSV (nothing sensitive found)
make ui                  # browser view at http://127.0.0.1:8773
```

## Samples

All fake — clearly synthetic names, `example.test` emails, documentation-range IP addresses, and
documented test card numbers. No real PII, no real secrets.

- `samples/customers.csv` — ~30 customer rows (names, emails, phones, SSNs, a balance, a constant
  country column) with deliberate quality issues: nulls, whitespace, inconsistent casing, an outlier.
- `samples/events.json` — product events with timestamps, device ids, IP addresses, and a nested
  `context` object.
- `samples/clean.csv` — a tidy product table with no PII, to show the "nothing sensitive found" path.

## What it is not

It reads a file; it does not run it, change it, or send it anywhere. It never prints a detected
sensitive value — only counts, a match rate and redacted samples. The narrative from `--markdown` is
deliberately generic; the skill's model-written profile is better because it reasons about what the
columns mean. It is a triage tool, not a compliance product: a human still decides what to mask.

MIT licensed.
