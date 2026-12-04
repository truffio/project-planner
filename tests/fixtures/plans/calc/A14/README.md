# calc/A14 — self-dependency, unknown ID, three-task loop

Spec A14 (§7.4). Used by TO #67.

Expected reports, each naming every task involved:

| Item | Field | Problem | Fallback |
|---|---|---|---|
| `T-SELF` | `after` | depends on itself (engine code `DEP_SELF`) | dependency left out |
| `T-DANGLING` | `after` | unknown ID `T-UNKNOWN` (`UNKNOWN_REF`) | dependency left out |
| `L1`, `L2`, `L3` | `after` | dependency loop L1 → L2 → L3 → L1 (`DEP_CYCLE`) | the loop's tasks get no valid dates |

`T-OK` is scheduled Mon 2026-10-05 09:00 → 17:00. No completion date is claimed as valid
while the loop's tasks are unscheduled.
