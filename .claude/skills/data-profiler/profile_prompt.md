# Writing the data profile (for the model)

You have `profile.json` from `run.py` and you have reasoned about the columns it names. Write a
profile a teammate could use to decide how to handle this dataset. Use these sections, in this order:

1. **Overview** — one or two sentences: what this dataset likely *is* (customers? events? a join
   table?), the file and format, rough size (rows × columns). Base the guess on the column names and
   types, not wishful thinking.
2. **Schema** — the columns and their inferred types. Call out the ones that matter: the likely
   **primary key** and any **join keys** (a likely-unique column, or an id that matches another
   table), and anything whose type is surprising.
3. **Data-quality issues** — the flags the profile raised (high null %, constant column, mixed types,
   whitespace, inconsistent casing, outliers). For each, say whether it is a real **blocker** for
   loading/analysis/joining or just cosmetic, and what you'd do about it.
4. **Sensitive columns & recommendations** — every column flagged sensitive, its kind and match rate,
   and the recommendation (**mask / drop / review**). Be explicit: *which columns must be masked or
   dropped before this data goes to any model or third party.* Do **not** print any raw sensitive
   value — refer to columns, counts and the redacted samples only.
5. **Suggested next steps** — 3–5 concrete actions: what to mask first, which keys to confirm, which
   quality issues to clean, and what to ask the customer.

Rules: the deterministic profile is the gate — ground every claim in it, and **never invent a column,
type, or value that is not in the profile**. Prefer "I'm not sure — confirm X" over a confident
guess. Never echo a detected sensitive value; the profile already redacts them and so must you. Keep
it skimmable.
