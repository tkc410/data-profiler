---
name: data-profiler
description: Profile a messy tabular data dump (CSV or JSON) locally — schema, data-quality issues, and a PII/sensitive flag per column with a mask/drop/review recommendation. Use when handed a customer CSV/JSON file and asked to understand an unfamiliar dataset, check data quality, or find PII/sensitive columns before the data goes anywhere (including to a model), or when running /data-profiler on a file.
---

# data-profiler

A forward-deployed engineer is constantly handed a messy data dump from a customer and has to
understand it fast — **without the data leaving the laptop**. This skill reports the facts first
(schema, quality, sensitive columns), then has you (the model) write the judgement on top.

Everything is local. Nothing is uploaded. **Sensitive values are never printed** — the tool reports
counts, a match rate and at most a redacted sample (e.g. `j***@***.test`), and flags each column.

## 1. Run the deterministic profile

Point it at the file:

```
uv run python .claude/skills/data-profiler/run.py <file.csv|file.json> --json > profile.json
```

It reads the file with the standard-library `csv`/`json` modules (no pandas, no network) and prints
JSON: overview (rows, columns, source), a per-column schema (type, null %, distinct/cardinality,
min/max or lengths, redacted samples), data-quality flags (high null %, constant column,
likely-unique key, mixed types, whitespace, inconsistent casing, numeric outliers), and the
sensitive columns — `{column, kind, confidence, match_rate, validator, recommendation}`. The numbers
are reproducible and nothing leaves the machine.

## 2. Read the columns the profile points you to

Do not write the narrative from the JSON alone. Look at the sensitive columns and the quality issues
it names. The profile finds *where* the traps are; your value is saying *what this dataset likely
is*, which columns are join/primary keys, which quality issues block real work, and — above all —
**what must be masked or dropped before the data goes to any model or third party**.

Never echo a raw sensitive value. The samples in the profile are already redacted; keep them that way.

## 3. Write the data profile

Follow `profile_prompt.md`. Keep the section order the tool uses (so it matches the generated
version): overview, schema, data-quality issues, sensitive columns & recommendations, suggested next
steps. Ground every claim in the profile; never invent a column that is not there.

For a quick, model-free version (CI, or when you just want the facts rendered):

```
uv run python .claude/skills/data-profiler/run.py <file> --markdown
```

That uses the built-in narrator (`dataprofiler/narrate.py`). It is deliberately generic; your
written profile should be better because you reasoned about what the columns mean.

## Notes

- `--json` for the raw profile, `--markdown` for the model-free narrative; neither flag prints both.
- CSV and JSON (array of objects) are both accepted; the format is chosen from the file extension.
- Safe to run on a customer file: it only reads the file locally, never writes or sends anything, and
  never surfaces a raw sensitive value.
