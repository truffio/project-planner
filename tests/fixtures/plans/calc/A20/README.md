# calc/A20 — missing rate

Spec A20 (§7.3). Used by TO #84. Bob has no `hourly_rate`.

| Figure | Expected |
|---|---|
| `T1` (2d, Alice 100/h) | Mon 5 → Tue 6 Oct 2026, 1,600.00 |
| `T2` (1d, Bob, no rate) | Mon 5 Oct 2026, cost unknown (incomplete) |
| Project cost | **incomplete**, missing rate of `P-BOB` named (engine `COST_MISSING_RATE`); dates complete |

Variant: Bob `hourly_rate: 0` → T2 costs 0.00, project 1,600.00, complete, no warning.
No loader problem (a missing rate is a gap, not a format problem).
