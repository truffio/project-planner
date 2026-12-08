# Instructions for AI agents working on plans

You are asked to create or edit a project plan: a folder of YAML and Markdown files read by the
planner toolkit. The owner reviews your work in the viewer and in `git diff`. These rules apply
to every plan folder in this project.

## Before you start

1. Read [`docs/format/guide.md`](docs/format/guide.md) in full. It is enough to write a valid
   plan. Use [`docs/format/reference.md`](docs/format/reference.md) for any key it does not
   cover. Do not guess the format from other files.
2. Read the plan files you will touch, and the source documents you were pointed to (brief,
   specification). Run `planner check <folder>` first to know the starting state.

## Writing and editing

- **Write the files directly.** The files are the plan; nothing else holds planning data. Edit
  YAML (including `requirements.yaml` and `register.yaml`) with your normal file tools. There is
  no import step and no database. Plans are format 0.2 (`format: "0.2"`); an older plan (format
  0.1, requirements in `requirements/L*.md`) is converted with `planner migrate <folder>`, which
  you run only when asked.
- **Never invent a value.** An estimate, rate, person, date or dependency that the source does
  not give is either left out (the toolkit shows it as a gap, which is correct) or proposed and
  marked as such with provenance. Do not fill a gap to make the plan look complete.
- **Requirements and assumptions.** They are records in `requirements.yaml` (one list, the level
  is a field); each gets one `provenance` record for the whole record. Arrange them in
  `register.yaml` (titles, notes, indent, tag columns), one row per line. There are no links:
  not between requirements, not from tasks to requirements.
- **Register changes.** Prefer `planner edit <folder> OPERATION ...` (see `--help`): it applies
  the same checks as the viewer, never overwrites a changed item and keeps IDs retired. If you
  delete a requirement or assumption by hand, add its ID to `retired_ids` in `register.yaml` so
  it is never given again. If you edit `register.yaml` by hand, keep one row per line.
- **Provenance.** Give every estimate, rate and assumption a `provenance` record. Taken from a
  document: `{kind: source, ref: "brief.md §4", quote: "..."}`. Your own estimate or guess:
  `{kind: proposed, by: <your agent name>, note: "<reasoning>"}`. Never write `confirmed`; only
  the owner confirms. Do not change another author's record, and do not turn `proposed` into
  `source` even if the numbers match.
- **IDs are permanent.** Give new items a short, unique, stable ID. Never rename, reuse or
  renumber an existing ID, even if you rename the item. References use IDs only.
- **Units always.** `5d`, `40h`, lags like `2d` or `-1d`; times quoted (`"08:00"`).
- **Stay in your lane.** Change only the files and items you were asked to. Do not reformat,
  reorder or "clean up" other files; each phase lives in its own file so that several agents can
  work at once without Git conflicts. If you find something wrong outside your task, report it
  in your hand-over instead of fixing it.
- **Do not edit the viewer, the toolkit or the schema** to make a check pass. If the format
  cannot express something, say so.

## Before you finish

1. Run `planner check <folder>` (or `python -m project_planner check <folder>`). Fix **every**
   error and look at every warning; repeat until it prints `No problems found.` Do not hide a
   problem by deleting the value that causes it unless the value was wrong.
2. `check` does not report gaps (tasks without sizing, effort tasks without people, people
   without a rate). Compare the plan with the source and list the gaps you left in your
   hand-over.
3. Optionally run `planner view <folder> --no-browser`, check the WBS in the viewer, and stop
   it again; you must not leave the server running.
4. Do not commit, push or switch branches unless asked. If asked to commit, one logical change
   per commit, and do not commit files you were not asked to touch.

## Hand-over

Say what you added or changed (by file and item ID), which values are proposed by you and why,
which gaps remain, what you could not decide, and that `planner check` is clean.

## How the owner reviews

The owner opens the plan with `planner view <folder>`: a viewer of the checked-out
branch that recalculates on every saved file, and shows gaps and provenance. Changes arrive as
Git diffs: an estimate change is one readable line, which is why the format is plain text, why
files are small and why you must not touch unrelated lines. The owner confirms proposed values
(changing `proposed` to `confirmed`) or rejects them.
