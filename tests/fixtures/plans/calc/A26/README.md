# calc/A26 — 7.5-hour days, 250 days a year

Spec A26 (§7.5). Used by TO #72.

| Figure | Expected |
|---|---|
| `T1` 5d | Mon 2026-10-05 09:00 → **Fri 2026-10-09 16:30**, 37.5 working hours |
| Cost (Alice 100/h) | 3,750.00 |
| Person-years | 5 / 250 = 0.02 py |

`defaults_used` contains `calendar.working_weekdays` and `calendar.workday_start`, not the two set here.
No problems.
