# Changelog

## 0.1.0
- Deterministic profiler for CSV and JSON (array-of-objects): per-column type inference, null and
  cardinality stats, min/max and lengths, and data-quality flags (high null %, constant column,
  likely-unique key, mixed types, whitespace, inconsistent casing, numeric outliers).
- Self-contained PII / sensitive-data detection per column (email, phone, credit-card via Luhn, SSN,
  IBAN, IP, name, postal code, API key, date-of-birth) with a confidence, match rate, validator and a
  mask/drop/review recommendation — and never any raw sensitive value in the output.
- Model-free data-profile narrator, and a Claude Code skill that writes the narrative from the facts.
- Browser view over three bundled sample datasets, with a paste-your-own CSV/JSON box.
