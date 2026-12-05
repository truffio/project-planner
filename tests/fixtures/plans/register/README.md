# register — the requirements register of screen S8 (format 0.2)

The S8 example content (`docs/ui/ui-proposal.md`, `docs/ui/wireframes/register-pc.svg`) as a plan:
the Northgate Library renovation. Used by the register procedures TO #174–#207
(`docs/test-procedures-register.md`). Format **0.2** (D53).

```
plan.yaml           format "0.2" and the project only (NORTHGATE, start Mon 2027-03-01; no WBS)
requirements.yaml   43 records: 41 requirements and 2 assumptions (ASM-001, ASM-002)
register.yaml       2 columns, 47 rows (41 requirement rows, 5 titles, 1 note), 4 retired IDs
```

Both YAML files hold comments and blank lines between groups (TO #191). Expected: **no problems**
(`planner check` prints `No problems found.`). The plan has no tasks, so nothing is scheduled.

## Records (`requirements.yaml`, in file order)

| IDs | Kind | Level | Requirement type | Provenance | Status |
|---|---|---|---|---|---|
| COM-001…COM-003 | requirement | L0 | Constraint | source `RFT-2026-114 §2.x` | Approved |
| PRJ-001…PRJ-005, PRJ-010 | requirement | L0 | Constraint | source `RFT-2026-114 §4.x` | Approved |
| ASM-001 | assumption | L0 | — | proposed by requirements-agent | Open |
| TEC-001…TEC-030 | requirement | L1 | Constraint, Safety, Functional, Performance, Interface | source `RFT-2026-114 §5.x` or `design-brief.md §n` | Approved or Draft |
| ASM-002 | assumption | L1 | — | proposed by requirements-agent (with a note) | Open |
| TEC-031, TEC-032 | requirement | L1 | Safety, Performance | proposed by requirements-agent | Draft |

- **PRJ-004** (the S8 details panel): level L0, requirement type Constraint, statement "Phase A
  shall be complete within six weeks of contract award." (a folded `>-` block), source
  `RFT-2026-114 §4.2`, status Approved, no rationale.
- TEC-013: "Every study desk shall have a power outlet." TEC-012: "The entrance shall be
  step-free." TEC-004's statement is a folded block over two lines.
- Rationale on PRJ-002 and ASM-001. Other field `verification: Inspection` on TEC-001 and
  TEC-002 (kept and shown as written). Every record has a level.
- No ID is written twice; there are no gaps in COM and TEC; PRJ-006…PRJ-009 are retired.

## Register (`register.yaml`)

Columns, in order: `origin` (*Origin*), `category` (*Category*). Origin values used: **RFT** and
**Design** only; Category values: Commercial, Project, Technical (TO #207).

| Index | Line | Kind | Indent | ID or text | Origin | Category |
|---|---|---|---|---|---|---|
| 0 | 9 | title | 0 | Commercial | RFT | |
| 1 | 10 | req | 1 | COM-001 | RFT | Commercial |
| 2 | 11 | req | 1 | COM-002 | RFT | Commercial |
| 3 | 12 | note | 1 | Clarify the retention percentage with the city before bidding. | | |
| 4 | 13 | req | 1 | COM-003 | RFT | Commercial |
| 5 | 16 | title | 0 | Project | RFT | |
| 6–8 | 17–19 | req | 1 | PRJ-001, PRJ-002, PRJ-003 | RFT | Project |
| 9 | 20 | title | 1 | Schedule | | |
| 10 | 21 | req | 2 | PRJ-004 | RFT | Project |
| 11 | 22 | req | 2 | PRJ-005 | RFT | Project |
| 12 | 23 | req | 1 | PRJ-010 | RFT | Project |
| 13 | 24 | req | 1 | ASM-001 (assumption) | | Project |
| 14 | 27 | title | 0 | Technical | | |
| 15–19 | 28–32 | req | 1 | TEC-001…TEC-005 | RFT | Technical |
| 20 | 33 | title | 1 | Reading room | | |
| 21–26 | 34–39 | req | 2 | TEC-006…TEC-011 (the 6 rows of *Reading room*) | Design | Technical |
| 27 | 40 | req | 1 | TEC-012 | Design | Technical |
| 28 | 41 | req | 1 | TEC-013 | Design | Technical |
| 29–45 | 42–58 | req | 1 | TEC-014…TEC-030 | RFT or Design | Technical |
| 46 | 59 | req | 1 | ASM-002 (assumption) | | Technical |
| — | — | req | 0 | TEC-031, then TEC-032: **unarranged** (no row; shown last, no tags) | | |

- Display order: the 47 rows above, then TEC-031 and TEC-032 (`arranged: false`). Every record
  appears exactly once. Counts: 43 records (41 requirements + 2 assumptions), 5 titles, 1 note.
- Collapsing *Reading room* hides 6 rows (TEC-006…TEC-011).
- `retired_ids: [PRJ-006, PRJ-007, PRJ-008, PRJ-009]`.

## New IDs (reference §10, `project_planner.planfiles.ids`)

| Insertion | New requirement | New assumption |
|---|---|---|
| Below TEC-013 (or at the end) | **TEC-033** | **ASM-003** |
| Below PRJ-005 | **PRJ-011** (also after PRJ-010 is deleted and retired) | ASM-003 |
| Below COM-002 | COM-004 | ASM-003 (no assumption above: `ASM-` fallback) |
| Below the *Commercial* title (no record above) | REQ-001 | ASM-003 |

## Differences from the S8 wireframe

The wireframe shows a sample of the register. The fixture keeps its rows, order, indents, tags,
note and the unarranged TEC-031/TEC-032, and adds the rows needed for 41 requirements (COM-003
after the note, PRJ-001…PRJ-003 before *Schedule*, ASM-001 after PRJ-010, TEC-001…TEC-005 before
*Reading room*, TEC-014…TEC-030 and ASM-002 after TEC-013). The wireframe's status bar says
"6 titles"; the fixture has the five titles the procedures name.
