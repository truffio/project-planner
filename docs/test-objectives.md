# Test objectives — coverage summary

User-level test objectives, one GitHub issue each (label `test-objective`), attached as sub-issues of their feature. They state *what* must be demonstrated; procedures are added by `/implementation-plan` once the architecture is chosen.

**177 objectives** for **71 features**. By kind: Main flow 102, Edge case 29, Failure & recovery 26, Concurrency 9, Context (device/language/accessibility) 6, Permission 5. *M4 (requirements register, 2026-12-05): 34 objectives for 14 features.* *M5–M6 (talking to the plan, 2026-12-12): 58 objectives for 20 features (Main flow 36, Edge case 10, Failure & recovery 6, Concurrency 4, Permission 1, Context (device/language/accessibility) 1).*

## Coverage

| Feature | MS | Objectives | Kinds | Notes |
|---|---|---|---|---|
| **[#2](https://github.com/truffio/project-planner/issues/2) Write a plan as files** | | | | |
| [#3](https://github.com/truffio/project-planner/issues/3) Write a project plan in the documented file format | M1 | 6 | Concurrency, Edge case, Failure & recovery, Main flow |  |
| [#4](https://github.com/truffio/project-planner/issues/4) Validate planning files and get precise errors | M1 | 3 | Failure & recovery, Main flow | AC amended by D35: "no result presented as valid" now reads "results built without an unusable entry say so". |
| [#5](https://github.com/truffio/project-planner/issues/5) Record where each value comes from (proposed or from the source) | M1 | 3 | Failure & recovery, Main flow |  |
| [#6](https://github.com/truffio/project-planner/issues/6) Capture features and project requirements with stable IDs | M1 | 3 | Edge case, Failure & recovery, Main flow |  |
| **[#7](https://github.com/truffio/project-planner/issues/7) Shape the work** | | | | |
| [#8](https://github.com/truffio/project-planner/issues/8) Build a WBS hierarchy, with milestones, before any estimate | M1 | 4 | Context (device/language/accessibility), Failure & recovery, Main flow |  |
| [#9](https://github.com/truffio/project-planner/issues/9) Size tasks by effort or duration, in hours or days | M1 | 3 | Edge case, Main flow |  |
| [#10](https://github.com/truffio/project-planner/issues/10) Link tasks with FS/SS/FF/SF dependencies and lead/lag | M1 | 2 | Failure & recovery, Main flow |  |
| [#11](https://github.com/truffio/project-planner/issues/11) See what's missing in an incomplete plan | M1 | 2 | Edge case, Main flow |  |
| [#12](https://github.com/truffio/project-planner/issues/12) Organise work under several top-level structures | M2 | 1 | Main flow | One tag per structure (D42). |
| [#13](https://github.com/truffio/project-planner/issues/13) Define deliverables and link them to tasks and milestones | M3 | 1 | Main flow |  |
| **[#14](https://github.com/truffio/project-planner/issues/14) Calculate the plan** | | | | |
| [#15](https://github.com/truffio/project-planner/issues/15) Define the working calendar | M1 | 3 | Edge case, Failure & recovery, Main flow |  |
| [#16](https://github.com/truffio/project-planner/issues/16) Get an up-to-date schedule automatically when files change | M1 | 3 | Failure & recovery, Main flow | AC "results reflect it" had no time bound — objective proposes **within 5 s of saving on a 10,000-task plan**, confirmed (D41). |
| [#17](https://github.com/truffio/project-planner/issues/17) Staff tasks with role needs, then named people | M2 | 2 | Failure & recovery, Main flow | Needs never count as capacity (D42). |
| [#18](https://github.com/truffio/project-planner/issues/18) See each person's loading and overloads | M2 | 2 | Edge case, Main flow |  |
| [#19](https://github.com/truffio/project-planner/issues/19) Estimate labour cost per task, group and project | M3 | 4 | Edge case, Main flow |  |
| **[#20](https://github.com/truffio/project-planner/issues/20) View the plan** | | | | |
| [#21](https://github.com/truffio/project-planner/issues/21) Open the viewer on a project folder and see which branch it shows | M1 | 3 | Edge case, Main flow, Permission |  |
| [#22](https://github.com/truffio/project-planner/issues/22) Browse the WBS | M1 | 2 | Context (device/language/accessibility), Main flow | AC "stays responsive" sharpened to **expand/collapse/scroll respond within 0.5 s on a 10,000-task plan**, confirmed (D41). |
| [#23](https://github.com/truffio/project-planner/issues/23) See the Gantt | M1 | 2 | Main flow, Permission |  |
| [#24](https://github.com/truffio/project-planner/issues/24) Select a task once and see it in every view | M1 | 1 | Main flow |  |
| [#25](https://github.com/truffio/project-planner/issues/25) Viewer follows file edits and branch switches | M1 | 2 | Concurrency, Main flow |  |
| [#26](https://github.com/truffio/project-planner/issues/26) Switch views from the View menu | M1 | 2 | Main flow |  |
| [#27](https://github.com/truffio/project-planner/issues/27) Inspect a task's details | M1 | 1 | Main flow |  |
| [#28](https://github.com/truffio/project-planner/issues/28) Browse requirements as a tree with their tasks | M3 | 2 | Edge case, Main flow |  |
| [#29](https://github.com/truffio/project-planner/issues/29) Scroll the WBS and Gantt together and the timeline sideways | M1 | 2 | Main flow |  |
| [#30](https://github.com/truffio/project-planner/issues/30) Zoom the time axis from an on-screen control | M1 | 2 | Context (device/language/accessibility), Main flow |  |
| [#31](https://github.com/truffio/project-planner/issues/31) Choose and order the WBS columns | M1 | 2 | Edge case, Main flow |  |
| [#32](https://github.com/truffio/project-planner/issues/32) See the project settings | M1 | 1 | Main flow |  |
| [#33](https://github.com/truffio/project-planner/issues/33) Find a task by name or ID | M1 | 2 | Context (device/language/accessibility), Main flow | AC "without noticeable delay" sharpened to **match list updates within 0.5 s per keystroke on a 10,000-task plan**, confirmed (D41). |
| [#34](https://github.com/truffio/project-planner/issues/34) See which entries could not be used, without losing the view | M1 | 2 | Failure & recovery |  |
| [#35](https://github.com/truffio/project-planner/issues/35) See the whole team's loading over time | M2 | 3 | Edge case, Main flow |  |
| **[#36](https://github.com/truffio/project-planner/issues/36) Plan technical work in sprints** | | | | |
| [#37](https://github.com/truffio/project-planner/issues/37) Record the technical backlog with estimates | M2 | 3 | Edge case, Main flow |  |
| [#38](https://github.com/truffio/project-planner/issues/38) Define a sprint series with parallel tracks | M2 | 2 | Main flow |  |
| [#39](https://github.com/truffio/project-planner/issues/39) Know each sprint's capacity from its team | M2 | 2 | Edge case, Main flow |  |
| [#40](https://github.com/truffio/project-planner/issues/40) Place items in sprints and see each sprint's load | M2 | 2 | Failure & recovery, Main flow |  |
| [#41](https://github.com/truffio/project-planner/issues/41) Know how many sprints are needed and when development ends | M2 | 2 | Edge case, Main flow |  |
| [#42](https://github.com/truffio/project-planner/issues/42) See sprint series in the WBS and Gantt | M2 | 1 | Main flow |  |
| [#43](https://github.com/truffio/project-planner/issues/43) Browse the backlog and sprints on the sprint board | M2 | 2 | Main flow, Permission |  |

| **[#158](https://github.com/truffio/project-planner/issues/158) Organize project requirements in a register** | | | | |
| [#159](https://github.com/truffio/project-planner/issues/159) See requirements as a register | M4 | 4 | Edge case, Failure & recovery, Main flow |  |
| [#160](https://github.com/truffio/project-planner/issues/160) Add titles and notes to the register | M4 | 2 | Main flow |  |
| [#161](https://github.com/truffio/project-planner/issues/161) Arrange the register by moving and indenting rows | M4 | 3 | Edge case, Main flow |  |
| [#162](https://github.com/truffio/project-planner/issues/162) Tag rows in columns I define | M4 | 3 | Edge case, Main flow |  |
| [#163](https://github.com/truffio/project-planner/issues/163) Change a requirement in the register | M4 | 3 | Concurrency, Main flow, Permission |  |
| [#164](https://github.com/truffio/project-planner/issues/164) Write or delete a requirement in the register | M4 | 2 | Failure & recovery, Main flow |  |
| [#165](https://github.com/truffio/project-planner/issues/165) Edits made in the viewer are saved to the plan files | M4 | 4 | Concurrency, Failure & recovery, Main flow | Saving always works (D51). |
| [#166](https://github.com/truffio/project-planner/issues/166) "Requirement type" is named plainly | M4 | 2 | Failure & recovery, Main flow |  |
| [#167](https://github.com/truffio/project-planner/issues/167) Requirements and tasks hold no links | M4 | 2 | Failure & recovery, Main flow | Supersedes #57, #99, #100. |
| [#168](https://github.com/truffio/project-planner/issues/168) All requirements in one file, with the level as a field | M4 | 2 | Failure & recovery, Main flow | Supersedes #56 (level files). |
| [#169](https://github.com/truffio/project-planner/issues/169) Add any kind of row with one "+ Element" button | M4 | 2 | Edge case, Main flow |  |
| [#170](https://github.com/truffio/project-planner/issues/170) Arrange rows with the keyboard and by dragging | M4 | 2 | Context (device/language/accessibility), Main flow | AC "large enough to see and grab easily" sharpened to **at least 25% larger than first proposed** (UI review). |
| [#171](https://github.com/truffio/project-planner/issues/171) Edit a requirement in its row or in the details panel | M4 | 2 | Concurrency, Main flow |  |
| [#172](https://github.com/truffio/project-planner/issues/172) Suggest tags already used in a column | M4 | 1 | Main flow |  |
| **[#259](https://github.com/truffio/project-planner/issues/259) Talk to the plan through an AI assistant** | | | | |
| [#242](https://github.com/truffio/project-planner/issues/242) Use the planner from my AI assistant | M5 | 4 | Concurrency, Main flow | Visible within 5 s on a 10,000-task plan, as D41 (to be confirmed). |
| [#243](https://github.com/truffio/project-planner/issues/243) Ask the assistant questions about the plan | M5 | 4 | Concurrency, Edge case, Main flow | Objectives involving the assistant are shown with a real assistant (Claude Code as reference). |
| [#244](https://github.com/truffio/project-planner/issues/244) Build the WBS by talking | M5 | 3 | Edge case, Main flow |  |
| [#245](https://github.com/truffio/project-planner/issues/245) Size and estimate tasks by talking | M5 | 4 | Edge case, Failure & recovery, Main flow |  |
| [#246](https://github.com/truffio/project-planner/issues/246) Set dependencies by talking | M5 | 2 | Failure & recovery, Main flow |  |
| [#247](https://github.com/truffio/project-planner/issues/247) Put people and staffing needs on tasks by talking | M5 | 3 | Edge case, Failure & recovery, Main flow |  |
| [#248](https://github.com/truffio/project-planner/issues/248) Write, change and delete requirements by talking | M5 | 3 | Edge case, Main flow |  |
| [#249](https://github.com/truffio/project-planner/issues/249) Organize and tag the register by talking | M5 | 3 | Edge case, Main flow |  |
| [#250](https://github.com/truffio/project-planner/issues/250) Know who each value comes from, and accept proposals in the chat | M5 | 5 | Edge case, Main flow, Permission |  |
| [#251](https://github.com/truffio/project-planner/issues/251) See proposed values stand out in the viewer | M5 | 4 | Context (device/language/accessibility), Main flow |  |
| [#252](https://github.com/truffio/project-planner/issues/252) The assistant can't damage my plan | M5 | 4 | Concurrency, Failure & recovery, Main flow |  |
| [#253](https://github.com/truffio/project-planner/issues/253) Learn how to work with the assistant | M5 | 2 | Main flow | Closes the AGENTS.md / Work with AI gap noted in PR #260. |
| [#254](https://github.com/truffio/project-planner/issues/254) Manage people and rates by talking | M6 | 2 | Edge case, Main flow |  |
| [#255](https://github.com/truffio/project-planner/issues/255) Plan sprints by talking | M6 | 2 | Edge case, Main flow |  |
| [#256](https://github.com/truffio/project-planner/issues/256) Change the working calendar by talking | M6 | 2 | Failure & recovery, Main flow |  |
| [#257](https://github.com/truffio/project-planner/issues/257) Change plan settings by talking | M6 | 2 | Failure & recovery, Main flow |  |
| [#258](https://github.com/truffio/project-planner/issues/258) Create, list and open plans from the chat | M6 | 2 | Main flow |  |
| [#261](https://github.com/truffio/project-planner/issues/261) Review the list of proposed values | M5 | 3 | Concurrency, Main flow |  |
| [#262](https://github.com/truffio/project-planner/issues/262) See what the assistant just changed | M5 | 3 | Edge case, Main flow | AC "about a minute" sharpened to **60 s**; "closes on its own" to **within 10 s** (to be confirmed). |
| [#263](https://github.com/truffio/project-planner/issues/263) A plan outside Git shows no branch chip | M5 | 1 | Main flow |  |
Every acceptance criterion of every feature is covered by at least one objective, (the open rules on #12 and #17 were settled later in D42).

## [#2](https://github.com/truffio/project-planner/issues/2) Write a plan as files

### [#3](https://github.com/truffio/project-planner/issues/3) Write a project plan in the documented file format
- [#44](https://github.com/truffio/project-planner/issues/44) An author can write a complete plan from the format guide alone — *Main flow*
- [#45](https://github.com/truffio/project-planner/issues/45) Who wrote the files makes no difference — *Main flow*
- [#46](https://github.com/truffio/project-planner/issues/46) The files alone reproduce the plan — *Main flow*
- [#47](https://github.com/truffio/project-planner/issues/47) Renaming or moving an item keeps its identity — *Edge case*
- [#48](https://github.com/truffio/project-planner/issues/48) Plans can be edited and merged with ordinary tools — *Concurrency*
- [#49](https://github.com/truffio/project-planner/issues/49) A plan written for an unknown format version is reported — *Failure & recovery*

### [#4](https://github.com/truffio/project-planner/issues/4) Validate planning files and get precise errors
- [#50](https://github.com/truffio/project-planner/issues/50) An agent can check its own files without the viewer — *Main flow*
- [#51](https://github.com/truffio/project-planner/issues/51) Each problem points to the exact place and says what is expected — *Failure & recovery*
- [#52](https://github.com/truffio/project-planner/issues/52) Results built without an unusable entry say so — *Failure & recovery*

### [#5](https://github.com/truffio/project-planner/issues/5) Record where each value comes from (proposed or from the source)
- [#53](https://github.com/truffio/project-planner/issues/53) The owner can tell proposed values from source facts — *Main flow*
- [#54](https://github.com/truffio/project-planner/issues/54) The owner can confirm a proposed value — *Main flow*
- [#55](https://github.com/truffio/project-planner/issues/55) A source claim without a reference is caught — *Failure & recovery*

### [#6](https://github.com/truffio/project-planner/issues/6) Capture features and project requirements with stable IDs
- [#56](https://github.com/truffio/project-planner/issues/56) Requirements are recorded in the ReqViewer format — *Main flow*
- [#57](https://github.com/truffio/project-planner/issues/57) Tasks link to requirements, and broken links are caught — *Failure & recovery*
- [#58](https://github.com/truffio/project-planner/issues/58) A requirement can point to its source document — *Edge case*

## [#7](https://github.com/truffio/project-planner/issues/7) Shape the work

### [#8](https://github.com/truffio/project-planner/issues/8) Build a WBS hierarchy, with milestones, before any estimate
- [#59](https://github.com/truffio/project-planner/issues/59) A plan with structure only is valid and viewable — *Main flow*
- [#60](https://github.com/truffio/project-planner/issues/60) Group figures are derived, never added up naively — *Main flow*
- [#61](https://github.com/truffio/project-planner/issues/61) A dependency on a group is refused with the group named — *Failure & recovery*
- [#62](https://github.com/truffio/project-planner/issues/62) A 10,000-task plan schedules in under 2 seconds — *Context (device/language/accessibility)*

### [#9](https://github.com/truffio/project-planner/issues/9) Size tasks by effort or duration, in hours or days
- [#63](https://github.com/truffio/project-planner/issues/63) Effort and duration tasks follow the agreed rules — *Main flow*
- [#64](https://github.com/truffio/project-planner/issues/64) Entered values and units are kept as written — *Edge case*
- [#65](https://github.com/truffio/project-planner/issues/65) An effort task with nobody on it is flagged, not guessed — *Edge case*

### [#10](https://github.com/truffio/project-planner/issues/10) Link tasks with FS/SS/FF/SF dependencies and lead/lag
- [#66](https://github.com/truffio/project-planner/issues/66) All four dependency types honour their lead or lag — *Main flow*
- [#67](https://github.com/truffio/project-planner/issues/67) Loops and broken dependencies are refused clearly — *Failure & recovery*

### [#11](https://github.com/truffio/project-planner/issues/11) See what's missing in an incomplete plan
- [#68](https://github.com/truffio/project-planner/issues/68) Every gap is listed and nothing is invented — *Main flow*
- [#69](https://github.com/truffio/project-planner/issues/69) A partial plan never looks complete — *Edge case*

### [#12](https://github.com/truffio/project-planner/issues/12) Organise work under several top-level structures
- [#70](https://github.com/truffio/project-planner/issues/70) Work can be tagged with several structures and still counted once — *Main flow*

### [#13](https://github.com/truffio/project-planner/issues/13) Define deliverables and link them to tasks and milestones
- [#71](https://github.com/truffio/project-planner/issues/71) Deliverables link to the work that produces them — *Main flow*

## [#14](https://github.com/truffio/project-planner/issues/14) Calculate the plan

### [#15](https://github.com/truffio/project-planner/issues/15) Define the working calendar
- [#72](https://github.com/truffio/project-planner/issues/72) The working calendar shapes the dates as defined — *Main flow*
- [#73](https://github.com/truffio/project-planner/issues/73) An impossible calendar is reported and the plan still shows — *Failure & recovery*
- [#74](https://github.com/truffio/project-planner/issues/74) A project starting on a non-working day is handled and explained — *Edge case*

### [#16](https://github.com/truffio/project-planner/issues/16) Get an up-to-date schedule automatically when files change
- [#75](https://github.com/truffio/project-planner/issues/75) Saving a file is enough to update the results — *Main flow*
- [#76](https://github.com/truffio/project-planner/issues/76) Results are never shown as current while being recalculated — *Failure & recovery*
- [#77](https://github.com/truffio/project-planner/issues/77) Scheduling ignores capacity and keeps overloads visible — *Main flow*

### [#17](https://github.com/truffio/project-planner/issues/17) Staff tasks with role needs, then named people
- [#78](https://github.com/truffio/project-planner/issues/78) Role needs come first, named people later — *Main flow*
- [#79](https://github.com/truffio/project-planner/issues/79) Allocation limits and duplicates are enforced — *Failure & recovery*

### [#18](https://github.com/truffio/project-planner/issues/18) See each person's loading and overloads
- [#80](https://github.com/truffio/project-planner/issues/80) Each person's loading shows overloads at their true value — *Main flow*
- [#81](https://github.com/truffio/project-planner/issues/81) Summaries keep average, peak and assigned work apart — *Edge case*

### [#19](https://github.com/truffio/project-planner/issues/19) Estimate labour cost per task, group and project
- [#82](https://github.com/truffio/project-planner/issues/82) Costs follow each person's own hours and rate — *Main flow*
- [#83](https://github.com/truffio/project-planner/issues/83) Changing a rate changes costs, not dates — *Main flow*
- [#84](https://github.com/truffio/project-planner/issues/84) Missing rates make the total visibly incomplete — *Edge case*
- [#85](https://github.com/truffio/project-planner/issues/85) The reporting unit changes the presentation only — *Main flow*

## [#20](https://github.com/truffio/project-planner/issues/20) View the plan

### [#21](https://github.com/truffio/project-planner/issues/21) Open the viewer on a project folder and see which branch it shows
- [#86](https://github.com/truffio/project-planner/issues/86) The viewer opens on any project folder and names the branch — *Main flow*
- [#87](https://github.com/truffio/project-planner/issues/87) The viewer cannot change the plan — *Permission*
- [#88](https://github.com/truffio/project-planner/issues/88) An empty folder explains what to do and waits — *Edge case*

### [#22](https://github.com/truffio/project-planner/issues/22) Browse the WBS
- [#89](https://github.com/truffio/project-planner/issues/89) The WBS shows the plan's hierarchy and key figures — *Main flow*
- [#90](https://github.com/truffio/project-planner/issues/90) Browsing a 10,000-task WBS stays fluid — *Context (device/language/accessibility)*

### [#23](https://github.com/truffio/project-planner/issues/23) See the Gantt
- [#91](https://github.com/truffio/project-planner/issues/91) The Gantt shows bars, milestones, groups, dependencies and non-working days — *Main flow*
- [#92](https://github.com/truffio/project-planner/issues/92) Gantt dates are results, not inputs — *Permission*

### [#24](https://github.com/truffio/project-planner/issues/24) Select a task once and see it in every view
- [#93](https://github.com/truffio/project-planner/issues/93) Selecting a task selects it everywhere — *Main flow*

### [#25](https://github.com/truffio/project-planner/issues/25) Viewer follows file edits and branch switches
- [#94](https://github.com/truffio/project-planner/issues/94) The viewer follows edits and branch switches by itself — *Main flow*
- [#95](https://github.com/truffio/project-planner/issues/95) An agent editing while the owner watches never leaves a broken view — *Concurrency*

### [#26](https://github.com/truffio/project-planner/issues/26) Switch views from the View menu
- [#96](https://github.com/truffio/project-planner/issues/96) The View menu switches between all views — *Main flow*
- [#97](https://github.com/truffio/project-planner/issues/97) The View menu reaches the secondary controls — *Main flow*

### [#27](https://github.com/truffio/project-planner/issues/27) Inspect a task's details
- [#98](https://github.com/truffio/project-planner/issues/98) Double-clicking a task explains it in full — *Main flow*

### [#28](https://github.com/truffio/project-planner/issues/28) Browse requirements as a tree with their tasks
- [#99](https://github.com/truffio/project-planner/issues/99) Requirements can be browsed as a tree down to the tasks — *Main flow*
- [#100](https://github.com/truffio/project-planner/issues/100) Coverage gaps are visible without false alarms — *Edge case*

### [#29](https://github.com/truffio/project-planner/issues/29) Scroll the WBS and Gantt together and the timeline sideways
- [#101](https://github.com/truffio/project-planner/issues/101) The WBS and Gantt scroll together vertically — *Main flow*
- [#102](https://github.com/truffio/project-planner/issues/102) The timeline scrolls sideways on its own and keeps its place — *Main flow*

### [#30](https://github.com/truffio/project-planner/issues/30) Zoom the time axis from an on-screen control
- [#103](https://github.com/truffio/project-planner/issues/103) The on-screen zoom changes the time scale only — *Main flow*
- [#104](https://github.com/truffio/project-planner/issues/104) The zoom control is the same everywhere and never hides the scale — *Context (device/language/accessibility)*

### [#31](https://github.com/truffio/project-planner/issues/31) Choose and order the WBS columns
- [#105](https://github.com/truffio/project-planner/issues/105) The owner chooses and orders the WBS columns — *Main flow*
- [#106](https://github.com/truffio/project-planner/issues/106) The column choice is kept and can be reset — *Edge case*

### [#32](https://github.com/truffio/project-planner/issues/32) See the project settings
- [#107](https://github.com/truffio/project-planner/issues/107) Project info shows the settings behind the results — *Main flow*

### [#33](https://github.com/truffio/project-planner/issues/33) Find a task by name or ID
- [#108](https://github.com/truffio/project-planner/issues/108) Find jumps to any task by name or ID — *Main flow*
- [#109](https://github.com/truffio/project-planner/issues/109) Find is immediate on large plans — *Context (device/language/accessibility)*

### [#34](https://github.com/truffio/project-planner/issues/34) See which entries could not be used, without losing the view
- [#110](https://github.com/truffio/project-planner/issues/110) A bad entry never hides the rest of the plan — *Failure & recovery*
- [#111](https://github.com/truffio/project-planner/issues/111) The owner can see what was not used and what was done instead — *Failure & recovery*

### [#35](https://github.com/truffio/project-planner/issues/35) See the whole team's loading over time
- [#112](https://github.com/truffio/project-planner/issues/112) The team's loading curve shows the staffing shape — *Main flow*
- [#113](https://github.com/truffio/project-planner/issues/113) Unnamed needs and sprint teams are counted visibly — *Edge case*
- [#114](https://github.com/truffio/project-planner/issues/114) The team curve zooms and scrolls through time — *Main flow*

## [#36](https://github.com/truffio/project-planner/issues/36) Plan technical work in sprints

### [#37](https://github.com/truffio/project-planner/issues/37) Record the technical backlog with estimates
- [#115](https://github.com/truffio/project-planner/issues/115) The technical backlog is recorded with estimates — *Main flow*
- [#116](https://github.com/truffio/project-planner/issues/116) An unestimated item is flagged and left out of totals — *Edge case*
- [#117](https://github.com/truffio/project-planner/issues/117) Backlog items do not appear as WBS lines — *Main flow*

### [#38](https://github.com/truffio/project-planner/issues/38) Define a sprint series with parallel tracks
- [#118](https://github.com/truffio/project-planner/issues/118) A sprint series lays out periodic sprints on parallel tracks — *Main flow*
- [#119](https://github.com/truffio/project-planner/issues/119) Later phases follow the end of the sprint series — *Main flow*

### [#39](https://github.com/truffio/project-planner/issues/39) Know each sprint's capacity from its team
- [#120](https://github.com/truffio/project-planner/issues/120) Sprint capacity comes from the team and the calendar — *Main flow*
- [#121](https://github.com/truffio/project-planner/issues/121) A track with nobody on it is flagged, not guessed — *Edge case*

### [#40](https://github.com/truffio/project-planner/issues/40) Place items in sprints and see each sprint's load
- [#122](https://github.com/truffio/project-planner/issues/122) Each sprint's load is shown against its capacity — *Main flow*
- [#123](https://github.com/truffio/project-planner/issues/123) Placing an item twice is reported — *Failure & recovery*

### [#41](https://github.com/truffio/project-planner/issues/41) Know how many sprints are needed and when development ends
- [#124](https://github.com/truffio/project-planner/issues/124) The toolkit tells how many sprints are needed and when development ends — *Main flow*
- [#125](https://github.com/truffio/project-planner/issues/125) Growing the backlog moves the end of development and what follows — *Edge case*

### [#42](https://github.com/truffio/project-planner/issues/42) See sprint series in the WBS and Gantt
- [#126](https://github.com/truffio/project-planner/issues/126) Sprints appear in the Gantt as one row per track — *Main flow*

### [#43](https://github.com/truffio/project-planner/issues/43) Browse the backlog and sprints on the sprint board
- [#127](https://github.com/truffio/project-planner/issues/127) The sprint board shows how the technical work is packaged — *Main flow*
- [#128](https://github.com/truffio/project-planner/issues/128) The sprint board cannot be used to change the plan — *Permission*

## [#158](https://github.com/truffio/project-planner/issues/158) Organize project requirements in a register

### [#159](https://github.com/truffio/project-planner/issues/159) See requirements as a register
- [#174](https://github.com/truffio/project-planner/issues/174) The register shows requirements, titles and notes as arranged — *Main flow*
- [#175](https://github.com/truffio/project-planner/issues/175) New requirements appear at the bottom, each exactly once — *Edge case*
- [#176](https://github.com/truffio/project-planner/issues/176) A register entry for a missing requirement is left out and reported — *Failure & recovery*
- [#177](https://github.com/truffio/project-planner/issues/177) The register shows no tasks or coverage — *Main flow*

### [#160](https://github.com/truffio/project-planner/issues/160) Add titles and notes to the register
- [#178](https://github.com/truffio/project-planner/issues/178) The owner adds, renames and deletes titles and notes — *Main flow*
- [#179](https://github.com/truffio/project-planner/issues/179) Titles and notes are never mistaken for requirements — *Main flow*

### [#161](https://github.com/truffio/project-planner/issues/161) Arrange the register by moving and indenting rows
- [#180](https://github.com/truffio/project-planner/issues/180) The owner moves rows and indents several at once — *Main flow*
- [#181](https://github.com/truffio/project-planner/issues/181) The outline stays well formed — *Edge case*
- [#182](https://github.com/truffio/project-planner/issues/182) The arrangement is kept in the plan files — *Main flow*

### [#162](https://github.com/truffio/project-planner/issues/162) Tag rows in columns I define
- [#183](https://github.com/truffio/project-planner/issues/183) The owner defines columns and tags any row — *Main flow*
- [#184](https://github.com/truffio/project-planner/issues/184) Removing a column removes only its tags — *Edge case*
- [#185](https://github.com/truffio/project-planner/issues/185) Columns and tags written by an agent appear in the register — *Main flow*

### [#163](https://github.com/truffio/project-planner/issues/163) Change a requirement in the register
- [#186](https://github.com/truffio/project-planner/issues/186) The owner corrects a requirement in the register — *Main flow*
- [#187](https://github.com/truffio/project-planner/issues/187) A requirement's ID cannot be changed — *Permission*
- [#188](https://github.com/truffio/project-planner/issues/188) A change by an agent shows in the register — *Concurrency*

### [#164](https://github.com/truffio/project-planner/issues/164) Write or delete a requirement in the register
- [#189](https://github.com/truffio/project-planner/issues/189) The owner writes a new requirement where it belongs — *Main flow*
- [#190](https://github.com/truffio/project-planner/issues/190) The owner deletes a requirement after confirming — *Failure & recovery*

### [#165](https://github.com/truffio/project-planner/issues/165) Edits made in the viewer are saved to the plan files
- [#191](https://github.com/truffio/project-planner/issues/191) Every viewer edit is in the files at once, as a small change — *Main flow*
- [#192](https://github.com/truffio/project-planner/issues/192) Edits by the owner and an agent in the same file are both kept — *Concurrency*
- [#193](https://github.com/truffio/project-planner/issues/193) An edit that clashes with an agent's change is not lost — *Failure & recovery*
- [#194](https://github.com/truffio/project-planner/issues/194) Saving works even if a plan file was read-only — *Failure & recovery*

### [#166](https://github.com/truffio/project-planner/issues/166) "Requirement type" is named plainly
- [#195](https://github.com/truffio/project-planner/issues/195) The requirement type has its own plain name — *Main flow*
- [#196](https://github.com/truffio/project-planner/issues/196) A record still using Type keeps working — *Failure & recovery*

### [#167](https://github.com/truffio/project-planner/issues/167) Requirements and tasks hold no links
- [#197](https://github.com/truffio/project-planner/issues/197) Requirements and tasks carry no links, and nothing reports coverage — *Main flow*
- [#198](https://github.com/truffio/project-planner/issues/198) An older plan with links still opens — *Failure & recovery*

### [#168](https://github.com/truffio/project-planner/issues/168) All requirements in one file, with the level as a field
- [#199](https://github.com/truffio/project-planner/issues/199) All requirements live in one file, each with its level — *Main flow*
- [#200](https://github.com/truffio/project-planner/issues/200) A plan with level files still opens — *Failure & recovery*

### [#169](https://github.com/truffio/project-planner/issues/169) Add any kind of row with one "+ Element" button
- [#201](https://github.com/truffio/project-planner/issues/201) One "+ Element" button adds a row of the chosen type — *Main flow*
- [#202](https://github.com/truffio/project-planner/issues/202) An empty new row can be dropped — *Edge case*

### [#170](https://github.com/truffio/project-planner/issues/170) Arrange rows with the keyboard and by dragging
- [#203](https://github.com/truffio/project-planner/issues/203) The owner selects and arranges rows from the keyboard — *Main flow*
- [#204](https://github.com/truffio/project-planner/issues/204) The owner drags rows by a handle that is easy to find — *Context (device/language/accessibility)*

### [#171](https://github.com/truffio/project-planner/issues/171) Edit a requirement in its row or in the details panel
- [#205](https://github.com/truffio/project-planner/issues/205) The owner fixes wording in the row and other fields in the panel — *Main flow*
- [#206](https://github.com/truffio/project-planner/issues/206) The row and the details panel always agree — *Concurrency*

### [#172](https://github.com/truffio/project-planner/issues/172) Suggest tags already used in a column
- [#207](https://github.com/truffio/project-planner/issues/207) Tag cells suggest the values already used in their column — *Main flow*

#173 (choose or edit a new requirement's ID) is planned for later, outside M4; it gets objectives when it is scheduled.

## [#259](https://github.com/truffio/project-planner/issues/259) Talk to the plan through an AI assistant

Objectives that involve the assistant are demonstrated with a real AI assistant using the planner (Claude Code as the reference assistant); what they check is what the owner sees in the chat and in the viewer, and what is in the plan afterwards.

### [#242](https://github.com/truffio/project-planner/issues/242) Use the planner from my AI assistant
- [#264](https://github.com/truffio/project-planner/issues/264) An assistant with only the planner changes a plan without knowing the file format — *Main flow*
- [#265](https://github.com/truffio/project-planner/issues/265) A change made by the assistant appears in the open viewer by itself — *Main flow*
- [#266](https://github.com/truffio/project-planner/issues/266) The owner can keep editing in the viewer while the assistant works — *Concurrency*
- [#267](https://github.com/truffio/project-planner/issues/267) Every kind of plan data in this epic can be changed through the assistant — *Main flow*

### [#243](https://github.com/truffio/project-planner/issues/243) Ask the assistant questions about the plan
- [#268](https://github.com/truffio/project-planner/issues/268) The assistant's figures match what the viewer shows — *Main flow*
- [#269](https://github.com/truffio/project-planner/issues/269) Asked why a date is what it is, the assistant names what drives it — *Main flow*
- [#270](https://github.com/truffio/project-planner/issues/270) Answers reflect a change made a moment ago — *Concurrency*
- [#271](https://github.com/truffio/project-planner/issues/271) Incomplete results are reported as incomplete, never guessed — *Edge case*

### [#244](https://github.com/truffio/project-planner/issues/244) Build the WBS by talking
- [#272](https://github.com/truffio/project-planner/issues/272) A first WBS is built from a brief, and each item records where it came from — *Main flow*
- [#273](https://github.com/truffio/project-planner/issues/273) Items are renamed, moved and deleted on request, and IDs stay permanent — *Main flow*
- [#274](https://github.com/truffio/project-planner/issues/274) Nothing the brief does not give is presented as a fact — *Edge case*

### [#245](https://github.com/truffio/project-planner/issues/245) Size and estimate tasks by talking
- [#275](https://github.com/truffio/project-planner/issues/275) A size the owner states is kept in its unit and recorded as the owner's — *Main flow*
- [#276](https://github.com/truffio/project-planner/issues/276) Estimates the assistant works out are proposed, with its reasoning — *Main flow*
- [#277](https://github.com/truffio/project-planner/issues/277) Sizing can be switched between effort and duration, and cleared — *Edge case*
- [#278](https://github.com/truffio/project-planner/issues/278) A size without a unit is refused — *Failure & recovery*

### [#246](https://github.com/truffio/project-planner/issues/246) Set dependencies by talking
- [#279](https://github.com/truffio/project-planner/issues/279) Dependencies of every type, with lag or lead, are set, changed and removed — *Main flow*
- [#280](https://github.com/truffio/project-planner/issues/280) Impossible dependencies are refused with the items named — *Failure & recovery*

### [#247](https://github.com/truffio/project-planner/issues/247) Put people and staffing needs on tasks by talking
- [#281](https://github.com/truffio/project-planner/issues/281) People and staffing needs are put on tasks, changed and removed — *Main flow*
- [#282](https://github.com/truffio/project-planner/issues/282) Unknown people and out-of-range percentages are refused — *Failure & recovery*
- [#283](https://github.com/truffio/project-planner/issues/283) A staffing need never counts as anyone's loading — *Edge case*

### [#248](https://github.com/truffio/project-planner/issues/248) Write, change and delete requirements by talking
- [#284](https://github.com/truffio/project-planner/issues/284) Requirements are extracted from a document with their source, and formulated ones are proposed — *Main flow*
- [#285](https://github.com/truffio/project-planner/issues/285) Requirement fields are changed, and multi-line statements stay multi-line — *Main flow*
- [#286](https://github.com/truffio/project-planner/issues/286) A deleted requirement's ID is never given again — *Edge case*

### [#249](https://github.com/truffio/project-planner/issues/249) Organize and tag the register by talking
- [#287](https://github.com/truffio/project-planner/issues/287) The register is arranged by request with the same result as by hand — *Main flow*
- [#288](https://github.com/truffio/project-planner/issues/288) Columns and tags are managed by request, many rows at a time — *Main flow*
- [#289](https://github.com/truffio/project-planner/issues/289) A requirement appears at most once after any rearrangement — *Edge case*

### [#250](https://github.com/truffio/project-planner/issues/250) Know who each value comes from, and accept proposals in the chat
- [#290](https://github.com/truffio/project-planner/issues/290) Every value the assistant writes says who it comes from — *Main flow*
- [#291](https://github.com/truffio/project-planner/issues/291) "Keep those" confirms exactly the values the owner names — *Main flow*
- [#292](https://github.com/truffio/project-planner/issues/292) No value becomes confirmed unless the owner said so — *Permission*
- [#293](https://github.com/truffio/project-planner/issues/293) Correcting a proposal makes the value the owner's — *Edge case*
- [#294](https://github.com/truffio/project-planner/issues/294) The owner can ask which values are still proposed — *Main flow*

### [#251](https://github.com/truffio/project-planner/issues/251) See proposed values stand out in the viewer
- [#295](https://github.com/truffio/project-planner/issues/295) Proposed values are in italics in every view that shows them — *Main flow*
- [#296](https://github.com/truffio/project-planner/issues/296) Proposed values stand out without relying on colour — *Context (device/language/accessibility)*
- [#297](https://github.com/truffio/project-planner/issues/297) A confirmed value stops standing out at once — *Main flow*
- [#298](https://github.com/truffio/project-planner/issues/298) The details say where each value came from — *Main flow*

### [#252](https://github.com/truffio/project-planner/issues/252) The assistant can't damage my plan
- [#299](https://github.com/truffio/project-planner/issues/299) An invalid change is refused, nothing is saved, and the reason can be passed on — *Failure & recovery*
- [#300](https://github.com/truffio/project-planner/issues/300) Before something others depend on is deleted, the owner is told and asked — *Main flow*
- [#301](https://github.com/truffio/project-planner/issues/301) Simultaneous changes to the same item never silently overwrite each other — *Concurrency*
- [#302](https://github.com/truffio/project-planner/issues/302) A change touches only the item it concerns — *Main flow*

### [#253](https://github.com/truffio/project-planner/issues/253) Learn how to work with the assistant
- [#303](https://github.com/truffio/project-planner/issues/303) A new user connects an assistant and makes a first change from the page alone — *Main flow*
- [#304](https://github.com/truffio/project-planner/issues/304) The page and the agent instructions describe the agreed way of working, without Git — *Main flow*

### [#254](https://github.com/truffio/project-planner/issues/254) Manage people and rates by talking
- [#305](https://github.com/truffio/project-planner/issues/305) People are added, changed and removed by request — *Main flow*
- [#306](https://github.com/truffio/project-planner/issues/306) A person still on tasks is not removed without the owner's say-so — *Edge case*

### [#255](https://github.com/truffio/project-planner/issues/255) Plan sprints by talking
- [#307](https://github.com/truffio/project-planner/issues/307) Sprint series, tracks, backlog and placements are set up by request — *Main flow*
- [#308](https://github.com/truffio/project-planner/issues/308) Overfilling a sprint by request shows it as over capacity — *Edge case*

### [#256](https://github.com/truffio/project-planner/issues/256) Change the working calendar by talking
- [#309](https://github.com/truffio/project-planner/issues/309) The working calendar is changed by request, and settings reset to their defaults — *Main flow*
- [#310](https://github.com/truffio/project-planner/issues/310) Calendar changes get the same checks as in the Working calendar view — *Failure & recovery*

### [#257](https://github.com/truffio/project-planner/issues/257) Change plan settings by talking
- [#311](https://github.com/truffio/project-planner/issues/311) Plan settings are read and changed by request, and reset to their defaults — *Main flow*
- [#312](https://github.com/truffio/project-planner/issues/312) An invalid plan setting is refused with the reason — *Failure & recovery*

### [#258](https://github.com/truffio/project-planner/issues/258) Create, list and open plans from the chat
- [#313](https://github.com/truffio/project-planner/issues/313) Plans are created, listed and opened from the chat — *Main flow*
- [#314](https://github.com/truffio/project-planner/issues/314) When the assistant opens another plan, the viewer follows — *Main flow*

### [#261](https://github.com/truffio/project-planner/issues/261) Review the list of proposed values
- [#315](https://github.com/truffio/project-planner/issues/315) The "n proposed" count and list match the plan's proposed values — *Main flow*
- [#316](https://github.com/truffio/project-planner/issues/316) Clicking a proposed value selects it and opens its details — *Main flow*
- [#317](https://github.com/truffio/project-planner/issues/317) The list follows confirmations and changes as they happen — *Concurrency*

### [#262](https://github.com/truffio/project-planner/issues/262) See what the assistant just changed
- [#318](https://github.com/truffio/project-planner/issues/318) Rows the assistant changed are marked, and the mark goes away — *Main flow*
- [#319](https://github.com/truffio/project-planner/issues/319) Each change by the assistant is summed up in a short notice — *Main flow*
- [#320](https://github.com/truffio/project-planner/issues/320) The owner's own edits raise no mark and no notice — *Edge case*

### [#263](https://github.com/truffio/project-planner/issues/263) A plan outside Git shows no branch chip
- [#321](https://github.com/truffio/project-planner/issues/321) The header mentions Git only for a plan that is in Git — *Main flow*

## Criteria sharpened (confirmed, D41)

- #16: AC "results reflect it" had no time bound — objective proposes **within 5 s of saving on a 10,000-task plan**, confirmed (D41).
- #22: AC "stays responsive" sharpened to **expand/collapse/scroll respond within 0.5 s on a 10,000-task plan**, confirmed (D41).
- #33: AC "without noticeable delay" sharpened to **match list updates within 0.5 s per keystroke on a 10,000-task plan**, confirmed (D41).

- #242 (M5): AC "appears without any action" sharpened to **within 5 s of the assistant's change on a 10,000-task plan**, as D41 (to be confirmed).
- #262 (M5): AC "fades after about a minute" sharpened to **60 s**; "closes on its own" to **within 10 s** (to be confirmed).

- #170 (M4): AC "large enough to see and grab easily" sharpened to **at least 25% larger than the handle first proposed**, as asked in the UI review of 2026-12-05 (to be confirmed).

## Superseded by the requirements register (D48–D50)

These closed objectives describe behaviour that no longer applies; their replacements are listed.

- [#56](https://github.com/truffio/project-planner/issues/56) Requirements are recorded in the ReqViewer format: level files give way to one requirements file (D50) → #199, #200.
- [#57](https://github.com/truffio/project-planner/issues/57) Tasks link to requirements, and broken links are caught: tasks hold no links (D49) → #197, #198.
- [#99](https://github.com/truffio/project-planner/issues/99) Requirements can be browsed as a tree down to the tasks: replaced by the register (D45, D48) → #174, #177.
- [#100](https://github.com/truffio/project-planner/issues/100) Coverage gaps are visible without false alarms: a requirement without tasks is not a gap (D48) → #177, #197.

## Not covered

- Planning skills (D24), resource leveling (D25), progress tracking (D26), tablet and remote access (D18): deferred, not in the backlog.
- Open rules on #12 and #17 are now settled (D42); objectives #70 and #78 cover them.
- #173 Choose or edit a new requirement's ID: later, outside M4.
- Undo in the viewer (D47) and filtering or sorting by tag (D45): later, not in the backlog yet.
- Talking to the plan: version control of plans, undo of AI changes, "what if" questions (D60, D63), files in the cloud and invited users (D55, D58): future features, not in the backlog.
