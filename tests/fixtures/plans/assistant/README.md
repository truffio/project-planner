# assistant — the plan the assistant talks to

The fixture of the procedures for talking to the plan (epic #259,
`docs/test-procedures-assistant.md`; implementation plan §3.4, M01 #323). It is the house
renovation of the `renovation` fixture, extended with what those procedures name: values of
all four origins, a task with dependents, a person on two tasks, a sprint series with a backlog,
requirements and an assumption, a brief and a request for tender to quote. Format **0.2**.
Tests copy it to a temporary folder before changing anything.

```
plan.yaml                 project, calendar, 5 people, 2 structures, 2 deliverables
wbs/10-preparation.yaml   G-PREP (with the group G-DESIGN at 1.2)
wbs/20-works.yaml         G-WORKS
wbs/30-finishing.yaml     G-FINISH
wbs/40-it.yaml            G-IT, two tasks that nothing else names
sprints.yaml              S-JOBS, weekly carpentry sprints in G-WORKS, one track C
backlog.yaml              E-JOBS with three estimated jobs
requirements.yaml         8 requirements + 1 assumption
register.yaml             2 titles, 1 note, 8 rows; REQ-021 not arranged
brief.md                  the owner's brief, cited as brief.md §n
rfp.md                    a request for tender with five quotable requirements (§2.1–§2.5)
make_large.py             writes the 10,000-task variant (below); not a plan file
```

Calendar: Mon–Fri, 8 h from **08:00**, 220 d/y; holiday Mon 2027-04-05; working Saturday
2027-04-10. Start Mon 2027-03-01. Currency EUR. **No problems, no gaps, no overloads.**

## Schedule (engine-checked)

| WBS | ID | Name | Sizing | People / needs | After | Start → finish | Effort pd | Cost |
|---|---|---|---|---|---|---|---|---|
| 1 | G-PREP | Preparation | | | | 03-01 08:00 → 03-30 16:00 | 6 | 2,880 |
| 1.1 | T-SURVEY | Site survey | 2d | Dan | | 03-01 → 03-02 | 2 | 960 |
| 1.2 | G-DESIGN | Design | | | | 03-03 → 03-05 | 3 | 1,440 |
| 1.2.1 | T-DESIGN | Wiring and bathroom design | 3d | Dan | T-SURVEY | 03-03 → 03-05 | 3 | 1,440 |
| 1.3 | T-PERMIT-APP | Permit application | effort 1d | Dan 50% | T-DESIGN | 03-08 → 03-09 | 1 | 480 |
| 1.4 | T-PERMIT-WAIT | Permit approval wait | 15d | — | T-PERMIT-APP | 03-10 → 03-30 | 0 | 0 |
| 1.5 | M-PERMIT | Permit granted | | | T-PERMIT-WAIT | 03-30 16:00 | | |
| 2 | G-WORKS | Building works | | | | 03-31 08:00 → 04-26 16:00 | 32 | 12,720 |
| 2.1 | T-DEMO | Strip-out and demolition | 3d | Cara | M-PERMIT | 03-31 → 04-02 | 3 | 1,080 |
| 2.2 | T-REWIRE | Electrical rewiring | effort 12d | Ana | T-DEMO | 04-06 → 04-20 | 12 | 5,280 |
| 2.3 | T-PLUMB | Bathroom plumbing | effort 6d | Ben | T-DEMO SS +1d | 04-01 → 04-09 | 6 | 2,400 |
| 2.4 | T-PLASTER | Plastering | 4d | need 2 × Plasterer | T-REWIRE, T-PLUMB | 04-21 → 04-26 | 0 | 0 |
| 2.5 | S-JOBS | Carpentry jobs (series) | 2 sprints of 1w | track C: Cara | T-DEMO | 04-06 → 04-19 | 11 | 3,960 |
| 3 | G-FINISH | Finishing | | | | 04-10 08:00 → 05-05 16:00 | 12.5 | 4,680 |
| 3.1 | T-PAINT | Painting | effort 6d | Eva 100% + Cara 50% | T-PLASTER | 04-27 → 04-30 (4 d) | 6 | 2,000 |
| 3.2 | T-TILES | Bathroom tiling | effort 3d | Ben | T-PLUMB | 04-10 → 04-13 | 3 | 1,200 |
| 3.3 | T-INSTALL | Light fittings and sockets | 2d | Ana | T-PAINT | 05-03 → 05-04 | 2 | 880 |
| 3.4 | T-INSPECT | Electrical inspection | 4h | Dan | T-REWIRE +2d | 04-23 08:00 → 12:00 | 0.5 | 240 |
| 3.5 | T-CLEAN | Final cleaning | 1d | Cara | T-INSTALL, T-TILES | 05-05 | 1 | 360 |
| 3.6 | M-HANDOVER | Handover | | | T-CLEAN, T-INSPECT | 05-05 16:00 | | |
| 4 | G-IT | IT and home network | | | | 04-21 08:00 → 04-22 12:00 | 0 | 0 |
| 4.1 | T-CABLING | Network cabling | 1d | — | T-REWIRE | 04-21 | 0 | 0 |
| 4.2 | T-WIFI | Router and Wi-Fi set-up | 4h | — | T-CABLING | 04-22 08:00 → 12:00 | 0 | 0 |

Project: finish **Wed 2027-05-05 16:00**, working span 48 d, 66 calendar days, effort 50.5 pd,
cost **20,280 EUR**, all complete. Rates: Ana 55, Ben 50, Cara 45, Dan 60, Eva 40 an hour.

- **Critical chain** (computed by hand, TO #269): T-SURVEY → T-DESIGN → T-PERMIT-APP →
  T-PERMIT-WAIT → M-PERMIT → T-DEMO → T-REWIRE → T-PLASTER → T-PAINT → T-INSTALL → T-CLEAN →
  M-HANDOVER, all finish-to-start without lag. Lengthening T-REWIRE by 2d moves the end to Fri
  2027-05-07 16:00; lengthening T-PLUMB by 1d (slack: it ends 04-09, T-PLASTER waits for
  04-20) leaves it unchanged. T-DEMO → T-REWIRE skips the holiday 04-05.
- **Sprints:** S-JOBS starts Tue 04-06 (after T-DEMO, past the holiday). C1 04-06 → 04-12, 6
  working days (with the Saturday shift), capacity 4.8 pd, F-DOORS placed (3 pd); C2 04-13 →
  04-19, capacity 4 pd, F-SHELVES and F-SKIRTING forecast (4 pd): **full**, so any further
  placement in sprint 2 is over capacity (TO #308).
- **People:** Ben is on two tasks, T-PLUMB and T-TILES, one after the other (TO #283, #306);
  assigning him to T-REWIRE overloads him. Ana is on T-REWIRE and T-INSTALL. Cara is on T-DEMO,
  the track C, T-PAINT (50%) and T-CLEAN, never at once. P-ANA is not on T-DESIGN (TO #281).

## Origins

Every kind of origin is present (D59, D67): `owner` (`by: owner`), `source` (with `ref`, from
`brief.md` or `rfp.md`), `proposed` (`by: assistant`, with a note), `confirmed` (`by: owner`).

- **T-REWIRE has four origins** (TO #298): `effort` proposed, `objective` owner, its assignment
  of Ana confirmed, its dependency on T-DEMO source (`brief.md §5`).
- owner: Ben's rate, T-REWIRE's objective, T-PLUMB's dependency, T-PAINT's and T-TILES' effort,
  T-CABLING's and T-WIFI's duration, S-JOBS' sprint length, F-DOORS' estimate, REQ-005.
- source: T-SURVEY, T-DESIGN, T-PERMIT-WAIT, T-INSPECT durations, T-INSPECT's and T-REWIRE's
  dependencies, Ana's rate, D-ELEC-CERT, REQ-001, REQ-002, REQ-012 (brief), REQ-020, REQ-021
  (rfp).
- confirmed: T-PERMIT-APP's and T-PLUMB's effort, Dan's rate, Ana on T-REWIRE, REQ-031.
- none: Eva's rate, T-INSTALL, T-CLEAN, T-PLASTER's need, S-JOBS' focus factor, F-SKIRTING,
  the groups.

**Exactly seven proposed values, of four item kinds** (TO #315, `proposed[]` in WBS order, then
people, backlog, records):

| item | item_kind | field | value |
|---|---|---|---|
| T-DEMO | row | duration | 3d |
| T-REWIRE | row | effort | 12d |
| T-PLASTER | row | duration | 4d |
| P-CARA | person | hourly_rate | 45 |
| F-SHELVES | backlog_item | estimate | 2pd |
| REQ-008 | requirement | item | The rooms shall be pleasant to live in. |
| ASM-001 | requirement | item | The load-bearing walls need no reinforcement. |

The three proposed estimates are all in phase 2 (G-WORKS).

## Requirements

`requirements.yaml`, in this order: REQ-001, REQ-002 (L0 Feature), REQ-005 (L1, owner), REQ-008
(L0, proposed), REQ-012 (L1, **folded `>-`** statement over two lines), REQ-020, REQ-021 (L1
Constraint, from `rfp.md` §2.1 and §2.2; REQ-021 **folded** too), REQ-031 (L1, confirmed; the
highest number, so a new `REQ-` ID after deleting it is REQ-032), ASM-001 (assumption, L0,
proposed). No retired IDs yet.

Register rows (indent): title "From the brief" (0), REQ-001 (1), REQ-012 (2), REQ-005 (2),
REQ-002 (1), REQ-031 (2), REQ-008 (1), ASM-001 (1), title "From the request for tender" (0),
REQ-020 (1), note (1). REQ-021 is not arranged: it is shown after the last row. No columns.

`rfp.md` §2 holds five quotable requirements: §2.1 and §2.2 are REQ-020 and REQ-021; §2.3
(protection), §2.4 (waste) and §2.5 (working hours) are not in the plan yet (TO #284). The
brief gives no durations for phase 3 (§6, TO #274) and says "these figures are confirmed" of
the electrician's rate (§9, TO #292).

## States some procedures set up first

The fixture itself is complete; these procedures change their copy before the steps:

- TO #271 (T-PAINT unsized, T-TILES without people): remove T-PAINT's `effort` and T-TILES'
  `people` (`clear_sizing`, `remove_assignment`). Both tasks then make the end and the cost
  incomplete.
- TO #291 (six proposed estimates in two phases): make three phase-3 estimates proposed
  (`set_sizing` T-PAINT, T-TILES and T-INSTALL with origin proposed), then confirm the three of
  phase 2 (T-DEMO, T-REWIRE, T-PLASTER). The fixture keeps seven proposed values for TO #315.
- TO #275 (`3w`): weeks are not accepted for durations in format 0.2 (`contract/README.md`,
  Weeks); until they are, the procedure uses `15d`.

## Deleting

- G-IT has exactly two dependents, its tasks T-CABLING and T-WIFI; nothing outside G-IT names
  them (TO #300).
- T-TILES has a dependent: T-CLEAN starts after it (TO #273).
- P-BEN is on T-PLUMB and T-TILES (TO #306).

## The 10,000-task variant

`python tests/fixtures/plans/assistant/make_large.py <new folder> [--tasks 10000] [--seed 0]`
copies this fixture and adds `wbs/50-bulk-NNN.yaml` files (phases of ten work packages of ten
tasks, effort or duration, about a third with a proposed estimate) and one person per 25 added
tasks, so that the plan has exactly `--tasks` tasks (milestones not counted). Every work package
starts after M-PERMIT and chains its tasks; one task in seven also starts with an earlier work
package (SS). The fixture's own items are unchanged, so the procedures' IDs work on it. It is
generated, never committed; it loads without problems.
