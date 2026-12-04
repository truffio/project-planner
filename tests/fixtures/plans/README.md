# Fixture plans

Plan folders in format v0.1 (`docs/format/reference.md`) used by the tests. Each folder's
`README.md` states what it is for and the expected figures: these are the test oracle.

| Fixture | Purpose |
|---|---|
| `renovation/` | The guide's complete example; multi-file, requirements, provenance, needs, structures |
| `calc/<name>/` | One plan per calculation scenario (A01–A27, groups, defaults, start-saturday, week-summary, team, team-needs, B09) |
| `structure-only/` | WBS without estimates or people |
| `gaps/` | Missing sizing, effort task without people, person without rate |
| `four-problems/` | Duplicate ID, unknown reference, negative duration, unknown unit |
| `bad-entries/` | B13: unknown dependency ID and a 25-hour day |
| `sprints/` | B11/B12: sprint series with two tracks, 274 pd backlog |
| `empty/` | A folder without a plan |

Deliberately broken (do not pass the JSON Schema): `four-problems`, `bad-entries`, `calc/A27`.
`calc/A14` passes the schema (its problems are references, not shapes).
