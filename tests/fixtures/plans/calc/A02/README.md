# calc/A02 — duration fixed, effort follows the allocation

Spec A02 (§7.2). Used by TO #63. Two parallel 5-day duration tasks: one at 50%, one at 100%
(different people, so no overload). Editing `T-HALF` to 100% must not move its dates.

| Task | Allocation | Start → finish | Duration | Effort | Cost |
|---|---|---|---|---|---|
| `T-HALF` | Alice 50% | Mon 2026-10-05 09:00 → Fri 2026-10-09 17:00 | 5.00 d | 2.5 pd (20 h) | 2,000.00 |
| `T-FULL` | Bob 100% | Mon 2026-10-05 09:00 → Fri 2026-10-09 17:00 | 5.00 d | 5 pd (40 h) | 4,000.00 |

After editing `T-HALF` to `percent: 100`: same dates, effort 5 pd, cost 4,000.00. No problems.
