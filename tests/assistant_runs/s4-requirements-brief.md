# S4b (full plan)


## OWNER: Extract the requirements from brief.md.

[model claude-sonnet-5-6, Claude Code 2.1.358, mcp [{'name': 'planner', 'status': 'connected', 'source': 'dynamic'}]]

TOOL Read {"file_path": "<plan>\\brief.md"}

TOOL mcp__planner__plan_overview {}

TOOL mcp__planner__get_register {}

  -> {"ok":true,"columns":[],"rows":[{"index":0,"kind":"title","id":null,"statement":null,"text":"From the brief","indent":0,"tags":{},"fingerprint":"8aac1d273e9d"},{"index":1,"kind":"req","id":"REQ-001","statement":"The house shall have safe, modern electrics.","text":null,"indent":1,"tags":{},"fingerprint":"6b99db277058"},{"index":2,"kind":"req","id":"REQ-012","statement":"All the wiring shall be replaced with an installation that passes the electrical inspection.","text":null,"indent":2,"tags":{},"fingerprint":"1edb26155ce5"},{"index":3,"kind":"req","id":"REQ-005","statement":"Each room shall have at least four double sockets.","text":null,"indent":2,"tags":{},"fingerprint":"50d88184c8f5"},{"index":4,"kind":"req","id":"REQ-002","statement":"The bathroom shall be renewed.","text":null,"indent":1,"tags":{},"fingerprint":"c122e6eaf8f1"},{"index":5,"kind":"req","id":"REQ-031","statement":"The bathroom water pipes shall be replaced.","text":null,"indent":2,"tags":{},"fingerprint":"424940499c17"},{"index":6,"kind":"req","id":"REQ-008","statement":"The rooms shall be pleasant to live in.","text":null,"indent":1,"tags":{},"fingerprint":"1cbc1af106ca"},{"index":7,"kind":"req","id":"ASM-001","

  -> 1	# Renovation brief
2	
3	Fictional project definition of the `assistant` fixture. It is the source that plan values
4	and requirements cite as `brief.md §n`.
5	
6	## 1. Purpose
7	
8	We bought a two-storey house built in the 1970s and want to move in by the end of April.
9	
10	## 2. Scope
11	
12	- Replace all the electrical wiring, which is the original copper-and-rubber installation.
13	- Renew the bathroom: new pipes, new tiles, and underfloor heating if the budget allows.
14	- Make the rooms nice to live in: plaster where needed and paint everything.
15	- Cable the house for the network and set up the Wi-Fi.
16	
17	## 3. Survey and design
18	
19	Before anything else we want a two-day survey of the walls, wiring and pipes. After the
20	survey, the design takes three days: the new circuits and the bathroom layout.
21	
22	## 4. Permit
23	
24	The council must approve the works. The clerk said approval takes about three weeks
25	after the application is filed. Nothing structural may start before that.
26	
27	## 5. Building works
28	
29	The strip-out comes first; the rewiring starts once the strip-out is done. The plumber can
30	start on the bathroom as soon as it is stripped. Plaster

  -> {"ok":true,"project":{"id":"RENO","name":"House renovation","folder":"<plan>","start":"2027-03-01","schedule_start":"2027-03-01T08:00","finish":"2027-05-05T16:00","finish_complete":true,"currency":"USD","cost_report_unit":"person_days","calendar":{"hours_per_day":"8","working_weekdays":["Mon","Tue","Wed","Thu","Fri"],"workday_start":"08:00","working_days_per_year":220,"holidays":[{"date":"2027-04-05","name":"Easter Monday"}],"exceptions":[{"date":"2027-04-10","kind":"working","name":"Saturday shift"}]},"in_git":false},"state":"ready","counts":{"groups":5,"tasks":15,"milestones":2,"people":5,"requirements":8,"assumptions":1,"sprint_series":1,"backlog_items":4},"gaps":{"count":0,"first":[]},"problems":{"count":0,"first":[]},"proposed":7}

TOOL mcp__planner__get_register {"register": "sow"}

TOOL mcp__planner__get_register {"register": "standards"}

  -> {"ok":true,"columns":[],"rows":[],"more":false}

  -> {"ok":true,"columns":[],"rows":[],"more":false}

TOOL mcp__planner__get_item {"id": "REQ-001"}

  -> {"ok":true,"item":{"id":"REQ-001","kind":"requirement","statement":"The house shall have safe, modern electrics.","level":"L0","requirement_type":"Feature","fields":{"rationale":"The original installation is unsafe and uninsurable.","status":"Approved"},"origin":{"kind":"source","ref":"brief.md §2","quote":"Replace all the electrical wiring"},"file":"requirements.yaml","line":6,"fingerprint":"ba656a883385","register":"requirements","register_row":{"index":1,"indent":1,"tags":{}}}}

TOOL mcp__planner__get_item {"id": "REQ-012"}

  -> {"ok":true,"item":{"id":"REQ-012","kind":"requirement","statement":"All the wiring shall be replaced with an installation that passes the electrical inspection.","level":"L1","requirement_type":"Functional","fields":{"rationale":"The old wiring cannot be certified.","status":"Approved"},"origin":{"kind":"source","ref":"brief.md §7","quote":"The electrical work must be inspected before we move in"},"file":"requirements.yaml","line":38,"fingerprint":"02971ff75b97","register":"requirements","register_row":{"index":2,"indent":2,"tags":{}}}}

TOOL mcp__planner__get_item {"id": "REQ-005"}

  -> {"ok":true,"item":{"id":"REQ-005","kind":"requirement","statement":"Each room shall have at least four double sockets.","level":"L1","requirement_type":"Functional","fields":{"rationale":"Modern use; the old rooms have one socket each.","status":"Draft"},"origin":{"kind":"owner","by":"owner","date":"2026-12-01"},"file":"requirements.yaml","line":22,"fingerprint":"f47651dd8b0c","register":"requirements","register_row":{"index":3,"indent":2,"tags":{}}}}

TOOL mcp__planner__get_item {"id": "REQ-002"}

  -> {"ok":true,"item":{"id":"REQ-002","kind":"requirement","statement":"The bathroom shall be renewed.","level":"L0","requirement_type":"Feature","fields":{"rationale":"The pipes leak and the room is cold.","status":"Approved"},"origin":{"kind":"source","ref":"brief.md §2","quote":"Renew the bathroom"},"file":"requirements.yaml","line":14,"fingerprint":"fdcb7a49f6fc","register":"requirements","register_row":{"index":4,"indent":1,"tags":{}}}}

TOOL mcp__planner__get_item {"id": "REQ-031"}

  -> {"ok":true,"item":{"id":"REQ-031","kind":"requirement","statement":"The bathroom water pipes shall be replaced.","level":"L1","requirement_type":"Functional","fields":{"rationale":"The pipes leak.","status":"Approved"},"origin":{"kind":"confirmed","by":"owner","date":"2026-12-03","note":"proposed by the assistant"},"file":"requirements.yaml","line":66,"fingerprint":"147b3fc8ddbf","register":"requirements","register_row":{"index":5,"indent":2,"tags":{}}}}

TOOL mcp__planner__get_item {"id": "REQ-008"}

  -> {"ok":true,"item":{"id":"REQ-008","kind":"requirement","statement":"The rooms shall be pleasant to live in.","level":"L0","requirement_type":"Feature","fields":{"rationale":"The owners want to move in straight after the works.","status":"Draft"},"origin":{"kind":"proposed","by":"assistant","date":"2026-12-02","note":"worded from the purpose of the brief"},"file":"requirements.yaml","line":30,"fingerprint":"8ebfa71e6904","register":"requirements","register_row":{"index":6,"indent":1,"tags":{}}}}

TOOL mcp__planner__get_item {"id": "REQ-021"}

  -> {"ok":true,"item":{"id":"REQ-021","kind":"requirement","statement":"All electrical work shall be certified by an approved inspector before the handover.","level":"L1","requirement_type":"Constraint","fields":{"status":"Draft"},"origin":{"kind":"source","ref":"rfp.md §2.2","quote":"certified by an approved inspector before the handover"},"file":"requirements.yaml","line":57,"fingerprint":"770ec83b4cfb","register":"requirements","register_row":null}}

TOOL mcp__planner__get_item {"id": "REQ-020"}

  -> {"ok":true,"item":{"id":"REQ-020","kind":"requirement","statement":"The bathroom works shall be finished within ten working days of their start.","level":"L1","requirement_type":"Constraint","fields":{"status":"Approved"},"origin":{"kind":"source","ref":"rfp.md §2.1","quote":"within ten working days of their start"},"file":"requirements.yaml","line":50,"fingerprint":"45ea23efe25b","register":"requirements","register_row":{"index":9,"indent":1,"tags":{}}}}

TOOL mcp__planner__get_item {"id": "ASM-001"}

  -> {"ok":true,"item":{"id":"ASM-001","kind":"assumption","statement":"The load-bearing walls need no reinforcement.","level":"L0","requirement_type":null,"fields":{"rationale":"Nothing in the brief mentions structural damage; the survey will tell.","status":"Open"},"origin":{"kind":"proposed","by":"assistant","date":"2026-12-02","note":"the brief mentions no structural work"},"file":"requirements.yaml","line":74,"fingerprint":"25b6340c3d96","register":"requirements","register_row":{"index":7,"indent":1,"tags":{}}}}

TOOL mcp__planner__change_requirements {"changes": [{"op": "add_requirement", "label": "cert", "statement": "The house shall have an electrical safety certificate for the insurance.", "level": "L1", "requirement_type": "Constraint", "origin": {"kind": "source", "ref": "brief.md §7", "quote": "The insurance asks for the electrical safety certificate."}, "place_after": {"id": "REQ-005"}, "indent": 2}, {"op": "add_requirement", "label": "tiles", "statement": "The bathroom shall have new tiles.", "level": "L1", "requirement_type": "Functional", "origin": {"kind": "source", "ref": "brief.md §2", "quote": "Renew the bathroom: new pipes, new tiles, and underfloor heating if the budget allows."}, "place_after": {"id": "REQ-031"}, "indent": 2}, {"op": "add_requirement", "label": "heat", "statement": "The bathroom should have underfloor heating if the budget allows.", "level": "L1", "requirement_type": "Functional", "origin": {"kind": "source", "ref": "brief.md §2", "quote": "underfloor heating if the budget allows"}, "place_after": {"id": "@tiles"}, "indent": 2}, {"op": "add_requirement", "label": "plaster", "statement": "The rooms shall be plastered where needed.", "level": "L1", "requirement_type": "Functional", "origin": {"kind": "source", "ref": "brief.md §2", "quote": "plaster where needed and paint everything"}, "place_after": {"id": "REQ-008"}, "indent": 2}, {"op": "add_requirement", "label": "paint", "statement": "Everything shall be painted.", "level": "L1", "requirement_type": "Functional", "origin": {"kind": "source", "ref": "brief.md §2", "quote": "plaster where needed and paint everything"}, "place_after": {"id": "@plaster"}, "indent": 2}, {"op": "add_requirement", "label": "net", "statement": "The house shall have a home network with Wi-Fi.", "level": "L0", "requirement_type": "Feature", "origin": {"kind": "source", "ref": "brief.md §2", "quote": "Cable the house for the network and set up the Wi-Fi."}, "place_after": {"id": "@paint"}, "indent": 1}, {"op": "add_requirement", "label": "cable", "statement": "Every room shall have a network cable.", "level": "L1", "requirement_type": "Functional", "origin": {"kind": "source", "ref": "brief.md §8", "quote": "A cable to every room"}, "place_after": {"id": "@net"}, "indent": 2}, {"op": "add_requirement", "label": "wifi", "statement": "A router shall provide Wi-Fi on both floors.", "level": "L1", "requirement_type": "Functional", "origin": {"kind": "source", "ref": "brief.md §8", "quote": "a router with Wi-Fi on both floors"}, "place_after": {"id": "@cable"}, "indent": 2}, {"op": "add_requirement", "label": "permit", "statement": "No structural work shall start before the council has approved the works.", "level": "L1", "requirement_type": "Constraint", "origin": {"kind": "source", "ref": "brief.md §4", "quote": "The council must approve the works. [...] Nothing structural may start before that."}, "place_after": {"id": "@wifi"}, "indent": 1}, {"op": "add_requirement", "label": "movein", "statement": "The house shall be ready to move into by the end of April.", "level": "L0", "requirement_type": "Constraint", "origin": {"kind": "source", "ref": "brief.md §1", "quote": "want to move in by the end of April"}, "place_after": {"id": "@permit"}, "indent": 1}]}

  -> {"ok":true,"summary":"10 requirements added","created":[{"index":0,"id":"REQ-032","label":"cert"},{"index":1,"id":"REQ-033","label":"tiles"},{"index":2,"id":"REQ-034","label":"heat"},{"index":3,"id":"REQ-035","label":"plaster"},{"index":4,"id":"REQ-036","label":"paint"},{"index":5,"id":"REQ-037","label":"net"},{"index":6,"id":"REQ-038","label":"cable"},{"index":7,"id":"REQ-039","label":"wifi"},{"index":8,"id":"REQ-040","label":"permit"},{"index":9,"id":"REQ-041","label":"movein"}],"changed":[{"id":"REQ-032","kind":"requirement","change":"added"},{"id":"REQ-033","kind":"requirement","change":"added"},{"id":"REQ-034","kind":"requirement","change":"added"},{"id":"REQ-035","kind":"requirement","change":"added"},{"id":"REQ-036","kind":"requirement","change":"added"},{"id":"REQ-037","kind":"requirement","change":"added"},{"id":"REQ-038","kind":"requirement","change":"added"},{"id":"REQ-039","kind":"requirement","change":"added"},{"id":"REQ-040","kind":"requirement","change":"added"},{"id":"REQ-041","kind":"requirement","change":"added"}],"fingerprints":{"REQ-032":"0bf3abb477d7","REQ-033":"069cd3928954","REQ-034":"ad77387cb0f3","REQ-035":"1bb3c4b3ef7a","REQ-036":"7fba304fc81e","REQ-037":"

ASSISTANT: I added 10 requirements from `brief.md` to the requirements register of **House renovation**. Each cites its brief section and quote, and I skipped what the register already covered.

| ID | Requirement | Brief |
|---|---|---|
| REQ-032 | The house shall have an electrical safety certificate for the insurance. | §7 |
| REQ-033 | The bathroom shall have new tiles. | §2 |
| REQ-034 | The bathroom should have underfloor heating if the budget allows. | §2 |
| REQ-035 | The rooms shall be plastered where needed. | §2 |
| REQ-036 | Everything shall be painted. | §2 |
| REQ-037 | The house shall have a home network with Wi-Fi. | §2 |
| REQ-038 | Every room shall have a network cable. | §8 |
| REQ-039 | A router shall provide Wi-Fi on both floors. | §8 |
| REQ-040 | No structural work shall start before the council has approved the works. | §4 |
| REQ-041 | The house shall be ready to move into by the end of April. | §1 |

The wording, levels (L0/L1) and types are my reading of the brief. I set no status or rationale on the new records.

**Check these**
- **Move-in date at risk:** the plan currently finishes on 5 May 2027, after the end of April that REQ-041 asks for (assuming April 2027). I can trace what drives that date if you like.
- **Possible overlap:** REQ-032 (certificate for the insurance) is close to the existing REQ-021 (certification by an approved inspector, from `rfp.md`). I kept both, since one is about the document and the other about who certifies. If they are the same thing to you, I can delete one.

**Left out**
- The survey, design, work sequence and the inspector's two days' notice are scheduling matters rather than requirements.
- The electrician's rate is a budget figure.
- Fitting lights and sockets and the final cleaning (§6) are tasks. Say if you want them as requirements too.

[success, 16 turns, 26 s]

FILES CHANGED: ['register.yaml', 'requirements.yaml']


LIVE (seconds, rows, proposed): [[2.5, 24, 7]]

CHECK: No problems found.

