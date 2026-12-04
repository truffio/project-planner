# calc/A18 — a rate change moves costs, not dates

Spec A18 (§7.3). Used by TO #83.

| Task | Start → finish | Cost |
|---|---|---|
| `T1` 5d Alice (100/h) | Mon 2026-10-05 09:00 → Fri 2026-10-09 17:00 | 4,000.00 |
| `T2` 2d Bob (60/h), after T1 | Mon 2026-10-12 09:00 → Tue 2026-10-13 17:00 | 960.00 |
| Project | finish Tue 2026-10-13 17:00 | 4,960.00 |

Edit: Alice `hourly_rate: 120` → T1 4,800.00, project 5,760.00; every date unchanged. No problems.
