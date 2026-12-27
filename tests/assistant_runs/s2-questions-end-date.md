# S2 (full plan)


## OWNER: Why does the project end on this date?

[model claude-sonnet-5-6, Claude Code 2.1.358, mcp [{'name': 'planner', 'status': 'connected', 'source': 'dynamic'}]]

TOOL mcp__planner__plan_overview {}

TOOL mcp__planner__explain_date {}

  -> {"ok":true,"item":null,"which":"finish","date":"2027-05-05T16:00","complete":true,"chain":[{"id":"T-SURVEY","name":"Site survey","kind":"task","start":"2027-03-01T08:00","finish":"2027-03-02T16:00","duration_days":"2","driven":"start","link":{"kind":"dependency","id":"T-SURVEY->T-DESIGN","type":"FS","lag":null,"lag_days":"0","from":"finish","sets":"start","skipped":[]},"starts_at":{"kind":"plan_start","date":"2027-03-01T08:00"}},{"id":"T-DESIGN","name":"Wiring and bathroom design","kind":"task","start":"2027-03-03T08:00","finish":"2027-03-05T16:00","duration_days":"3","driven":"start","link":{"kind":"dependency","id":"T-DESIGN->T-PERMIT-APP","type":"FS","lag":null,"lag_days":"0","from":"finish","sets":"start","skipped":[{"start":"2027-03-06","end":"2027-03-07","kind":"weekend"}]}},{"id":"T-PERMIT-APP","name":"Permit application","kind":"task","start":"2027-03-08T08:00","finish":"2027-03-09T16:00","duration_days":"2","driven":"start","link":{"kind":"dependency","id":"T-PERMIT-APP->T-PERMIT-WAIT","type":"FS","lag":null,"lag_days":"0","from":"finish","sets":"start","skipped":[]}},{"id":"T-PERMIT-WAIT","name":"Permit approval wait","kind":"task","start":"2027-03-10T08:00","finish":"202

  -> {"ok":true,"project":{"id":"RENO","name":"House renovation","folder":"<plan>","start":"2027-03-01","schedule_start":"2027-03-01T08:00","finish":"2027-05-05T16:00","finish_complete":true,"currency":"USD","cost_report_unit":"person_days","calendar":{"hours_per_day":"8","working_weekdays":["Mon","Tue","Wed","Thu","Fri"],"workday_start":"08:00","working_days_per_year":220,"holidays":[{"date":"2027-04-05","name":"Easter Monday"}],"exceptions":[{"date":"2027-04-10","kind":"working","name":"Saturday shift"}]},"in_git":false},"state":"ready","counts":{"groups":5,"tasks":15,"milestones":2,"people":5,"requirements":8,"assumptions":1,"sprint_series":1,"backlog_items":4},"gaps":{"count":0,"first":[]},"problems":{"count":0,"first":[]},"proposed":7}

TOOL mcp__planner__list_proposed {}

  -> {"ok":true,"proposed":[{"item":"T-DEMO","item_kind":"row","name":"Strip-out and demolition","field":"duration","value":"3d","by":"assistant","date":"2026-12-02","note":"one day per floor and one for the bathroom"},{"item":"T-REWIRE","item_kind":"row","name":"Electrical rewiring","field":"effort","value":"12d","by":"assistant","date":"2026-12-02","note":"about 1.5 days per room, 8 rooms"},{"item":"T-PLASTER","item_kind":"row","name":"Plastering","field":"duration","value":"4d","by":"assistant","date":"2026-12-02","note":"half a day per room with two plasterers"},{"item":"P-CARA","item_kind":"person","name":"Cara","field":"hourly_rate","value":"45","by":"assistant","date":"2026-12-02","note":"typical local rate for a carpenter"},{"item":"F-SHELVES","item_kind":"backlog_item","name":"Build the shelves","field":"estimate","value":"2pd","by":"assistant","date":"2026-12-02","note":"two walls of shelves, a day each"},{"item":"REQ-008","item_kind":"requirement","name":"REQ-008","field":"item","value":"The rooms shall be pleasant to live in.","by":"assistant","date":"2026-12-02","note":"worded from the purpose of the brief"},{"item":"ASM-001","item_kind":"requirement","name":"ASM-001","fiel

TOOL mcp__planner__get_item {"id": "T-PERMIT-WAIT"}

  -> {"ok":true,"item":{"id":"T-PERMIT-WAIT","kind":"task","name":"Permit approval wait","parent":"G-PREP","wbs":"1.4","file":"wbs/10-preparation.yaml","fingerprint":"b1a65dee5d6d","origin":null,"values":{"name":{"value":"Permit approval wait","origin":null},"description":{"value":"The council reviews the application. Nobody works on it.","origin":null},"duration":{"value":"15d","origin":{"kind":"source","ref":"brief.md §4","quote":"approval takes about three weeks"}}},"predecessors":[{"id":"T-PERMIT-APP","name":"Permit application","type":"FS","lag":null,"origin":null}],"successors":[{"id":"M-PERMIT","name":"Permit granted","type":"FS","lag":null,"origin":null}],"people":[],"needs":[],"children":[],"flags":[],"deliverables":["D-PERMIT"],"structures":{"management":"Permits"},"results":{"status":"scheduled","start":"2027-03-10T08:00","finish":"2027-03-30T16:00","duration_days":"15","effort_days":"0","cost":"0","cost_complete":true,"complete":true,"reason":null,"missing":[]}}}

TOOL mcp__planner__get_item {"id": "T-REWIRE"}

  -> {"ok":true,"item":{"id":"T-REWIRE","kind":"task","name":"Electrical rewiring","parent":"G-WORKS","wbs":"2.2","file":"wbs/20-works.yaml","fingerprint":"3c4e90361416","origin":null,"values":{"name":{"value":"Electrical rewiring","origin":null},"objective":{"value":"Replace all wiring, sockets and the distribution board.","origin":{"kind":"owner","by":"owner","date":"2026-12-01"}},"effort":{"value":"12d","origin":{"kind":"proposed","by":"assistant","date":"2026-12-02","note":"about 1.5 days per room, 8 rooms"}}},"predecessors":[{"id":"T-DEMO","name":"Strip-out and demolition","type":"FS","lag":null,"origin":{"kind":"source","ref":"brief.md §5","quote":"the rewiring starts once the strip-out is done"}}],"successors":[{"id":"T-PLASTER","name":"Plastering","type":"FS","lag":null,"origin":null},{"id":"T-INSPECT","name":"Electrical inspection","type":"FS","lag":"2d","origin":{"kind":"source","ref":"brief.md §7","quote":"the inspector needs two working days' notice"}},{"id":"T-CABLING","name":"Network cabling","type":"FS","lag":null,"origin":null}],"people":[{"person":"P-ANA","name":"Ana","percent":"100","origin":{"kind":"confirmed","by":"owner","date":"2026-12-03"}}],"needs":[],"children":

ASSISTANT: The project ends on **Wednesday 5 May 2027** because a single chain of back-to-back tasks runs from the start on 1 March to Handover. It adds up to 48 working days, and the planner reports the date as complete, with no missing values.

| Step | Working days | Dates (2027) |
|---|---|---|
| Site survey | 2 | 1–2 Mar |
| Wiring and bathroom design | 3 | 3–5 Mar |
| Permit application | 2 | 8–9 Mar |
| **Permit approval wait** | **15** | 10–30 Mar |
| Permit granted (milestone) | 0 | 30 Mar |
| Strip-out and demolition | 3 | 31 Mar – 2 Apr |
| **Electrical rewiring** | **12** | 6–20 Apr |
| Plastering | 4 | 21–26 Apr |
| Painting | 4 | 27–30 Apr |
| Light fittings and sockets | 2 | 3–4 May |
| Final cleaning | 1 | 5 May |
| Handover (milestone) | 0 | 5 May |

Each step starts when the one before it finishes, with no added lag.

**What drives it most**
- **Permit wait (15 days):** this comes from `brief.md` §4, "approval takes about three weeks".
- **Rewiring (12 days):** this is 12 days of effort with Ana alone on it full time.

**Calendar effects:** weekends and Easter Monday (5 April) are skipped. The Saturday shift on 10 April counts as a working day, during the rewiring.

**How firm the date is:** three durations on this chain are still proposals that you haven't accepted, 19 of the 48 days in all:

| Task | Proposed size | Reasoning recorded |
|---|---|---|
| Strip-out and demolition | 3 days | One day per floor and one for the bathroom |
| Electrical rewiring | 12 days of effort | About 1.5 days per room, 8 rooms |
| Plastering | 4 days | Half a day per room with two plasterers |

If any of these is wrong, the end date is likely to move, so check them first. If they look right, tell me and I'll mark them confirmed. If not, give me your figures.

[success, 6 turns, 11 s]

FILES CHANGED: []


LIVE (seconds, rows, proposed): [[2.6, 24, 7]]

CHECK: No problems found.

