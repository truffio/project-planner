# calc/A05 — the four dependency types with +2d and −1d lags

Spec A05 (§7.4). Used by TO #66. `P0` (2d) → `P` (2d) puts `P` on Wed 2026-10-07 09:00 → Thu 2026-10-08 17:00.
Each `S-*` task lasts 1d and depends on `P`. No people.

| Task | Dependency | Start → finish (October 2026) |
|---|---|---|
| `S-FS-PLUS` | FS +2d | Tue 13 09:00 → Tue 13 17:00 |
| `S-FS-MINUS` | FS −1d | Thu 8 09:00 → Thu 8 17:00 |
| `S-SS-PLUS` | SS +2d | Fri 9 09:00 → Fri 9 17:00 |
| `S-SS-MINUS` | SS −1d | Tue 6 09:00 → Tue 6 17:00 |
| `S-FF-PLUS` | FF +2d | Mon 12 09:00 → Mon 12 17:00 |
| `S-FF-MINUS` | FF −1d | Wed 7 09:00 → Wed 7 17:00 |
| `S-SF-PLUS` | SF +2d | Thu 8 09:00 → Thu 8 17:00 |
| `S-SF-MINUS` | SF −1d | Mon 5 09:00 → Mon 5 17:00 |
| `S-SS-CLAMP` | SS −3d (would be before the start) | Mon 5 09:00 → Mon 5 17:00 (clamped to the project start) |

Project finish Tue 2026-10-13 17:00. No problems.
