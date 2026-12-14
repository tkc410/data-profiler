"""Turn the profile dict into a readable Markdown "data profile".

This is the deterministic stand-in used by the browser demo and the tests: it writes the profile
from the facts alone, with no model. In Claude Code the real skill asks the LLM to write a better
narrative (see .claude/skills/data-profiler/profile_prompt.md) once it has read this profile; the
structure and headings are the same so the two are interchangeable.

It never prints a raw sensitive value — the profiler has already redacted them.
"""
from __future__ import annotations

_REC_WORD = {"drop": "drop", "mask": "mask", "review": "review (human)"}


def _fmt(v) -> str:
    if v is None:
        return "—"
    if isinstance(v, float):
        return f"{v:g}"
    return str(v)


def narrate(p: dict) -> str:
    L = []
    L.append(f"# Data profile: `{p['source']}`\n")
    L.append(f"A **{p['format'].upper()}** dataset — {p['rows']:,} rows × {p['columns']} columns. "
             f"{len(p['sensitive'])} column(s) look sensitive; {len(p['quality'])} data-quality issue(s) found.\n")

    L.append("## Schema\n")
    L.append("| Column | Type | Nulls | Distinct | Sensitive | Notes |")
    L.append("|---|---|---|---|---|---|")
    for c in p["schema"]:
        nulls = f"{c['null_count']} ({c['null_pct']:.0%})"
        sens = c["sensitive"]["kind"] if c["sensitive"] else "—"
        notes = []
        if c["type"] in ("integer", "float") and c["min"] is not None:
            notes.append(f"min {_fmt(c['min'])} / max {_fmt(c['max'])}")
        elif c["type"] in ("date", "date_of_birth") and c["min"] is not None:
            notes.append(f"{_fmt(c['min'])} → {_fmt(c['max'])}")
        elif c["min_length"] is not None:
            notes.append(f"len {c['min_length']}–{c['max_length']}")
        if c["samples"]:
            notes.append("e.g. " + ", ".join(_fmt(s) for s in c["samples"][:3]))
        L.append(f"| `{c['name']}` | {c['type']} | {nulls} | {c['distinct_count']} | {sens} | {'; '.join(notes)} |")
    L.append("")

    L.append("## Data-quality issues\n")
    if p["quality"]:
        for q in p["quality"]:
            L.append(f"- `{q['column']}` — **{q['issue']}**: {q['detail']}")
    else:
        L.append("- None detected. The columns are well-formed.")
    L.append("")

    L.append("## Sensitive columns\n")
    if p["sensitive"]:
        L.append("Flagged from the data and column names — values are **not** shown, only counts and a match rate:\n")
        for s in p["sensitive"]:
            L.append(f"- `{s['column']}` — **{s['kind']}** "
                     f"(confidence {s['confidence']:.0%}, matched {s['match_rate']:.0%} of values, "
                     f"via {s['validator']}) → recommend **{_REC_WORD.get(s['recommendation'], s['recommendation'])}**")
    else:
        L.append("- Nothing sensitive found. No PII patterns matched and no column names hinted at personal data.")
    L.append("")

    L.append("## Suggested next steps\n")
    for i, step in enumerate(p["next_steps"], 1):
        L.append(f"{i}. {step}")
    L.append("")
    return "\n".join(L)
