# calc/A17 — nested WBS costs

Spec A17 (§7.3). Used by TO #82. No overloads.

| Node | Start → finish (October 2026) | Effort | Cost |
|---|---|---|---|
| `G1` | Mon 5 09:00 → Wed 7 13:00 | 3.25 pd | 2,200.00 |
| `T1` 2d Alice 100% | Mon 5 09:00 → Tue 6 17:00 | 2 pd | 1,600.00 |
| `G11` | Mon 5 09:00 → Wed 7 13:00 | 1.25 pd | 600.00 |
| `T2` 1d Bob 100% | Mon 5 09:00 → Mon 5 17:00 | 1 pd | 400.00 |
| `T3` 4h Alice 50% | Wed 7 09:00 → Wed 7 13:00 | 0.25 pd | 200.00 |
| `M1` milestone | Tue 6 17:00 | 0 | 0.00 |
| `G2` | Tue 6 09:00 → Thu 8 17:00 | 1.5 pd | 600.00 |
| `T4` 3d Bob 50% | Tue 6 09:00 → Thu 8 17:00 | 1.5 pd | 600.00 |
| Project | finish Thu 8 17:00 | 4.75 pd | **2,800.00** |

`G1` = T1 + T2 + T3 (G11 not counted twice). No problems.
