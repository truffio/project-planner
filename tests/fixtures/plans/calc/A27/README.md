# calc/A27 — impossible calendar

Spec A27 (§7.5, D35). Used by TO #73.

Expected problems (both reported, in `plan.yaml`, field named):

| Field | Value | Fallback |
|---|---|---|
| `calendar.hours_per_day` | 25 (must be > 0 and ≤ 24) | default used (8) |
| `calendar.working_weekdays` | `[]` (at least one weekday) | default used (Mon–Fri) |

The plan is still shown with the default calendar: `T1` Mon 2026-10-05 09:00 → Fri 2026-10-09 17:00,
cost 4,000.00. Both fields are in `defaults_used`.
