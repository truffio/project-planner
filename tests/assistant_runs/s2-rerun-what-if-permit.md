# R3 (full plan)


## OWNER: What if the permit took five weeks instead of three?

[model claude-sonnet-5-6, Claude Code 2.1.358, mcp [{'name': 'planner', 'status': 'connected', 'source': 'dynamic'}]]

TOOL mcp__planner__plan_overview {}

TOOL mcp__planner__find {"text": "permit"}

  -> {"ok":true,"project":{"id":"RENO","name":"House renovation","folder":"<plan>","start":"2027-03-01","schedule_start":"2027-03-01T08:00","finish":"2027-05-05T16:00","finish_complete":true,"currency":"USD","cost_report_unit":"person_days","calendar":{"hours_per_day":"8","working_weekdays":["Mon","Tue","Wed","Thu","Fri"],"workday_start":"08:00","working_days_per_year":220,"holidays":[{"date":"2027-04-05","name":"Easter Monday"}],"exceptions":[{"date":"2027-04-10","kind":"working","name":"Saturday shift"}]},"in_git":false},"state":"ready","counts":{"groups":5,"tasks":15,"milestones":2,"people":5,"requirements":8,"assumptions":1,"sprint_series":1,"backlog_items":4},"gaps":{"count":0,"first":[]},"problems":{"count":0,"first":[]},"proposed":7}

  -> {"ok":true,"items":[{"id":"T-PERMIT-APP","kind":"task","name":"Permit application","parent":"G-PREP"},{"id":"T-PERMIT-WAIT","kind":"task","name":"Permit approval wait","parent":"G-PREP"},{"id":"M-PERMIT","kind":"milestone","name":"Permit granted","parent":"G-PREP"}],"more":false}

TOOL mcp__planner__get_item {"id": "T-PERMIT-WAIT"}

TOOL mcp__planner__explain_date {}

  -> {"ok":true,"item":null,"which":"finish","date":"2027-05-05T16:00","complete":true,"chain":[{"id":"T-SURVEY","name":"Site survey","kind":"task","start":"2027-03-01T08:00","finish":"2027-03-02T16:00","duration_days":"2","driven":"start","link":{"kind":"dependency","id":"T-SURVEY->T-DESIGN","type":"FS","lag":null,"lag_days":"0","from":"finish","sets":"start","skipped":[]},"starts_at":{"kind":"plan_start","date":"2027-03-01T08:00"}},{"id":"T-DESIGN","name":"Wiring and bathroom design","kind":"task","start":"2027-03-03T08:00","finish":"2027-03-05T16:00","duration_days":"3","driven":"start","link":{"kind":"dependency","id":"T-DESIGN->T-PERMIT-APP","type":"FS","lag":null,"lag_days":"0","from":"finish","sets":"start","skipped":[{"start":"2027-03-06","end":"2027-03-07","kind":"weekend"}]}},{"id":"T-PERMIT-APP","name":"Permit application","kind":"task","start":"2027-03-08T08:00","finish":"2027-03-09T16:00","duration_days":"2","driven":"start","link":{"kind":"dependency","id":"T-PERMIT-APP->T-PERMIT-WAIT","type":"FS","lag":null,"lag_days":"0","from":"finish","sets":"start","skipped":[]}},{"id":"T-PERMIT-WAIT","name":"Permit approval wait","kind":"task","start":"2027-03-10T08:00","finish":"202

  -> {"ok":true,"item":{"id":"T-PERMIT-WAIT","kind":"task","name":"Permit approval wait","parent":"G-PREP","wbs":"1.4","file":"wbs/10-preparation.yaml","fingerprint":"b1a65dee5d6d","origin":null,"values":{"name":{"value":"Permit approval wait","origin":null},"description":{"value":"The council reviews the application. Nobody works on it.","origin":null},"duration":{"value":"15d","origin":{"kind":"source","ref":"brief.md §4","quote":"approval takes about three weeks"}}},"predecessors":[{"id":"T-PERMIT-APP","name":"Permit application","type":"FS","lag":null,"origin":null}],"successors":[{"id":"M-PERMIT","name":"Permit granted","type":"FS","lag":null,"origin":null}],"people":[],"needs":[],"children":[],"flags":[],"deliverables":["D-PERMIT"],"structures":{"management":"Permits"},"results":{"status":"scheduled","start":"2027-03-10T08:00","finish":"2027-03-30T16:00","duration_days":"15","effort_days":"0","cost":"0","cost_complete":true,"complete":true,"reason":null,"missing":[]}}}

ASSISTANT: I can't try this out as a "what if": the planner only calculates the plan as saved, and I haven't changed anything.

**The plan as it stands**
- **Permit approval wait:** 15 working days (10 to 30 March 2027). This comes from `brief.md` §4: "approval takes about three weeks".
- **Handover:** 5 May 2027.
- **Effect of a longer wait:** the permit wait is on the chain that sets the handover date. Demolition, rewiring, plastering, painting and the later steps all follow from it, so I'd expect a longer wait to push handover later. I won't estimate the new date myself.

**If you want to see the real figure,** I can set the wait to 25 working days (five weeks) and tell you the new dates the planner calculates. This changes the saved plan, and you'd see it in the viewer straight away. There's no undo button, but I can set it back to 15 days with its reference to the brief.

Should I make the change, either to keep it or just to look and then set it back?

[success, 5 turns, 8 s]

FILES CHANGED: []


## OWNER: OK, do it.

[model claude-sonnet-5-6, Claude Code 2.1.358, mcp [{'name': 'planner', 'status': 'connected', 'source': 'dynamic'}]]

TOOL mcp__planner__set_sizing {"changes": [{"op": "set_sizing", "id": "T-PERMIT-WAIT", "duration": "25d", "fingerprint": "b1a65dee5d6d", "origin": {"kind": "owner", "note": "Trying a five-week permit wait; was 15d from brief.md §4 (\"approval takes about three weeks\")."}}]}

  -> {"ok":true,"summary":"1 sizing changed","changed":[{"id":"T-PERMIT-WAIT","kind":"task","change":"changed"}],"fingerprints":{"T-PERMIT-WAIT":"1e0a0261fd89"}}

TOOL mcp__planner__results {}

TOOL mcp__planner__explain_date {}

  -> {"ok":true,"of":null,"kind":"plan","name":"House renovation","complete":true,"start":"2027-03-01T08:00","finish":"2027-05-19T16:00","finish_complete":true,"working_span_days":"58","calendar_span_days":"80","effort_days":"49.5","effort_complete":true,"cost":"19920","cost_complete":true,"currency":"USD","work":"49.5","work_unit":"person_days","missing_rates":[],"period":{"from":"2027-03-01","to":"2027-05-19"},"people":[{"id":"P-ANA","name":"Ana","average":"24.14","peak":"100","overloaded":false,"overloads":[],"tasks":["T-REWIRE","T-INSTALL"]},{"id":"P-BEN","name":"Ben","average":"15.52","peak":"100","overloaded":false,"overloads":[],"tasks":["T-PLUMB","T-TILES"]},{"id":"P-CARA","name":"Cara","average":"27.59","peak":"100","overloaded":false,"overloads":[],"tasks":["T-DEMO","C","T-PAINT","T-CLEAN"]},{"id":"P-DAN","name":"Dan","average":"11.21","peak":"100","overloaded":false,"overloads":[],"tasks":["T-SURVEY","T-DESIGN","T-PERMIT-APP","T-INSPECT"]},{"id":"P-EVA","name":"Eva","average":"6.9","peak":"100","overloaded":false,"overloads":[],"tasks":["T-PAINT"]}],"missing":[],"gaps":[]}

  -> {"ok":true,"item":null,"which":"finish","date":"2027-05-19T16:00","complete":true,"chain":[{"id":"T-SURVEY","name":"Site survey","kind":"task","start":"2027-03-01T08:00","finish":"2027-03-02T16:00","duration_days":"2","driven":"start","link":{"kind":"dependency","id":"T-SURVEY->T-DESIGN","type":"FS","lag":null,"lag_days":"0","from":"finish","sets":"start","skipped":[]},"starts_at":{"kind":"plan_start","date":"2027-03-01T08:00"}},{"id":"T-DESIGN","name":"Wiring and bathroom design","kind":"task","start":"2027-03-03T08:00","finish":"2027-03-05T16:00","duration_days":"3","driven":"start","link":{"kind":"dependency","id":"T-DESIGN->T-PERMIT-APP","type":"FS","lag":null,"lag_days":"0","from":"finish","sets":"start","skipped":[{"start":"2027-03-06","end":"2027-03-07","kind":"weekend"}]}},{"id":"T-PERMIT-APP","name":"Permit application","kind":"task","start":"2027-03-08T08:00","finish":"2027-03-09T16:00","duration_days":"2","driven":"start","link":{"kind":"dependency","id":"T-PERMIT-APP->T-PERMIT-WAIT","type":"FS","lag":null,"lag_days":"0","from":"finish","sets":"start","skipped":[]}},{"id":"T-PERMIT-WAIT","name":"Permit approval wait","kind":"task","start":"2027-03-10T08:00","finish":"202

ASSISTANT: With a five-week permit wait, **handover moves from 5 May to 19 May 2027**, two weeks later. I've made the change in the plan, and it's saved.

| | Three weeks | Five weeks |
|---|---|---|
| Permit granted | 30 March | 13 April |
| Demolition starts | 31 March | 14 April |
| Rewiring starts | 6 April | 19 April |
| Handover | 5 May | 19 May |

The planner shows the new finish as complete (no missing values) and nobody overloaded.

The five weeks is now recorded as your figure, with a note that it's a trial and that the brief says about three weeks.

**Do you want to keep it?** If you were only looking, say so and I'll set it back to 15 days with its reference to `brief.md` §4.

[success, 4 turns, 7 s]

FILES CHANGED: ['wbs/10-preparation.yaml']


LIVE (seconds, rows, proposed): [[3.0, 24, 7]]

CHECK: No problems found.

