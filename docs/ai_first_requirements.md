# AI-first Project Management Toolkit — Requirements and Feature Roadmap

Status: Initial requirements baseline, 2026-12-03. Proposed evolution, not implemented functionality.

> *Amended 2026-12-03:* expanded and agreed in [`functional-spec.md`](functional-spec.md) v2.0 after problem discovery (decisions D16–D28 in [`decisions.md`](decisions.md)). Requirement IDs are kept there; where this baseline and the specification differ, the specification applies. Notable changes: PC-only local viewer (D18), automatic recomputation (D23), planning skills added as F-06 (D24), leveling and tracking deferred (D25, D26).

## Vision
A domain-agnostic AI-first project management toolkit. AI authors project files from conversations, project definitions and RFPs; humans review and adjust them. The toolkit works regardless of who authored the files.

YAML is the authoritative structured project storage; Markdown supports narrative documentation. Refactor SQLite-first persistence rather than maintain competing sources of truth. Reuse the existing Python scheduling engine and preserve test coverage.

## Terminology
Features group user-facing requirements. Requirements are uniquely identified, verifiable statements. Tasks are atomic schedulable work items; deliverables are outputs; milestones are zero-duration events. Maintain stable IDs and traceability.

## F-01 — AI-first authoring
- REQ-001: Accept documented human-readable YAML project definitions.
- REQ-002: Validate schema and stable IDs without requiring a graphical editor.
- REQ-003: Load files authored by AI, humans or other programs.
- REQ-004: Support AI-assisted extraction of requirements, WBS and assumptions from conversations and RFPs; external AI writing compliant files is sufficient initially.
- REQ-005: Distinguish proposed estimates and assumptions from source-derived facts.
- REQ-006: Support direct manual editing and Git version control.

## F-02 — Progressive WBS definition
- REQ-007: Define hierarchical WBS before estimation or staffing.
- REQ-008: Accept incomplete tasks and identify missing calculation inputs.
- REQ-009: Support multiple WBS structures or top-level groupings, including technical, contractual and management work.
- REQ-010: Atomic tasks support objectives, descriptions, estimates, dependencies, resources, deliverables and milestones.
- REQ-011: Support effort-based and duration-based sizing, preserving entered units.
- REQ-012: Support FS, SS, FF and SF dependencies with signed lead/lag.

## F-03 — Resources, scheduling and costs
- REQ-013: Support named people, rates, calendars and fractional parallel allocations.
- REQ-014: Distinguish estimated staffing needs (roles/counts) from named assignments.
- REQ-015: Reuse the Python engine to calculate task dates, project completion, loading, overloads and labor costs.
- REQ-016: Flag incomplete inputs and results rather than invent missing data.
- REQ-017: Preserve dependency-only scheduling and explicit resource leveling.

## F-04 — Visualization-first browser dashboard
- REQ-018: Provide hierarchical WBS and Gantt views in the first milestone.
- REQ-019: Synchronize task selection across visible views.
- REQ-020: Allow single-view focus and simultaneous configurable panes or pages.
- REQ-021: Provide resource allocation, loading and overload charts.
- REQ-022: Provide cost, task detail and requirements traceability views in subsequent releases.
- REQ-023: Refresh views as source files change; identify pending or stale calculations.
- REQ-024: Initial dashboard may be read-only; defer browser editing. Direct YAML editing remains available.

## F-05 — Traceability and deliverables
- REQ-025: Link requirements, features and implementation tasks using stable IDs.
- REQ-026: Support task deliverables and milestone links.
- REQ-027: Display traceability and identify missing links.

## Proposed implementation sequence
1. M1: Versioned YAML schema, validation, engine adapter, synchronized read-only browser WBS and Gantt.
2. M2: Resource loading and overload views, staffing estimates distinct from assignments.
3. M3: Costs, task details, deliverables and traceability.
4. Later: Kanban/progress tracking, browser editing with validated YAML write-back, optional embedded AI and additional resource types.

## Decisions and open questions
Agreed direction: YAML source of truth, AI-first authoring, direct file editing, visualization first, browser dashboard, existing engine reuse, domain-agnostic scope.

To define: exact schema and file layout, multiple WBS mapping, staffing estimate semantics, refresh mechanism, browser framework, migration of SQLite/CSV workflows. The milestone ordering beyond the initial WBS/Gantt and resource views is proposed.

The earlier Project_Planner_Functional_Specification.md v1.4 describes SQLite/Tkinter. Reconcile and version that specification before implementation; do not treat conflicting storage and UI requirements as simultaneously authoritative.
