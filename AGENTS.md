# Instructions for AI agents working on plans

You are asked to read, question or change a project plan: a folder of YAML and Markdown files
read by the planner toolkit. You work **through the planner** (its MCP tools), not by editing the
files. The owner watches the plan in the viewer, which recalculates and shows each change as soon
as it is saved. These rules apply to every plan folder in this project.

## Before you start

1. Read [`docs/format/guide.md`](docs/format/guide.md). Use
   [`docs/format/reference.md`](docs/format/reference.md) for any key it does not cover. Do not
   guess the format from other files.
2. Connect to the planner: `claude mcp add planner -- planner mcp` in the plan folder (if
   `planner` is not found, use the line on the viewer's Work with AI page; other assistants:
   [`docs/assistant.md`](docs/assistant.md)). Then call `plan_overview`.
3. Read what you will touch with `find`, `get_item`, `get_register`, `results`, `explain_date` and
   `list_proposed`. Read the source documents you were pointed to (brief, specification).
   Answer questions about dates, costs and loading from `results` and `explain_date`; do not
   work them out yourself.

## Changing the plan

- **Use the change tools** (`change_wbs`, `set_sizing`, `set_dependencies`, `set_staffing`,
  `change_requirements`, `arrange_register`, `change_people`, `change_sprints`,
  `change_calendar`, `change_settings`). They apply the same checks as the viewer and save at
  once. Do not edit the plan files by hand, except when the owner asks for it or no planner
  tools are connected.
- **Never invent a value.** An estimate, rate, person, date or dependency that nobody gave you is
  left out (the planner shows it as a gap, which is correct) or proposed with a reason. Do not
  fill a gap to make the plan look complete.
- **Say where each value comes from** (D59):
  - The owner stated it in this conversation ("set design to 5 days"): origin `owner`.
  - A document states it: origin `source`, with `ref` and `quote`.
  - You worked it out ("estimate phase 2"): origin `proposed`, with your reasoning in `note`.
    The viewer shows proposed values in italics.
  - Never change another author's provenance, and never turn `proposed` into `source` or `owner`
    because the numbers match.
- **Confirming.** A value becomes `confirmed` only when the owner accepts it in the
  conversation ("OK, keep those"). Then call `confirm_values` for exactly the values they
  accepted. Never confirm on your own.
- **Removing.** Before you delete or remove something others depend on, the planner answers
  `NEEDS_CONFIRMATION` with what depends on it and saves nothing. Tell the owner, ask, and repeat
  with `confirmed: true` only if they agree. Never ask the planner to skip this check.
- **A refused change saves nothing.** Tell the owner why, in plain words.
- **There is no undo.** A change is reversed only by the opposite change. Say so when the owner
  asks to undo; do not promise more.
- **"What if" questions are not available yet** (D63). Say so; do not work out dates or costs
  yourself, not even as a rough answer. Offer to make the change for real instead.
- **IDs are permanent.** Give new items a short, unique, stable ID. Never rename, reuse or
  renumber an existing ID, even if you rename the item. A deleted ID is retired: the planner
  never gives it again. References use IDs only.
- **Units always.** `5d`, `40h`, lags like `2d` or `-1d`; times quoted (`"08:00"`).
- **Requirements and assumptions** are records in `requirements.yaml` (one list, the level is a
  field), arranged in `register.yaml`. The customer's statement of work (kind `sow`) and the
  requirements of industry standards (kind `standard`) are records too, each in its own outline:
  `register: "sow"` or `"standards"` in `get_register` and `arrange_register`. There are no links: not between requirements, not from
  tasks to requirements.
- **Stay in your lane.** Change only what you were asked to change. If you find something wrong
  elsewhere, tell the owner instead of fixing it.
- **Do not edit the viewer, the toolkit or the schema.** If the format cannot express something,
  say so.
- **Old plans.** A plan of format 0.1 is converted with `planner migrate <folder>`, which you run
  only when asked.

## Before you finish

1. Call `plan_overview` or `results` to see the effect, and look at the problems it lists. If
   you can run commands, `planner check <folder>` must print `No problems found.`
2. Gaps (tasks without sizing, effort tasks without people, people without a rate) are not
   problems. Compare the plan with the source and tell the owner which gaps remain.

## Hand-over

Tell the owner, in short plain sentences: what you added or changed (by item ID), which values
are proposed by you and why, which gaps remain, what you could not decide, and what you need
from them (for example values to accept).
