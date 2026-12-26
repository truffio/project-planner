# Ten example projects

Ten complete, made-up projects that show what the planner can do, from a dinner to a satellite.

**To open one:** double-click `planner.bat`, then *File › Open project…* and choose one of the folders
below (`examples/plans/01-new-meal`, …). You can change anything you like. To get an example back as
it was, run `git restore examples/plans` in the project folder; this undoes your changes to all ten.

| # | Project | Tasks | Sprints | Industry standard | Good for looking at |
|---|---|---|---|---|---|
| 1 | [A new dish for the family gathering](01-new-meal) | 13 | – | – | The basics: evenings of 3 hours, 7 days a week, work in hours, a waiting time without people |
| 2 | [Ruby wedding anniversary party](02-anniversary) | 17 | – | – | People at 25% or 50%, needs such as "3 waiters", overlapping work (negative lag) |
| 3 | [Launching a podcast](03-podcast) | 14 | 5 of 1 week | – | The simplest sprints: one team, two sprints filled by hand, the others forecast |
| 4 | [Opening a neighbourhood café](04-cafe) | 33 | – | FDA Food Code | Permits and deliveries, a working Saturday, a campaign that ends with the opening |
| 5 | [Training to become an airline pilot](05-airline-pilot) | 26 | 8 of 4 weeks | EASA Part-FCL | Sprints that are not software: study blocks in hours; almost two years |
| 6 | [Pantry, an iOS app](06-ios-app) | 18 | 13 of 2 weeks, 2 teams | WCAG 2.2 | Two teams side by side; sprint A2 is too full on purpose |
| 7 | [Building a family house](07-house) | 44 | – | Residential Code (IRC) | Three structures (trade, contract lot, payment), groups in groups, drying times, inspections |
| 8 | [Interactive exhibition](08-museum) | 28 | 10 of 3 weeks, 2 teams | – | **Missing values on purpose**: see how the planner points out gaps and incomplete dates and costs |
| 9 | [Wearable patient monitor](09-patient-monitor) | 34 | 23 of 2 weeks, 3 teams | IEC 62304, ISO 14971 | Decision gates, two rounds of hardware, a clinical study, two standards in one plan |
| 10 | [CubeSat mission](10-cubesat) | 47 | 25, in two series, 4 teams | CubeSat Design Specification | Everything together: two sprint series, 15 people, 20 months, costs per person-year |

Every project has a statement of work, requirements and assumptions, work with dates and people,
deliverables and milestones; six use sprints with a backlog.

## A tour of the views

Start with number 7 (the house) and number 6 (the app).

1. **Statement of work**: what the customer asks for, in broad terms. The same text is in
   `statement-of-work.md` of each folder.
2. **Requirements**: what the project makes of it, precise enough to check, with area and priority.
   Titles, notes and assumptions are in the same outline.
3. **Industry standards** (numbers 4, 5, 6, 7, 9 and 10). To add one yourself: *View › Industry
   standards › Import standard…* and choose the file in `standards-to-import`.
4. **WBS and Gantt**: tasks by *duration* (it takes as long as it takes) and by *effort* (more people
   finish sooner). Select a task to see both kinds in the details.
5. **Loading per person** and **Team loading**: who is overloaded, and when. In the house, Finn the carpenter lays the
   floors and fits the kitchen in the same week of September. Move one of them and watch.
6. **Sprint board**: capacity and load of each sprint, and what is forecast.

Values in *italics* are proposals nobody has accepted yet; the note says why they were proposed.

## Please note

- People, prices, quantities and the "customers" who confirmed values are invented.
- The requirements of the standards are shortened and in our own words, to show the feature. Do not
  use them for a real project: read the official text.
- `standards-to-import` holds a made-up standard.
