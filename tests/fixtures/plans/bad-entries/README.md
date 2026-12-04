# bad-entries — unusable entries never hide the plan (B13, D35)

Used by TO #50, #52, #110, #111. Exactly **two** problems, both in `plan.yaml`:

| Line | Item | Field | Code | Fallback |
|---|---|---|---|---|
| 6 | — (calendar) | `hours_per_day` | engine `CAL_HOURS_PER_DAY_RANGE` (25 is not in (0, 24]) | default used (8) |
| 22 | `T-INSULATE` | `after` | `UNKNOWN_REF` (`T-SURVEY`) | left out (that dependency only) |

With the defaults: `T-CLEAR` Mon 2026-10-05 09:00 → 17:00; `T-INSULATE` (effort 4d, Alice and
Bob 100%) Tue 6 → Wed 7 Oct 17:00; `M-DONE` Wed 2026-10-07 17:00. Cost: T-CLEAR 320.00,
T-INSULATE 16 h × 50 + 16 h × 40 = 1,440.00, total 1,760.00.
The viewer's status chip counts 2 items not shown; results are marked as built without them.
