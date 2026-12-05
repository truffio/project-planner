# renovation — the format guide's complete example

The worked example of `docs/format/guide.md` (TO #44: accepted without any problem). Used by most
viewer and acceptance procedures. Format **0.2** (D53): requirements in `requirements.yaml`, their
arrangement in `register.yaml`, no links on tasks (D49). The same plan in the old layout is the
`legacy-requirements` fixture. Multi-file layout:

```
plan.yaml                 project, calendar (holiday + exception), people, structures, deliverables
wbs/10-preparation.yaml   G-PREP
wbs/20-works.yaml         G-WORKS
wbs/30-finishing.yaml     G-FINISH
requirements.yaml         3 features + 1 assumption (level L0), 5 requirements (level L1)
register.yaml             9 rows: each L0 record with its L1 requirements indented below it
brief.md                  the cited project definition (not a plan file)
```

Calendar: Mon–Fri, 8 h from **08:00**, 220 d/y; holiday Mon 2027-04-05; working Saturday
2027-04-10 (exception). Start Mon 2027-03-01. Currency EUR. **No problems**, no gaps, no overloads.

## Schedule (engine-checked)

| WBS | ID | Name | Sizing | People / needs | Start → finish | Effort | Cost |
|---|---|---|---|---|---|---|---|
| 1 | G-PREP | Preparation | | | Mon 03-01 08:00 → Thu 03-25 16:00 | 3 pd | 1,440.00 |
| 1.1 | T-SURVEY | Site survey | 2d | Dan | 03-01 → 03-02 | 2 | 960.00 |
| 1.2 | T-PERMIT-APP | Permit application | effort 1d | Dan 50% | 03-03 → 03-04 | 1 | 480.00 |
| 1.3 | T-PERMIT-WAIT | Permit approval wait | 15d | — | 03-05 → 03-25 | 0 | 0.00 |
| 1.4 | M-PERMIT | Permit granted | | | 03-25 16:00 | | |
| 2 | G-WORKS | Building works | | | Fri 03-26 08:00 → Wed 04-21 16:00 | 21 pd | 8,760.00 |
| 2.1 | T-DEMO | Strip-out and demolition | 3d | Cara | 03-26 → 03-30 | 3 | 1,080.00 |
| 2.2 | T-REWIRE | Electrical rewiring | effort 12d | Ana | 03-31 → 04-15 | 12 | 5,280.00 |
| 2.3 | T-PLUMB | Bathroom plumbing | effort 6d | Ben | 03-29 → 04-06 (SS +1d on T-DEMO) | 6 | 2,400.00 |
| 2.4 | T-PLASTER | Plastering | 4d | need 2 × Plasterer | 04-16 → 04-21 | 0 | 0.00 |
| 3 | G-FINISH | Finishing | | | Tue 04-20 08:00 → Wed 04-28 16:00 | 7.5 pd | 2,600.00 |
| 3.1 | T-PAINT | Painting | effort 6d | Eva 100% + Cara 50% | 04-22 → 04-27 (4 d) | 6 | 2,000.00 |
| 3.2 | T-INSPECT | Electrical inspection | 4h | Dan | 04-20 08:00 → 12:00 (FS +2d on T-REWIRE) | 0.5 | 240.00 |
| 3.3 | T-CLEAN | Final cleaning | 1d | Cara | 04-28 | 1 | 360.00 |
| 3.4 | M-HANDOVER | Handover | | | 04-28 16:00 | | |

Project: finish **Wed 2027-04-28 16:00**, working span 43 d, elapsed 59 calendar days,
effort 31.5 pd, cost **12,800.00 EUR** (complete). T-REWIRE counts the working Saturday 04-10 and
skips the holiday 04-05.

## Metadata

- Provenance, all three kinds: source (T-SURVEY, T-PERMIT-WAIT, T-INSPECT durations, Ana's rate,
  T-INSPECT's dependency, D-ELEC-CERT), proposed (T-PERMIT-APP, T-DEMO, T-REWIRE, T-PLASTER, T-PAINT,
  T-CLEAN sizing, Cara's rate, T-PLUMB's dependency, T-PLASTER's need), confirmed (T-PLUMB effort,
  Ben's rate, T-PAINT people). Dan's and Eva's rates and the WBS groups carry none.
- Staffing need: T-PLASTER, 2 × Plasterer (proposed by staffing-agent); not anyone's loading.
- Structures (3): `technical` (Trade), `contractual` (Contract lot), `management`. Tags on items,
  inherited from groups: G-PREP → Permits, G-WORKS → Site works.
- Deliverables: D-PERMIT (T-PERMIT-APP, T-PERMIT-WAIT; milestone M-PERMIT, 2027-03-25 16:00),
  D-ELEC-CERT (T-REWIRE, T-INSPECT; milestone M-HANDOVER, 2027-04-28 16:00).
- Requirements (`requirements.yaml`, 9 records in this order): L0-REN-001…003 (level L0,
  requirement type Feature), L0-ASM-001 (`kind: assumption`, L0, other field `affects`),
  L1-ELEC-001, L1-ELEC-002, L1-BATH-001, L1-HEAT-001, L1-FIN-001 (level L1, Functional).
  - Provenance: source `brief.md §2` (L0-REN-001, L0-REN-002, L1-ELEC-001, L1-HEAT-001),
    proposed (L0-REN-003, L1-ELEC-002, L1-FIN-001 by requirements-agent; L0-ASM-001 by
    survey-agent), confirmed (L1-BATH-001 by owner, ref `brief.md §2`).
  - L1-ELEC-001's statement is a folded block (`>-`) over two lines. L1-FIN-001 is vaguely
    worded ("look nice and bright"): accepted, no quality warning.
  - Requirements are objectives: no task names a requirement and nothing is counted as
    covered or uncovered (D48, D49).
- Register (`register.yaml`): no columns, no titles or notes, no retired IDs. Rows in display
  order (indent): L0-REN-001 (0), L1-ELEC-001 (1), L1-ELEC-002 (1), L0-REN-002 (0),
  L1-BATH-001 (1), L1-HEAT-001 (1), L0-REN-003 (0), L1-FIN-001 (1), L0-ASM-001 (0). Every record
  is arranged.
