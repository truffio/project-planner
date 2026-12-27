# Release notes

## Unreleased

**In short:** talk to an AI assistant and watch it build your plan, keep the customer's statement of work and industry standards beside your requirements, and start everything with one double-click.

### New
- **Talk to your plan** (#259). An AI assistant that can use MCP servers can now read and change the whole plan for you: tasks, sizes, dependencies, people and rates, requirements, sprints, calendar and settings. You say what you want in plain words and the viewer shows each change as soon as it is saved.
  - **Ask questions:** why the project ends on a date, what it costs, who is overloaded. The answers come from the planner's own calculation.
  - **You see where each value comes from.** What you said is recorded as yours, what a document says keeps its source, and what the assistant worked out itself is *proposed*, with its reasoning.
  - **Proposed values are in italics** in the viewer, and a list in the status bar shows them all. Say "keep those" to accept them; the assistant never confirms on its own.
  - **You see what changed.** Rows the assistant added or changed are marked for a minute, with a short notice.
  - **Your plan is protected.** Every change is checked before it is saved, a refused change saves nothing, and the assistant asks before removing something other items depend on. If you both change the same item, you get a message instead of a silent overwrite.
- **Ten example projects** in `examples/plans`, from a family dinner to a satellite, with statement of work, requirements, sprints and industry standards. Open them from the File menu.
- **Start with one double-click** (#396). Double-click `planner.bat` in the project folder, or type `planner` alone: the viewer opens in your browser. The first start prepares Python and the viewer by itself, a later one updates the viewer when its source changed, and if the planner is already running it only opens the browser. Close the window to stop it.
- **File menu: open or create a project from the viewer.** `planner view` no longer needs a folder: started outside a plan, it shows a start screen with your recent projects. **File › Open project…** (Ctrl+O) opens any plan folder, typed or chosen with **Browse…** in the system's folder dialog. **File › New project…** creates a plan from scratch: a name, an ID (proposed from the name), a start date and a folder. It writes `plan.yaml`, an `AGENTS.md` with the instructions an AI assistant follows in that folder, and, if you tick it, a Git repository. Every open viewer tab follows to the project you open.
- **Work with AI.** An evergreen **Work with AI** button in the menu bar (and **Help › Work with AI…**) opens a short page on changing the plan by talking to an AI assistant: where to start it, what to ask, and how to review its changes.
- **Statement of work** (View › Statement of work, #359). The customer's requirements in an outline of their own, edited like the requirements register, with IDs `SOW-001`, `SOW-002`…
- **Industry standards** (View › Industry standards, #363). A third outline for the requirements that come from standards. **Import standard…** adds a standard from a file and **Save standard…** writes one to a file, to use it again in another project.
- **Change what a row is** (#344). Right-click a row, then **Change to**: a title becomes a note or a requirement, a requirement an assumption, and so on. It keeps its place, indent and tags.
- **Columns you can resize** in the requirement views (#356) and the WBS. Drag the line between two column headers; double-click it for the default width. The widths of the requirement views are remembered.
- **Working calendar** (View › Working calendar, #238). See the plan's working week, workday start, hours per day and working days per year, with "default" beside any setting `plan.yaml` leaves out, the holidays and the exceptions, and the whole year month by month with each day marked as working, weekly rest, holiday or exception. Change any of them in place: each change rewrites only that setting's lines in `plan.yaml`, and clearing a setting removes it so the default applies again. Values are checked as the planner reads them (hours per day in whole minutes, the working day ending by midnight, no exception on a holiday).
- **Resources** (View › Resources, #239). The plan's people in a table: name, role, hourly rate and the same rate per report unit, where the rate came from, how many tasks they are on and their peak load, and a description. A missing rate shows as a gap and is never filled in. Click a cell to change it, **+ Add person** to add someone (the ID is formed from the name), × to remove a person no task or sprint track names. A new or changed rate drops the old rate's source note; nothing is marked confirmed for you. The unnamed staffing needs written on tasks are listed below, apart from the people.

### Changed
- **Dollars only.** Plans are costed in US dollars ($), which is also the default when `plan.yaml` sets no currency. The example plans and the format guide now use `currency: USD`, with their amounts unchanged, and the viewer no longer shows a € symbol. Nothing is converted: there are no exchange rates.
- **Statements over several lines stay over several lines** (#230). A statement written as a folded block (`>-`) is shown with its lines in the register and the details panel, and edited as several lines: Enter starts a new line, Ctrl+Enter saves. It is saved folded, with your lines, so `git diff` shows only the lines you changed. In a one-line statement, Shift+Enter adds a line break. The same holds for `planner edit`.
- **The View menu is reordered:** Statement of work, Industry standards, Requirements, **WBS** (was "WBS only"), **Gantt** (was "WBS + Gantt"), Sprint board, Working calendar, Resources, Loading per person and Team loading. The views have no keyboard shortcuts any more (#364).
- **Gantt only** is gone: in **Gantt**, drag the divider between the WBS and the Gantt to give either side the width you want, all the way left to see only the Gantt (the names then appear beside the bars). The position is remembered per plan; double-click the divider to return to the automatic width. With the keyboard: Tab to the divider, then the arrow keys, Home or End.
- **Double-click edits in place** in the requirement views (#365), also tags. The details panel opens with the **Details** button or a right-click on a row, then **Show more info**.
- **A new look for the viewer** (#229), from the agreed design: a white page with light grey bars, evergreen for the plan (task bars, the selected row, main buttons) and amber only for what needs attention (gaps, overloads, over capacity, items not shown). Delete buttons are a muted red. The status label is green when the plan is up to date and amber when something needs a look. Titles use Inter Tight, the interface Inter, and IDs, WBS numbers and file paths JetBrains Mono. The fonts come with the viewer, so it looks the same offline.

### Fixed
- **Moving rows quickly in the register** (#400). Rows moved down, up and down again without a pause could jump back on screen and end up one place too far. Each move now goes exactly one place, however fast you are.
- **Editing while the assistant works** (#386, #387, #392). A change that arrives while you are typing no longer cuts your edit short or overwrites it.

### Known limitations
- **"What if" questions** are not available yet (#393). The assistant says so and offers to make the change for real.
- **There is no undo.** To reverse a change, make the opposite change.
- **Reworded requirements** (#394). When the assistant writes a requirement in its own words from a document, it can record it as taken from that document instead of proposed.
- **The details panel** does not say that a requirement or assumption is proposed (#227). Its row shows it, in italics.
- **Setting up the assistant** (#402). After starting with `planner.bat`, the setup line on the Work with AI page does not work as it is: use the full path to `.venv\Scripts\planner.exe` in place of the second `planner`.

## 3.0.0: the requirements register (unreleased)

Requirements are now kept in an editable **register** that you arrange by hand, and agents and the owner can both change it at the same time (epic #158, milestone M4).

### New
- **The register (S8)**
  - Shows every requirement and assumption with your titles and notes, as an indented outline you arrange yourself.
  - New requirements appear at the bottom until you place them.
- **Editing in the viewer**
  - `planner view` can now change the plan files:
    - add titles, notes, requirements and assumptions with one **+ Element** button;
    - move rows (Alt+Up / Alt+Down, the arrow buttons, or by dragging the handle);
    - indent and outdent (Tab / Shift+Tab);
    - fix a statement in its row, or any field in the details panel;
    - delete a requirement after confirming. Its ID is retired and never given again.
  - Every edit is written to the files at once as a small Git diff.
- **Tag columns:** define your own columns (for example Origin and Category), rename, move or remove them, and tag any row. Tags you already used in a column are suggested as you type.
- **Working alongside agents**
  - An agent's changes to the files appear in the register within about a second.
  - When your edit and an agent's change touch the same item, you get a conflict message with a **Copy** button for your text, and the agent's change is kept.
  - A plan file that is read-only is made writable when saved. A file locked by another program is retried for up to 30 s ("Saving…").
- **New commands**
  - `planner edit <folder> OPERATION ...` makes the same edits from the command line, with the same checks. It is meant for agents and scripts.
  - `planner migrate <folder>` converts an older plan (format 0.1) to format 0.2.

### Changed
- **Plan format 0.2**
  - All requirements and assumptions are in one `requirements.yaml`. The level is a field.
  - The arrangement, titles, notes, columns and tags are in `register.yaml`.
  - Plans in format 0.1 still open, and are reported until migrated.
- **Naming:** "Type" on a requirement is now called **Requirement type** (`requirement_type`). Records still using `type` keep working.
- **Snapshot contract 2.0:** this is the data the viewer reads. Some fields were removed, which is why this is a major version.

### Removed
- **Requirement links:** links between requirements, and from tasks to requirements, are gone, and so is the coverage ("no task") report. Older plans that still have links open normally, and the links are reported and ignored (D48, D49).
- **The old requirements viewer** (the ReqViewer tree and its coverage view), replaced by the register.

### Fixed during this work
- **Silent overwrite:** saving an edit could silently overwrite an agent's change made while you were typing. You now get the conflict message instead.
- **False conflict:** a "changed by someone else" message could appear right after your own save.
- **Display after updates:** after several quick edits, the register could briefly show old rows again, apply a move or indent twice, or ignore a keyboard move.
- **Very large rates:** cost calculation no longer fails on a very large rate.

### For developers
- **`python tools/affected_tests.py`** runs only the tests a change can affect, in parallel.
- **The full test run** happens on GitHub Actions for every pull request into `main`, `dev` or `feat/*`.
