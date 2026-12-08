# Fixture plans

Plan folders used by the tests (`docs/format/reference.md`). `renovation`, `sprints` and
`register` are in format 0.2 (requirements in `requirements.yaml`, arranged in `register.yaml`);
`legacy-requirements` keeps the old requirements layout of format 0.1; the others declare 0.1 and
have no requirements. Each folder's `README.md` states what it is for and the expected figures:
these are the test oracle.

| Fixture | Purpose |
|---|---|
| `renovation/` | The guide's complete example; multi-file, requirements and register, provenance, needs, structures |
| `calc/<name>/` | One plan per calculation scenario (A01–A27, groups, defaults, start-saturday, week-summary, team, team-needs, B09) |
| `structure-only/` | WBS without estimates or people |
| `gaps/` | Missing sizing, effort task without people, person without rate |
| `four-problems/` | Duplicate ID, unknown reference, negative duration, unknown unit |
| `bad-entries/` | B13: unknown dependency ID and a 25-hour day |
| `sprints/` | B11/B12: sprint series with two tracks, 274 pd backlog |
| `register/` | S8: requirements register, 41 requirements + 2 assumptions, titles, a note, two tag columns, retired IDs, two unarranged requirements |
| `legacy-requirements/` | The renovation in the old layout (format 0.1): level files `requirements/L*.md` with `Type` and parent links, tasks linking requirements |
| `empty/` | A folder without a plan |

Deliberately broken (do not pass the JSON Schema): `four-problems`, `bad-entries`, `calc/A27`,
and `legacy-requirements` (task `requirements` left the format in 0.2).
`calc/A14` passes the schema (its problems are references, not shapes).
