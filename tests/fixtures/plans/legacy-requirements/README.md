# legacy-requirements — a plan in the old requirements layout (format 0.1)

The `renovation` fixture as it was before format 0.2 (D49, D50, D53): requirements in ReqViewer
level files with `Type` and `Parent(s)`, and tasks naming the requirements they serve. Only the
first comment of `plan.yaml` differs. Used by TO #196, #198 and #200 (`test_register_legacy.py`)
and as the input of `planner migrate`. Keep it in the old layout: it is the only fixture that
does, and it deliberately fails the format 0.2 JSON Schema (task `requirements`).

```
plan.yaml                 format "0.1"; project, calendar, people, structures, deliverables
wbs/10-preparation.yaml   G-PREP
wbs/20-works.yaml         G-WORKS  (T-REWIRE, T-PLUMB link requirements)
wbs/30-finishing.yaml     G-FINISH (T-PAINT, T-INSPECT link requirements)
requirements/L0.md        3 features (Type: Feature, Parent(s): —) + 1 assumption (asm block)
requirements/L1.md        5 requirements (Type: Functional, Parent(s) naming an L0 feature)
brief.md                  the cited project definition (not a plan file)
```

The schedule, costs and metadata are those of `renovation` (see its `README.md`): finish
**Wed 2027-04-28 16:00**, cost **12,800.00 EUR**. Links never change dates or costs.

## Records read from the level files (reference §10, old layouts)

| ID | Kind | Level (file name) | Requirement type (`Type`) | Provenance | Status |
|---|---|---|---|---|---|
| L0-REN-001 | requirement | L0 | Feature | source `brief.md §2` | Approved |
| L0-REN-002 | requirement | L0 | Feature | source `brief.md §2` | Approved |
| L0-REN-003 | requirement | L0 | Feature | proposed by requirements-agent | Draft |
| L0-ASM-001 | assumption | L0 | — | proposed by survey-agent | Open |
| L1-ELEC-001 | requirement | L1 | Functional | source `brief.md §2` | Approved |
| L1-ELEC-002 | requirement | L1 | Functional | proposed by requirements-agent | Draft |
| L1-BATH-001 | requirement | L1 | Functional | confirmed by owner (ref `brief.md §2`) | Approved |
| L1-HEAT-001 | requirement | L1 | Functional | source `brief.md §2` | Draft |
| L1-FIN-001 | requirement | L1 | Functional | proposed by requirements-agent | Draft |

L0-ASM-001 keeps its other field `Affects: L0-REN-002` as written. There is no `register.yaml`:
all nine records are unarranged, shown in this order.

## Expected problems with format 0.2 rules (after R03)

Every one is reported; nothing is lost and the plan is scheduled as usual (D35).

| Code | Count | Where |
|---|---|---|
| `FORMAT_OLDER` | 1 | `plan.yaml:3` (`format: "0.1"`) |
| `REQ_LEGACY_LEVEL_FILES` | 2 | `requirements/L0.md`, `requirements/L1.md` |
| `REQ_TYPE_RENAMED` | 8 | every `req` block (`Type` line): L0.md lines 9, 21, 33; L1.md lines 9, 21, 37, 50, 66 |
| `LINK_NOT_USED` (`Parent(s)`) | 5 | L1.md lines 12, 24, 40, 53, 69 (the L0 records say `—`: no link, not reported) |
| `LINK_NOT_USED` (task `requirements`) | 4 | T-REWIRE `wbs/20-works.yaml:21`, T-PLUMB `:33`, T-PAINT `wbs/30-finishing.yaml:11`, T-INSPECT `:23` |

T-REWIRE also has `provenance: {requirements: ...}` (`wbs/20-works.yaml:25`), the provenance of the
link; it goes with the link.

After `planner migrate`: `requirements.yaml` and `register.yaml` exist, the `L*.md` files are gone,
every ID is unchanged, levels come from the file names, `Type` became `requirement_type`, no
task has `requirements`, `format` is `"0.2"`, and `planner check` reports no legacy problem
(TO #200). The result's records match those of `renovation/requirements.yaml`.
