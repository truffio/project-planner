# S5b (full plan)


## OWNER: Rewiring also has to wait for the plastering. Add that.

[model claude-sonnet-5-6, Claude Code 2.1.358, mcp [{'name': 'planner', 'status': 'connected', 'source': 'dynamic'}]]

TOOL mcp__planner__find {"text": "rewir"}

TOOL mcp__planner__find {"text": "plaster"}

  -> {"ok":true,"items":[{"id":"T-REWIRE","kind":"task","name":"Electrical rewiring","parent":"G-WORKS"}],"more":false}

  -> {"ok":true,"items":[{"id":"T-PLASTER","kind":"task","name":"Plastering","parent":"G-WORKS"}],"more":false}

TOOL mcp__planner__get_item {"id": "T-REWIRE"}

TOOL mcp__planner__get_item {"id": "T-PLASTER"}

  -> {"ok":true,"item":{"id":"T-REWIRE","kind":"task","name":"Electrical rewiring","parent":"G-WORKS","wbs":"2.2","file":"wbs/20-works.yaml","fingerprint":"3c4e90361416","origin":null,"values":{"name":{"value":"Electrical rewiring","origin":null},"objective":{"value":"Replace all wiring, sockets and the distribution board.","origin":{"kind":"owner","by":"owner","date":"2026-12-01"}},"effort":{"value":"12d","origin":{"kind":"proposed","by":"assistant","date":"2026-12-02","note":"about 1.5 days per room, 8 rooms"}}},"predecessors":[{"id":"T-DEMO","name":"Strip-out and demolition","type":"FS","lag":null,"origin":{"kind":"source","ref":"brief.md §5","quote":"the rewiring starts once the strip-out is done"}}],"successors":[{"id":"T-PLASTER","name":"Plastering","type":"FS","lag":null,"origin":null},{"id":"T-INSPECT","name":"Electrical inspection","type":"FS","lag":"2d","origin":{"kind":"source","ref":"brief.md §7","quote":"the inspector needs two working days' notice"}},{"id":"T-CABLING","name":"Network cabling","type":"FS","lag":null,"origin":null}],"people":[{"person":"P-ANA","name":"Ana","percent":"100","origin":{"kind":"confirmed","by":"owner","date":"2026-12-03"}}],"needs":[],"children":

  -> {"ok":true,"item":{"id":"T-PLASTER","kind":"task","name":"Plastering","parent":"G-WORKS","wbs":"2.4","file":"wbs/20-works.yaml","fingerprint":"a1f78743ceb7","origin":null,"values":{"name":{"value":"Plastering","origin":null},"duration":{"value":"4d","origin":{"kind":"proposed","by":"assistant","date":"2026-12-02","note":"half a day per room with two plasterers"}}},"predecessors":[{"id":"T-REWIRE","name":"Electrical rewiring","type":"FS","lag":null,"origin":null},{"id":"T-PLUMB","name":"Bathroom plumbing","type":"FS","lag":null,"origin":null}],"successors":[{"id":"T-PAINT","name":"Painting","type":"FS","lag":null,"origin":null}],"people":[],"needs":[{"role":"Plasterer","count":"2","percent":"100","origin":null}],"children":[],"flags":[],"deliverables":[],"structures":{"technical":"Building","management":"Site works"},"results":{"status":"scheduled","start":"2027-04-21T08:00","finish":"2027-04-26T16:00","duration_days":"4","effort_days":"0","cost":"0","cost_complete":true,"complete":true,"reason":null,"missing":[]}}}

ASSISTANT: I haven't added it, and nothing in the plan has changed. The plan already has the opposite link: **Plastering waits for Electrical rewiring** (finish-to-start). Adding yours would make a loop, with each task waiting for the other to finish, and the planner refuses that. As scheduled now, rewiring runs 6–20 April 2027 and plastering 21–26 April.

Which did you mean?

1. **Plastering waits for rewiring.** This is already in the plan, so there's nothing to do.
2. **Some electrical work happens after plastering**, such as fitting sockets and switches. I'd suggest this if it's what you had in mind. I'd keep "Electrical rewiring" as the work before plastering and add a second task, for example "Fit sockets and switches", that waits for plastering. I'd need to know how to divide the current 12 days of effort (itself still only a proposed figure). We'd also need to decide whether the electrical inspection should wait for the new task.
3. **The order really is reversed, with all rewiring after plastering.** I'd remove the existing link and add yours. The electrical inspection and network cabling both wait for rewiring, so they would move too.

[success, 5 turns, 8 s]

FILES CHANGED: []


LIVE (seconds, rows, proposed): [[2.5, 24, 7]]

CHECK: No problems found.

