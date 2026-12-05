# sprints — sprint series, tracks, capacity, placements and forecast (B11, B12)

Used by TO #96, #113–#128. Files: `plan.yaml` (project, holiday, people), `wbs/10-inception.yaml`,
`wbs/20-development.yaml` (empty group `G-DEV` holding the series), `wbs/30-release.yaml`,
`backlog.yaml`, `sprints.yaml`, `requirements.yaml` (two features) and `register.yaml`, plus
`rfp.md` (cited source; not a plan file). Format **0.2**. It has data for every view: WBS and
Gantt, loading, team loading (with a need), requirements and the sprint board.
Default calendar (Mon–Fri, 8 h from 09:00) with a holiday on Thu **2027-05-06**. Start Mon 2027-03-01.

## WBS before and after the series

| Item | Dates |
|---|---|
| `T-WORKSHOP` 5d (Priya) | Mon 2027-03-01 09:00 → Fri 2027-03-05 17:00 |
| `M-BACKLOG` | Fri 2027-03-05 17:00 |
| Series `DEV` (after `M-BACKLOG`) | Mon 2027-03-08 09:00 → **Fri 2027-06-11 17:00** |
| `T-INTEGRATION` 10d, after `DEV` (its end) | **Mon 2027-06-14 09:00** → Fri 2027-06-25 17:00 |
| `T-ACCEPT` 5d (Priya + need 2 × Business user) | Mon 2027-06-28 09:00 → Fri 2027-07-02 17:00 |
| `M-GOLIVE` | Fri 2027-07-02 17:00 |

## Series `DEV`

2-week sprints (`sprint_length: 2w`), focus factor 0.8, two tracks starting together:

| Track | Team | Capacity per sprint | Sprint with the holiday (5) |
|---|---|---|---|
| `A` Portal team | Arun, Alba, Amir, 100% each (3 FTE) | 3 × 10 d = 30 pd × 0.8 = **24 pd** | 3 × 9 × 0.8 = 21.6 pd |
| `B` Back-office team | Bea, Bruno, 100% each (2 FTE) | 2 × 10 d = 20 pd × 0.8 = **16 pd** | 2 × 9 × 0.8 = 14.4 pd |

Sprint *n* of either track runs Mon 2027-03-08 + 14 × (n − 1) days to the Friday of the next week
(each 10 working days, no gaps; sprint 5, 3–14 May, has 9).

## Backlog

40 items: 2 epics, 6 features, 32 sub-features (estimated leaves). Total **274 pd**
(track A 164.5 pd, track B 109.5 pd). Estimates are entered in `pd` and in `h` (`84h` = 10.5 pd,
`64h` = 8 pd, `44h` = 5.5 pd). Provenance: 4 from source (`rfp.md §4`), 28 proposed by tech-lead-agent.

| Epic (track) | Feature | Total |
|---|---|---|
| `E-PORTAL` (A) 164.5 | `F-ACCOUNT` (6 sub-features) | 72.5 pd |
| | `F-BOOKING` (6) | 44 pd |
| | `F-PAYMENT` (6) | 48 pd |
| `E-OPS` (B) 109.5 | `F-SCHED` (5) | 40 pd |
| | `F-REPORTS` (5) | 37.5 pd |
| | `F-ADMIN` (4) | 32 pd |

## Loads (B11) and forecast (B12)

Explicit placements: A1 = SF-A01 + SF-A02, A2 = SF-A03 + SF-A04, A3 = SF-A05 + SF-A06. The rest is
forecast in backlog order, each item into its epic's track (same result with next-fit or first-fit):

| Sprint | Load / capacity | State |
|---|---|---|
| A1 | 22 / 24 | room for 2 pd |
| A2 | 24 / 24 | full |
| A3 | 26.5 / 24 | **over capacity** |
| A4 (forecast) | 24 / 24: SF-A07, A08, A09 | full |
| A5 (forecast) | 20 / 21.6: SF-A10, A11, A12 | room for 1.6 pd |
| A6 (forecast) | 24 / 24: SF-A13, A14, A15 | full |
| A7 (forecast) | 24 / 24: SF-A16, A17, A18 | full |
| B1–B4 (forecast) | 16 / 16 each: SF-B01…B08, two per sprint | full |
| B5 (forecast) | 13.5 / 14.4: SF-B09, B10 | room for 0.9 pd |
| B6, B7 (forecast) | 16 / 16 each: SF-B11…B14 | full |

Sprints needed: **7 on track A, 7 on track B**. Development (series) end: **Fri 2027-06-11 17:00**.

## Variants made by tests

- Growth (TO #119, #125): add 24 pd on track A (e.g. three 8 pd sub-features at the end of
  `F-PAYMENT`) → A8 (Mon 2027-06-14 → Fri 2027-06-25), series end Fri 2027-06-25,
  `T-INTEGRATION` Mon 2027-06-28 → Fri 2027-07-09, `T-ACCEPT` → Fri 2027-07-16, `M-GOLIVE`
  Fri 2027-07-16 17:00 (everything 10 working days later).
- Unestimated item (TO #116): remove one `estimate` → flagged, excluded from totals.
- Track without people (TO #121): `members: []` → no capacity, flagged.
- Placed twice (TO #123): add SF-A04 to `B3` → `MULTIPLE_PLACEMENTS`, counted in neither sprint.

Requirements (`requirements.yaml`): L0-BOOK-001 (level L0, Feature, source `rfp.md §4`,
Approved) and L0-BOOK-002 (L0, Feature, proposed by requirements-agent, Draft). The register
(`register.yaml`) lists both, unindented, with no columns. No task names a requirement (D49).

No problems as written.
