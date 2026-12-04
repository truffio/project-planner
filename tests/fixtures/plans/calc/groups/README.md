# calc/groups — group roll-ups

§7.1. Used by TO #60. Alice 100/h, Bob 50/h. No overloads.

| Node | Start → finish (October 2026) | Duration | Effort |
|---|---|---|---|
| `G-OUTER` | Mon 5 09:00 → Tue 13 17:00 | 7.00 d | 11 pd |
| `G-A` (two overlapping 5d tasks) | Mon 5 09:00 → Fri 9 17:00 | **5.00 d, not 10** | 10 pd |
| `T1` 5d Alice | Mon 5 → Fri 9 | 5.00 d | 5 pd |
| `T2` 5d Bob | Mon 5 → Fri 9 | 5.00 d | 5 pd |
| `G-B` | Mon 12 09:00 → Tue 13 17:00 | 2.00 d | 1 pd |
| `T3` 2d Alice 50%, after T1 | Mon 12 → Tue 13 | 2.00 d | 1 pd |
| `M-DONE` milestone, after T2, T3 | Tue 13 17:00 | 0 | 0, no loading |

Costs: G-A 6,000.00, G-B 800.00, G-OUTER 6,800.00. No problems.
