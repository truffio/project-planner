# calc/A03 — overlapping tasks at 80% and 50%

Spec A03 (§7.7). Used by TO #77 and #80. Scheduling ignores capacity (D25).

| Task | Alice | Start → finish |
|---|---|---|
| `T-LONG` 5d | 80% | Mon 2026-10-05 09:00 → Fri 2026-10-09 17:00 |
| `T-SHORT` 3d | 50% | Mon 2026-10-05 09:00 → Wed 2026-10-07 17:00 |

Alice's loading: **130%** (overloaded, flagged) Mon 5 – Wed 7, then 80% Thu 8 – Fri 9.
Dates are the dependency-only dates above (nothing levelled). Cost 3,200 + 1,200 = 4,400.00.
No problems (an overload is a flag, not a problem).
