# gaps — every gap listed, nothing invented

Used by TO #68, #69, #92, #98. Start Mon 2026-10-05, default calendar.

| Gap | Item | What is missing | Effect |
|---|---|---|---|
| 1 | `T-ORDER` | sizing (no `duration`/`effort`) | no dates (engine `TASK_UNSIZED`) |
| 2 | `T-FIT` | people on an effort task | no dates (engine `TASK_NO_CAPACITY`) |
| 3 | `P-NORATE` (on `T-TILE`) | `hourly_rate` | `T-TILE` cost unknown (engine `COST_MISSING_RATE`) |

Scheduled: `T-MEASURE` Mon 5 Oct 09:00 → 17:00 (480.00); `T-TILE` Tue 6 → Wed 7 Oct 2026 17:00.
Project finish and cost total: **incomplete**. No default duration, person or rate appears anywhere.
No loader problems (gaps are not format problems).
