# calc/defaults — every default

§7.5, D9, D10. Used by TO #72 and #107. No `calendar`, `currency` or `cost_report_unit`.

`defaults_used` = `project.currency` (USD), `project.cost_report_unit` (person_days),
`calendar.hours_per_day` (8), `calendar.working_days_per_year` (220),
`calendar.working_weekdays` (Mon–Fri), `calendar.workday_start` (09:00).

`T1` (1d): Mon 2026-10-05 09:00 → **Mon 2026-10-05 17:00** (a finish on a day boundary is the end of
that working day). Cost 800.00 USD. No problems.
