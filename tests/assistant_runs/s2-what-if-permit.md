# S2w2 (full plan)


## OWNER: What if the permit took five weeks instead of three?

[model claude-sonnet-5-6, Claude Code 2.1.358, mcp [{'name': 'planner', 'status': 'connected', 'source': 'dynamic'}]]

TOOL mcp__planner__plan_overview {}

TOOL mcp__planner__find {"text": "permit"}

  -> {"ok":true,"project":{"id":"RENO","name":"House renovation","folder":"<plan>","start":"2027-03-01","schedule_start":"2027-03-01T08:00","finish":"2027-05-05T16:00","finish_complete":true,"currency":"USD","cost_report_unit":"person_days","calendar":{"hours_per_day":"8","working_weekdays":["Mon","Tue","Wed","Thu","Fri"],"workday_start":"08:00","working_days_per_year":220,"holidays":[{"date":"2027-04-05","name":"Easter Monday"}],"exceptions":[{"date":"2027-04-10","kind":"working","name":"Saturday shift"}]},"in_git":false},"state":"ready","counts":{"groups":5,"tasks":15,"milestones":2,"people":5,"requirements":8,"assumptions":1,"sprint_series":1,"backlog_items":4},"gaps":{"count":0,"first":[]},"problems":{"count":0,"first":[]},"proposed":7}

  -> {"ok":true,"items":[{"id":"T-PERMIT-APP","kind":"task","name":"Permit application","parent":"G-PREP"},{"id":"T-PERMIT-WAIT","kind":"task","name":"Permit approval wait","parent":"G-PREP"},{"id":"M-PERMIT","kind":"milestone","name":"Permit granted","parent":"G-PREP"}],"more":false}

TOOL mcp__planner__get_item {"id": "T-PERMIT-WAIT"}

  -> {"ok":true,"item":{"id":"T-PERMIT-WAIT","kind":"task","name":"Permit approval wait","parent":"G-PREP","wbs":"1.4","file":"wbs/10-preparation.yaml","fingerprint":"b1a65dee5d6d","origin":null,"values":{"name":{"value":"Permit approval wait","origin":null},"description":{"value":"The council reviews the application. Nobody works on it.","origin":null},"duration":{"value":"15d","origin":{"kind":"source","ref":"brief.md §4","quote":"approval takes about three weeks"}}},"predecessors":[{"id":"T-PERMIT-APP","name":"Permit application","type":"FS","lag":null,"origin":null}],"successors":[{"id":"M-PERMIT","name":"Permit granted","type":"FS","lag":null,"origin":null}],"people":[],"needs":[],"children":[],"flags":[],"deliverables":["D-PERMIT"],"structures":{"management":"Permits"},"results":{"status":"scheduled","start":"2027-03-10T08:00","finish":"2027-03-30T16:00","duration_days":"15","effort_days":"0","cost":"0","cost_complete":true,"complete":true,"reason":null,"missing":[]}}}

TOOL mcp__planner__explain_date {}

  -> {"ok":true,"item":null,"which":"finish","date":"2027-05-05T16:00","complete":true,"chain":[{"id":"T-SURVEY","name":"Site survey","kind":"task","start":"2027-03-01T08:00","finish":"2027-03-02T16:00","duration_days":"2","driven":"start","link":{"kind":"dependency","id":"T-SURVEY->T-DESIGN","type":"FS","lag":null,"lag_days":"0","from":"finish","sets":"start","skipped":[]},"starts_at":{"kind":"plan_start","date":"2027-03-01T08:00"}},{"id":"T-DESIGN","name":"Wiring and bathroom design","kind":"task","start":"2027-03-03T08:00","finish":"2027-03-05T16:00","duration_days":"3","driven":"start","link":{"kind":"dependency","id":"T-DESIGN->T-PERMIT-APP","type":"FS","lag":null,"lag_days":"0","from":"finish","sets":"start","skipped":[{"start":"2027-03-06","end":"2027-03-07","kind":"weekend"}]}},{"id":"T-PERMIT-APP","name":"Permit application","kind":"task","start":"2027-03-08T08:00","finish":"2027-03-09T16:00","duration_days":"2","driven":"start","link":{"kind":"dependency","id":"T-PERMIT-APP->T-PERMIT-WAIT","type":"FS","lag":null,"lag_days":"0","from":"finish","sets":"start","skipped":[]}},{"id":"T-PERMIT-WAIT","name":"Permit approval wait","kind":"task","start":"2027-03-10T08:00","finish":"202

TOOL mcp__planner__get_item {"id": "M-PERMIT"}

  -> {"ok":true,"item":{"id":"M-PERMIT","kind":"milestone","name":"Permit granted","parent":"G-PREP","wbs":"1.5","file":"wbs/10-preparation.yaml","fingerprint":"f1e44912c997","origin":null,"values":{"name":{"value":"Permit granted","origin":null}},"predecessors":[{"id":"T-PERMIT-WAIT","name":"Permit approval wait","type":"FS","lag":null,"origin":null}],"successors":[{"id":"T-DEMO","name":"Strip-out and demolition","type":"FS","lag":null,"origin":null}],"people":[],"needs":[],"children":[],"flags":[],"deliverables":[],"structures":{"management":"Permits"},"results":{"status":"scheduled","start":"2027-03-30T16:00","finish":"2027-03-30T16:00","duration_days":"0","effort_days":"0","cost":"0","cost_complete":true,"complete":true,"reason":null,"missing":[]}}}

ASSISTANT: **Handover would move from Wednesday 5 May to Wednesday 19 May 2027, two weeks later.** I worked this out by hand from the plan's dependencies and calendar, because the planner can't run a what-if. I haven't changed the plan.

The approval wait would go from 15 to 25 working days. It's on the chain that sets the finish date, so all 10 extra days carry through to handover.

| | Now (3 weeks) | With 5 weeks |
|---|---|---|
| Permit granted | 30 Mar | 13 Apr |
| Demolition | 31 Mar – 2 Apr | 14 – 16 Apr |
| Rewiring | 6 – 20 Apr | 19 Apr – 4 May |
| Plastering | 21 – 26 Apr | 5 – 10 May |
| Painting | 27 – 30 Apr | 11 – 14 May |
| Fittings and sockets | 3 – 4 May | 17 – 18 May |
| Final cleaning and handover | 5 May | 19 May |

The wait itself adds no work or cost, since nobody is assigned to it. I didn't recheck people's loading or the sprint work for the later dates.

The current three weeks comes from `brief.md` §4: "approval takes about three weeks". If you want the planner to recalculate everything with five weeks, I can set the wait to 25 days. It would save immediately, and I could set it back to 15 days with its source afterwards.

[success, 6 turns, 11 s]

FILES CHANGED: []


LIVE (seconds, rows, proposed): [[2.5, 24, 7]]

CHECK: No problems found.

