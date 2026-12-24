"""Model tests: LoadedPlan, Problem and the metadata types construct, compare and serialise
as documented in project_planner.planfiles.model."""

from __future__ import annotations

import dataclasses
import datetime as dt
import json
from decimal import Decimal

import pytest

from project_planner.engine.errors import Severity
from project_planner.engine.frozen import ReadOnlyMap
from project_planner.engine.model import (
    Assignment,
    Calendar,
    Dependency,
    DependencyType,
    Holiday,
    NodeKind,
    Project,
    Resource,
    SizingMode,
    WbsNode,
    days,
    hours,
)
from project_planner.planfiles import model as m
from project_planner.planfiles.model import (
    BacklogItem,
    BacklogLevel,
    Deliverable,
    EntryInfo,
    Fallback,
    LoadedPlan,
    PersonInfo,
    Placement,
    Problem,
    ProblemCode,
    Provenance,
    ProvenanceKind,
    RecordKind,
    Register,
    RegisterColumn,
    RegisterRow,
    RegisterRowKind,
    Requirement,
    RequirementKind,
    RequirementRecord,
    SourceLocation,
    SprintSeries,
    StaffingNeed,
    Structure,
    Track,
    TrackMember,
    WbsItemInfo,
    WbsItemKind,
    dependency_id,
    sprint_id,
)

pytestmark = pytest.mark.unit

LOC = SourceLocation("wbs/20-works.yaml", 12)
PROPOSED = Provenance(ProvenanceKind.PROPOSED, by="estimator-agent", note="per room")
SOURCE = Provenance(
    "source", ref="brief.md §4", quote="about three weeks", date=dt.date(2027, 2, 1)
)


# --------------------------------------------------------------------------- Problem


def _problem(**changes: object) -> Problem:
    base = Problem(
        file="wbs/20-works.yaml",
        line=14,
        item_id="T-REWIRE",
        field="effort",
        code=ProblemCode.BAD_UNIT,
        message="unit 'm' is not accepted",
        expected="hours (h) or days (d)",
        fallback=Fallback.LEFT_OUT,
        severity=Severity.ERROR,
    )
    return dataclasses.replace(base, **changes)


def test_problem_fields_and_defaults():
    p = Problem("plan.yaml", None, None, "hours_per_day", "CAL_HOURS_PER_DAY_RANGE", "25 > 24")
    assert p.expected is None and p.fallback is None
    assert p.severity is Severity.ERROR and p.is_error


def test_problem_normalises_strings_to_enums():
    p = _problem(fallback="default used", severity="warning")
    assert p.fallback is Fallback.DEFAULT_USED
    assert p.severity is Severity.WARNING and not p.is_error
    assert p == _problem(fallback=Fallback.DEFAULT_USED, severity=Severity.WARNING)


def test_problem_compares_and_hashes_by_value():
    assert _problem() == _problem()
    assert _problem() != _problem(line=15)
    assert len({_problem(), _problem(), _problem(code="X")}) == 2
    with pytest.raises(dataclasses.FrozenInstanceError):
        _problem().line = 3  # type: ignore[misc]


@pytest.mark.parametrize("line", [0, -1, True, "3"])
def test_problem_rejects_bad_line(line: object):
    with pytest.raises(ValueError):
        _problem(line=line)


def test_problem_rejects_unknown_fallback():
    with pytest.raises(ValueError):
        _problem(fallback="ignored")


def test_problem_to_dict_and_back():
    p = _problem()
    d = p.to_dict()
    assert d == {
        "file": "wbs/20-works.yaml",
        "line": 14,
        "item_id": "T-REWIRE",
        "field": "effort",
        "code": "BAD_UNIT",
        "message": "unit 'm' is not accepted",
        "expected": "hours (h) or days (d)",
        "fallback": "left out",
        "severity": "error",
    }
    assert json.loads(json.dumps(d)) == d
    assert Problem.from_dict(d) == p
    minimal = Problem("", None, None, None, "PLAN_FILE_MISSING", "no plan.yaml")
    assert Problem.from_dict(minimal.to_dict()) == minimal
    assert Problem.from_dict({"file": "", "code": "X", "message": "m"}) == Problem(
        "", None, None, None, "X", "m"
    )


def test_problem_where_and_str():
    assert _problem().where() == "wbs/20-works.yaml:14 T-REWIRE.effort"
    assert _problem(line=None, field=None).where() == "wbs/20-works.yaml T-REWIRE"
    assert _problem(item_id=None).where() == "wbs/20-works.yaml:14 effort"
    assert _problem(file="", line=None, item_id=None, field=None).where() == "."
    assert str(_problem()) == (
        "wbs/20-works.yaml:14 T-REWIRE.effort: error BAD_UNIT: unit 'm' is not accepted "
        "(expected hours (h) or days (d)) [left out]"
    )


def test_problem_sort_key_orders_by_place():
    a = _problem(file="plan.yaml", line=None)
    b = _problem(file="plan.yaml", line=3)
    c = _problem(file="wbs/10.yaml", line=1)
    assert sorted([c, b, a], key=Problem.sort_key) == [a, b, c]


def test_problem_codes_are_their_names():
    assert all(code.value == code.name for code in ProblemCode)
    assert {"DUPLICATE_ID", "UNKNOWN_REF", "NEGATIVE_VALUE", "BAD_UNIT"} <= set(ProblemCode)


def test_problem_codes_of_the_requirements_layout():
    """Codes of format 0.2 (reference section 10), as named by the snapshot contract (R02)."""
    assert {
        "FORMAT_OLDER",
        "REQ_LEGACY_LEVEL_FILES",
        "REQ_TYPE_RENAMED",
        "LINK_NOT_USED",
        "REGISTER_UNKNOWN_ID",
        "DUPLICATE_ENTRY",
    } <= set(ProblemCode)


# --------------------------------------------------------------------------- Provenance


def test_provenance_round_trip():
    for prov in (PROPOSED, SOURCE, Provenance("confirmed", by="owner")):
        assert Provenance.from_dict(json.loads(json.dumps(prov.to_dict()))) == prov
    assert SOURCE.kind is ProvenanceKind.SOURCE
    assert SOURCE.to_dict()["date"] == "2027-02-01"


def test_provenance_rejects_bad_kind_and_datetime():
    with pytest.raises(ValueError):
        Provenance("guess")
    with pytest.raises(TypeError):
        Provenance("proposed", by="x", date=dt.datetime(2027, 1, 1))  # type: ignore[arg-type]


# --------------------------------------------------------------------------- helpers


def test_dependency_and_sprint_ids():
    assert dependency_id("T-DEMO", "T-REWIRE") == "T-DEMO->T-REWIRE"
    assert sprint_id("A", 2) == "A2"
    for bad in (0, -1, True, "2"):
        with pytest.raises(ValueError):
            sprint_id("A", bad)  # type: ignore[arg-type]


def test_format_constants():
    assert m.FORMAT_VERSION == "0.2"
    assert m.SUPPORTED_FORMAT_VERSIONS == ("0.1", "0.2")
    assert m.SUPPORTED_FORMAT_VERSIONS[-1] == m.FORMAT_VERSION
    assert m.OLDER_FORMAT_VERSIONS == ("0.1",)
    assert (m.REQUIREMENTS_FILE, m.REGISTER_FILE) == ("requirements.yaml", "register.yaml")
    assert (m.PLAN_FILE, m.WBS_DIR, m.BACKLOG_FILE, m.SPRINTS_FILE, m.REQUIREMENTS_DIR) == (
        "plan.yaml",
        "wbs",
        "backlog.yaml",
        "sprints.yaml",
        "requirements",
    )


# --------------------------------------------------------------------------- metadata types


def test_metadata_types_freeze_their_collections():
    info = WbsItemInfo(
        "T-REWIRE",
        "task",
        LOC,
        sizing_text="12d",
        provenance={"effort": PROPOSED},
        requirement_ids=["L1-ELEC-001"],
        structure_tags={"technical": "Electrical"},
    )
    assert info.kind is WbsItemKind.TASK
    assert isinstance(info.provenance, ReadOnlyMap)
    assert info.requirement_ids == ("L1-ELEC-001",)
    assert info.structure_tags["technical"] == "Electrical"
    assert info == WbsItemInfo(
        "T-REWIRE",
        WbsItemKind.TASK,
        LOC,
        sizing_text="12d",
        provenance=ReadOnlyMap({"effort": PROPOSED}),
        requirement_ids=("L1-ELEC-001",),
        structure_tags={"technical": "Electrical"},
    )
    with pytest.raises(TypeError):
        WbsItemInfo("x", "task", LOC, provenance=[("effort", PROPOSED)])  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        WbsItemInfo("x", "task", LOC, requirement_ids="L1-ELEC-001")


def test_staffing_need():
    need = StaffingNeed("T-PLASTER", "Plasterer", 2, LOC, provenance=PROPOSED)
    assert need.percent == Decimal(100) and need.fte == Decimal(2)
    assert StaffingNeed("T", "Dev", 3, LOC, percent=50).fte == Decimal("1.5")
    for count in (0, True, 1.5):
        with pytest.raises(ValueError):
            StaffingNeed("T", "Dev", count, LOC)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        StaffingNeed("T", "Dev", 1, LOC, percent=0)
    with pytest.raises(TypeError):
        StaffingNeed("T", "Dev", 1, LOC, percent=0.5)  # type: ignore[arg-type]


def test_sprint_series_and_tracks():
    track = Track(
        "A",
        "Portal team",
        "DEV",
        LOC,
        members=[TrackMember("P-A1", LOC), TrackMember("P-A2", LOC, percent=50)],
    )
    series = SprintSeries(
        "DEV",
        "Development sprints",
        LOC,
        sprint_length_weeks=2,
        sprint_length_text="2w",
        parent_id="G-DEV",
        focus_factor=Decimal("0.8"),
        tracks=[track],
        placements=[Placement("SF-A01", "A1", "DEV", LOC)],
    )
    assert series.tracks == (track,) and track.members[1].percent == Decimal(50)
    assert series.effective_focus_factor == Decimal("0.8")
    assert dataclasses.replace(series, focus_factor=None).effective_focus_factor == Decimal(1)
    with pytest.raises(ValueError):
        dataclasses.replace(series, sprint_length_weeks=0)
    with pytest.raises(TypeError):
        dataclasses.replace(series, focus_factor=0.8)


def test_backlog_item_and_requirement_record():
    item = BacklogItem(
        "SF-A06",
        "Account deletion",
        "sub_feature",
        LOC,
        5,
        "F-ACCOUNT",
        hours(84),
        "84h",
        provenance={"estimate": PROPOSED},
    )
    assert item.level is BacklogLevel.SUB_FEATURE and str(item.estimate) == "84h"
    with pytest.raises(TypeError):
        BacklogItem("x", "x", "epic", LOC, 0, estimate="3pd")  # type: ignore[arg-type]
    rec = RequirementRecord(
        "L1-ELEC-001",
        "req",
        "L1",
        SourceLocation("requirements/L1.md", 7),
        "All the wiring shall be replaced.",
        section="ELECTRICAL",
        type="Functional",
        parent_ids=["L0-REN-001"],
        status="Approved",
        provenance=Provenance("source", ref="brief.md §2"),
        fields={"ID": "L1-ELEC-001", "Source": "brief.md §2"},
    )
    assert rec.kind is RequirementKind.REQ and rec.parent_ids == ("L0-REN-001",)
    assert json.loads(json.dumps(rec.to_dict()))["provenance"]["ref"] == "brief.md §2"


# --------------------------------------------------------------------------- LoadedPlan


def _project() -> Project:
    return Project(
        id="RENO",
        name="House renovation",
        start=dt.date(2027, 3, 1),
        currency="USD",
        calendar=Calendar(holidays=(Holiday(dt.date(2027, 4, 5), "Easter Monday"),)),
        nodes=(
            WbsNode("G-WORKS", "Building works", NodeKind.GROUP, None, 0),
            WbsNode(
                "T-DEMO", "Demolition", NodeKind.TASK, "G-WORKS", 0, SizingMode.DURATION, days(3)
            ),
            WbsNode(
                "T-REWIRE",
                "Electrical rewiring",
                NodeKind.TASK,
                "G-WORKS",
                1,
                SizingMode.EFFORT,
                days(12),
            ),
        ),
        resources=(Resource("P-ANA", "Ana", Decimal(55)),),
        assignments=(Assignment("T-REWIRE", "P-ANA", Decimal(100)),),
        dependencies=(Dependency(dependency_id("T-DEMO", "T-REWIRE"), "T-DEMO", "T-REWIRE"),),
    )


def _plan(**changes: object) -> LoadedPlan:
    loc = lambda line: SourceLocation("wbs/20-works.yaml", line)  # noqa: E731
    plan = LoadedPlan(
        folder="/plans/renovation",
        format_version="0.1",
        project=_project(),
        defaults_used={"calendar.hours_per_day"},
        files=["plan.yaml", "wbs/20-works.yaml"],
        wbs={
            "G-WORKS": WbsItemInfo(
                "G-WORKS", "group", loc(1), structure_tags={"management": "Site works"}
            ),
            "T-DEMO": WbsItemInfo("T-DEMO", "task", loc(5), sizing_text="3d"),
            "T-REWIRE": WbsItemInfo(
                "T-REWIRE",
                "task",
                loc(12),
                sizing_text="12d",
                provenance={"effort": PROPOSED},
                requirement_ids=("L1-ELEC-001",),
                structure_tags={"technical": "Electrical"},
            ),
        },
        people={"P-ANA": PersonInfo("P-ANA", SourceLocation("plan.yaml", 20), role="Electrician")},
        dependencies={"T-DEMO->T-REWIRE": EntryInfo(loc(17))},
        assignments={"T-REWIRE/P-ANA": EntryInfo(loc(15), PROPOSED)},
        series_dependencies=[Dependency("DEV->T-INT", "DEV", "T-INT", DependencyType.FS, days(0))],
        needs=[StaffingNeed("T-DEMO", "Labourer", 2, loc(8))],
        structures=[
            Structure("technical", "Trade", SourceLocation("plan.yaml", 30), ["Electrical"])
        ],
        deliverables=[
            Deliverable(
                "D-CERT", "Certificate", SourceLocation("plan.yaml", 40), produced_by=["T-REWIRE"]
            )
        ],
        backlog=[
            BacklogItem("E1", "Epic", "epic", SourceLocation("backlog.yaml", 2), 0, track_id="A"),
            BacklogItem("F1", "Feature", "feature", SourceLocation("backlog.yaml", 5), 1, "E1"),
            BacklogItem(
                "S1",
                "Sub",
                "sub_feature",
                SourceLocation("backlog.yaml", 8),
                2,
                "F1",
                days(3),
                "3pd",
            ),
        ],
        problems=[
            _problem(file="wbs/20-works.yaml", line=30),
            _problem(file="plan.yaml", line=7, severity=Severity.WARNING, fallback=None),
            _problem(file="plan.yaml", line=None, fallback=Fallback.DEFAULT_USED),
        ],
    )
    return dataclasses.replace(plan, **changes) if changes else plan


def test_loaded_plan_minimal():
    plan = LoadedPlan("/x", None, Project("P", "P", dt.date(2027, 1, 4)))
    assert plan.wbs == {} and plan.problems == () and plan.defaults_used == frozenset()
    assert plan.errors == () and plan.not_used == ()
    assert plan.to_dict()["project"]["calendar"]["working_weekdays"] == [
        "Mon",
        "Tue",
        "Wed",
        "Thu",
        "Fri",
    ]


def test_loaded_plan_requires_an_engine_project():
    with pytest.raises(TypeError):
        LoadedPlan("/x", "0.1", {"id": "P"})  # type: ignore[arg-type]


def test_loaded_plan_freezes_and_sorts():
    plan = _plan()
    assert isinstance(plan.wbs, ReadOnlyMap) and isinstance(plan.files, tuple)
    assert isinstance(plan.defaults_used, frozenset)
    assert [(p.file, p.line) for p in plan.problems] == [
        ("plan.yaml", None),
        ("plan.yaml", 7),
        ("wbs/20-works.yaml", 30),
    ]
    with pytest.raises(TypeError):
        plan.wbs["X"] = None  # type: ignore[index]
    with pytest.raises(dataclasses.FrozenInstanceError):
        plan.folder = "y"  # type: ignore[misc]


def test_loaded_plan_compares_by_value():
    assert _plan() == _plan()
    assert _plan() != _plan(format_version="9.9")
    reordered = _plan(problems=tuple(reversed(_plan().problems)))
    assert reordered == _plan()
    with pytest.raises(TypeError):
        hash(_plan())


def test_loaded_plan_problem_views():
    plan = _plan()
    assert len(plan.errors) == 2 and all(p.is_error for p in plan.errors)
    assert {p.fallback for p in plan.not_used} == {Fallback.LEFT_OUT, Fallback.DEFAULT_USED}


def test_loaded_plan_lookups():
    plan = _plan()
    assert plan.source_file("T-REWIRE") == "wbs/20-works.yaml"
    assert plan.location_of("P-ANA") == SourceLocation("plan.yaml", 20)
    assert plan.source_file("D-CERT") == "plan.yaml"
    assert plan.source_file("S1") == "backlog.yaml"
    assert plan.source_file("nope") is None
    assert plan.needs_for("T-DEMO")[0].role == "Labourer" and plan.needs_for("T-REWIRE") == ()
    assert [b.id for b in plan.backlog_children(None)] == ["E1"]
    assert [b.id for b in plan.backlog_children("E1")] == ["F1"]
    assert plan.effective_track("S1") == "A" and plan.effective_track("nope") is None
    assert plan.effective_structure_tag("T-REWIRE", "technical") == "Electrical"
    assert plan.effective_structure_tag("T-REWIRE", "management") == "Site works"
    assert plan.effective_structure_tag("T-DEMO", "technical") is None


def test_loaded_plan_to_dict_is_json():
    d = _plan().to_dict()
    text = json.dumps(d, ensure_ascii=False)
    back = json.loads(text)
    assert list(back) == [f.name for f in dataclasses.fields(LoadedPlan)]
    assert back["format_version"] == "0.1"
    assert back["defaults_used"] == ["calendar.hours_per_day"]
    assert back["project"]["nodes"][2] == {
        "id": "T-REWIRE",
        "name": "Electrical rewiring",
        "kind": "task",
        "parent_id": "G-WORKS",
        "order": 1,
        "sizing_mode": "effort",
        "sizing": "12d",
    }
    assert back["project"]["calendar"]["holidays"] == [
        {"date": "2027-04-05", "name": "Easter Monday"}
    ]
    assert back["project"]["resources"] == [{"id": "P-ANA", "name": "Ana", "hourly_rate": "55"}]
    assert back["wbs"]["T-REWIRE"]["provenance"]["effort"]["kind"] == "proposed"
    assert back["wbs"]["T-REWIRE"]["location"] == {"file": "wbs/20-works.yaml", "line": 12}
    assert back["assignments"]["T-REWIRE/P-ANA"]["provenance"]["by"] == "estimator-agent"
    assert back["series_dependencies"][0]["id"] == "DEV->T-INT"
    assert back["needs"][0]["percent"] == "100"
    assert back["backlog"][2]["estimate"] == "3d" and back["backlog"][2]["estimate_text"] == "3pd"
    assert back["problems"][0]["fallback"] == "default used"
    assert _plan().to_dict() == d  # deterministic


# --------------------------------------------------------------------------- requirements (0.2)

REQ_LOC = SourceLocation("requirements.yaml", 8)


def _req(rid: str = "PRJ-004", line: int = 8, **changes: object) -> Requirement:
    return Requirement(rid, SourceLocation("requirements.yaml", line), "Phase A ...", **changes)  # type: ignore[arg-type]


def test_requirement_record():
    rec = Requirement(
        "PRJ-004",
        REQ_LOC,
        "Phase A shall be complete within six weeks of contract award.",
        level="L0",
        requirement_type="Constraint",
        status="Approved",
        provenance=SOURCE,
        other_fields={"verification": "Inspection"},
        last_line=13,
        fingerprint="3f2a9c0d1b7e",
    )
    assert rec.kind is RecordKind.REQUIREMENT and not rec.is_assumption
    assert rec.rationale is None
    assert isinstance(rec.other_fields, ReadOnlyMap)
    assert _req(kind="assumption").kind is RecordKind.ASSUMPTION
    assert _req(kind="assumption").is_assumption
    d = json.loads(json.dumps(rec.to_dict(), ensure_ascii=False))
    assert list(d) == [f.name for f in dataclasses.fields(Requirement)]
    assert d["kind"] == "requirement" and d["location"] == {"file": "requirements.yaml", "line": 8}
    assert d["provenance"]["ref"] == "brief.md §4"
    assert d["other_fields"] == {"verification": "Inspection"}
    assert rec == dataclasses.replace(rec)


@pytest.mark.parametrize(
    "changes",
    [
        {"kind": "title"},
        {"last_line": 7},
        {"last_line": 0},
        {"last_line": True},
        {"provenance": {"kind": "proposed"}},
        {"statement": None},
    ],
)
def test_requirement_record_rejects(changes: dict[str, object]):
    with pytest.raises((TypeError, ValueError)):
        _req(**changes)


def test_register_rows_and_columns():
    loc = SourceLocation("register.yaml", 9)
    title = RegisterRow("title", text="Commercial", tags={"origin": "RFT"}, index=0, location=loc)
    assert title.kind is RegisterRowKind.TITLE and title.arranged
    assert isinstance(title.tags, ReadOnlyMap)
    row = RegisterRow(RegisterRowKind.REQ, 1, req_id="COM-001", index=1, location=loc, last_line=9)
    assert row.to_dict() == {
        "kind": "req",
        "indent": 1,
        "req_id": "COM-001",
        "text": None,
        "tags": {},
        "index": 1,
        "location": {"file": "register.yaml", "line": 9},
        "last_line": 9,
        "fingerprint": None,
        "arranged": True,
    }
    unarranged = RegisterRow(RegisterRowKind.REQ, req_id="TEC-031")
    assert not unarranged.arranged and unarranged.to_dict()["arranged"] is False
    column = RegisterColumn("origin", "Origin", SourceLocation("register.yaml", 4))
    assert column.to_dict() == {
        "id": "origin",
        "name": "Origin",
        "location": {"file": "register.yaml", "line": 4},
    }


@pytest.mark.parametrize(
    "kwargs",
    [
        {"kind": "req"},
        {"kind": "req", "req_id": "X", "text": "t"},
        {"kind": "title"},
        {"kind": "note", "text": "n", "req_id": "X"},
        {"kind": "level", "text": "t"},
        {"kind": "title", "text": "t", "indent": -1},
        {"kind": "title", "text": "t", "indent": True},
        {"kind": "title", "text": "t", "indent": 1.0},
        {"kind": "title", "text": "t", "index": -1},
        {"kind": "title", "text": "t", "index": False},
        {
            "kind": "title",
            "text": "t",
            "index": 0,
            "location": SourceLocation("register.yaml", 9),
            "last_line": 8,
        },
    ],
)
def test_register_row_rejects(kwargs: dict[str, object]):
    with pytest.raises((TypeError, ValueError)):
        RegisterRow(**kwargs)  # type: ignore[arg-type]


def test_register():
    cols = [RegisterColumn("origin", "Origin", SourceLocation("register.yaml", 4))]
    rows = [
        RegisterRow("title", text="Project", index=0),
        RegisterRow("req", 1, req_id="PRJ-004", index=2),
    ]
    reg = Register("register.yaml", cols, rows, ["PRJ-010"])  # type: ignore[arg-type]
    assert isinstance(reg.rows, tuple) and reg.retired_ids == ("PRJ-010",)
    assert reg.column("origin") is cols[0] and reg.column("category") is None
    assert reg.arranged_ids == frozenset({"PRJ-004"})
    assert Register().to_dict() == {
        "file": None,
        "columns": [],
        "rows": [],
        "retired_ids": [],
        "sow_columns": [],
        "sow_rows": [],
        "std_columns": [],
        "std_rows": [],
    }
    with pytest.raises(ValueError):
        Register(rows=(RegisterRow("req", req_id="TEC-031"),))


def test_loaded_plan_register_rows_show_unarranged_records_last():
    records = (_req("COM-001", 8), _req("TEC-031", 20), _req("PRJ-004", 14), _req("TEC-032", 26))
    reg = Register(
        "register.yaml",
        rows=(
            RegisterRow("title", text="Project", index=0),
            RegisterRow("req", 1, req_id="PRJ-004", index=1),
            RegisterRow("note", 1, text="later", index=3),
            RegisterRow("req", 0, req_id="COM-001", index=4),
        ),
    )
    plan = _plan(requirement_records=records, register=reg)
    rows = plan.register_rows()
    assert [(r.kind.value, r.req_id or r.text, r.index) for r in rows] == [
        ("title", "Project", 0),
        ("req", "PRJ-004", 1),
        ("note", "later", 3),
        ("req", "COM-001", 4),
        ("req", "TEC-031", None),
        ("req", "TEC-032", None),
    ]
    assert all(r.indent == 0 and not r.tags and r.fingerprint is None for r in rows[4:])
    assert plan.requirement_record("PRJ-004") is records[2]
    assert plan.requirement_record("PRJ-010") is None
    assert plan.location_of("TEC-031") == SourceLocation("requirements.yaml", 20)
    # Without register.yaml every record is unarranged, in file order.
    bare = _plan(requirement_records=records)
    assert [r.req_id for r in bare.register_rows()] == ["COM-001", "TEC-031", "PRJ-004", "TEC-032"]
    assert _plan().register_rows() == ()


def test_loaded_plan_requirement_fields_are_checked_and_serialised():
    with pytest.raises(TypeError):
        _plan(register={"rows": []})
    plan = _plan(requirement_records=[_req()])
    assert isinstance(plan.requirement_records, tuple)
    back = json.loads(json.dumps(plan.to_dict(), ensure_ascii=False))
    assert back["requirement_records"][0]["id"] == "PRJ-004"
    assert back["register"] == {
        "file": None,
        "columns": [],
        "rows": [],
        "retired_ids": [],
        "sow_columns": [],
        "sow_rows": [],
        "std_columns": [],
        "std_rows": [],
    }
