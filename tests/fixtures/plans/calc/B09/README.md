# calc/B09 — staffing need first, named people later

B09, D42. Used by TO #78.

As written: `T-CODE` (duration 10d, Mon 2026-10-05 → Fri 2026-10-16 17:00) has one need
`2 × Developer` (proposed by staffing-agent) and **no assignment**. Dev One and Dev Two have no
loading; effort 0, cost 0.00. No problems.

Edit for "after naming people" — add to `T-CODE`:

```yaml
    people:
      - {person: P-DEV1, percent: 60}
      - {person: P-DEV2, percent: 40}
```

Then: assignments 60% (rate 90/h) and 40% (rate 70/h); same dates; effort 10 pd (6 + 4);
cost 48 h × 90 + 32 h × 70 = 4,320.00 + 2,240.00 = 6,560.00.
The need is still shown, distinct from the assignments, and never in a person's loading.
