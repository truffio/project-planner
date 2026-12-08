"""Model-based properties of the edit layer (R05, #213).

Hypothesis writes small plans in varied hand-written styles (comments, blank lines,
CRLF, a BOM, quoting, unarranged records, rows written in block style) and applies
random sequences of every operation. After each edit:

* every line the edit did not write is byte-identical, and the files are clean for
  the schema and the loader's rules (:func:`conftest.check_result`);
* the plan read back (:mod:`oracle`) is the one a simple model expects: order of
  rows, texts, tags, columns, record fields, retired IDs, and the indent rules
  (explicit indents as asked, no row ever made deeper, nothing re-indented by an
  edit that does not change the outline);
* a new requirement's ID was never used before in the plan, and a deleted ID is
  retired.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

import pytest
import yaml
from hypothesis import HealthCheck, event, given, settings
from hypothesis import strategies as st

from project_planner.edits import PlanTexts

from .conftest import Plan, check_result
from .oracle import ViewRow, kind_of

pytestmark = pytest.mark.property

STATEMENTS = [
    "Doors shall open outwards.",
    "Two exits per floor.",
    "Shelving: 150 kg per metre.",
    "123",
    "yes",
    "Le café reste ouvert.",
    "Quote 'single' and \"double\".",
]
TAG_VALUES = ["RFT", "Design", "2027", "a, b", "x: y"]
COLUMNS = [("origin", "Origin"), ("category", "Category"), ("phase", "Phase")]
FIELDS = ["status", "rationale", "level", "requirement_type", "statement"]

# text the edits write: any one- or multi-line text that is not blank
EDIT_TEXT = st.text(
    alphabet=st.characters(
        codec="utf-8", exclude_categories=("Cs", "Cc"), exclude_characters="\ufeff"
    )
    | st.sampled_from(["\n", ":", "#", "'", '"', "-", " ", "{", "}", ",", "[", "&", "*", "!"]),
    min_size=1,
    max_size=14,
).filter(lambda t: t.strip() != "")


def yq(text: str) -> str:
    """Text as a hand-writer would put it in a flow or block context."""
    plain = text.strip() == text and not any(c in text for c in ":#{}[],&*!|>'\"%@`")
    try:
        plain = plain and yaml.safe_load(text) == text
    except yaml.YAMLError:
        plain = False
    return text if plain else json.dumps(text, ensure_ascii=False)


# ----------------------------------------------------------------------------- plans


@st.composite
def plans(draw: st.DrawFn) -> PlanTexts:
    newline = draw(st.sampled_from(["\n", "\r\n"]))
    bom = "\ufeff" if draw(st.booleans()) and draw(st.booleans()) else ""
    prefix = draw(st.sampled_from(["REQ", "TEC", "COM"]))
    numbers = draw(st.lists(st.integers(1, 40), unique=True, max_size=6))
    records = []
    for n in numbers:
        kind = "assumption" if draw(st.integers(0, 4)) == 0 else "requirement"
        records.append(((f"ASM-{n:03d}" if kind == "assumption" else f"{prefix}-{n:03d}"), kind))
    if len({r for r, _ in records}) != len(records):
        records = list(dict(records).items())

    req_lines: list[str] = []
    if records or draw(st.booleans()):
        if draw(st.booleans()):
            req_lines.append("# Requirements of the test plan.")
        req_lines.append("requirements:" if records else "requirements: []")
        for i, (rid, kind) in enumerate(records):
            if i and draw(st.booleans()):
                req_lines.append("")
            if draw(st.integers(0, 3)) == 0:
                req_lines.append(f"  # about {rid}")
            req_lines.append(f"  - id: {rid}")
            if kind == "assumption":
                req_lines.append("    kind: assumption")
            if draw(st.booleans()):
                req_lines.append(f"    level: L{draw(st.integers(0, 2))}")
            req_lines.append(f"    statement: {yq(draw(st.sampled_from(STATEMENTS)))}")
            if draw(st.booleans()):
                comment = "   # to check" if draw(st.booleans()) else ""
                req_lines.append(
                    f"    status: {draw(st.sampled_from(['Draft', 'Approved']))}{comment}"
                )
            if draw(st.booleans()):
                req_lines.append('    provenance: {kind: source, ref: "Brief §4"}')
    requirements = (
        bom + newline.join(req_lines) + (newline if draw(st.integers(0, 5)) else "")
        if req_lines
        else None
    )

    columns = draw(st.lists(st.sampled_from(COLUMNS), unique=True, max_size=2))
    arranged = draw(st.permutations([r for r, _ in records]))
    arranged = arranged[: draw(st.integers(0, len(arranged)))]
    items: list[tuple[str, str]] = [("req", r) for r in arranged]
    for i in range(draw(st.integers(0, 4))):
        kind = draw(st.sampled_from(["title", "note"]))
        text = f"{kind.capitalize()} {i}" + draw(st.sampled_from(["", ": part", " #2"]))
        items.insert(draw(st.integers(0, len(items))), (kind, text))
    reg_lines: list[str] = []
    if draw(st.booleans()):
        reg_lines.append("# The register, arranged by hand.")
    if columns:
        reg_lines.append("columns:")
        reg_lines += [f"  - {{id: {c}, name: {n}}}" for c, n in columns]
        reg_lines.append("")
    if items:
        reg_lines.append("rows:")
    previous = -1
    for kind, value in items:
        indent = draw(st.integers(0, previous + 1))
        previous = indent
        tags = {}
        for column, _ in columns:
            if draw(st.booleans()):
                tags[column] = draw(st.sampled_from(TAG_VALUES))
        if draw(st.integers(0, 5)) == 0:
            reg_lines.append(f"  # before {value}")
        parts = [f"{kind}: {yq(value)}"]
        if indent:
            parts.append(f"indent: {indent}")
        if tags:
            parts.append("tags: {" + ", ".join(f"{k}: {yq(v)}" for k, v in tags.items()) + "}")
        if draw(st.integers(0, 7)) == 0:  # a row written in block style by hand
            reg_lines.append(f"  - {parts[0]}")
            reg_lines += [f"    {p}" for p in parts[1:]]
        else:
            reg_lines.append("  - {" + ", ".join(parts) + "}")
    if draw(st.booleans()):
        retired = [f"{prefix}-{n:03d}" for n in draw(st.lists(st.integers(41, 45), unique=True))]
        reg_lines += ["", f"retired_ids: [{', '.join(retired)}]"]
    register = bom + newline.join(reg_lines) + newline if reg_lines or draw(st.booleans()) else None
    return PlanTexts(requirements, register)


# ----------------------------------------------------------------------------- the model


@dataclass
class Step:
    request: dict[str, Any]
    refused: str | None = None  # the problem code expected


def address(plan: Plan, position: int) -> dict[str, Any]:
    row = plan.view.rows[position]
    if not row.arranged:
        return {"id": row.value}
    return {"index": row.index, "fingerprint": row.fingerprint}


def same_name(name: str) -> str:
    """Column names compare without case and with runs of spaces as one."""
    return " ".join(name.split()).casefold()


def valid_outline(indents: list[int]) -> bool:
    previous = -1
    for indent in indents:
        if indent < 0 or indent > previous + 1:
            return False
        previous = indent
    return True


def rows_of(plan: Plan) -> list[ViewRow]:
    return plan.view.rows


class Model:
    """What the plan must look like after one operation."""

    def __init__(self, plan: Plan) -> None:
        self.rows = [(r.kind, r.value, r.indent, dict(r.tags)) for r in plan.view.rows]
        self.records = {r["id"]: dict(r) for r in plan.view.records}
        self.columns = list(plan.view.columns)
        self.retired = list(plan.view.retired)
        self.exact_indents: dict[str, int] | None = None  # value -> indent, when known
        self.indents_kept = True  # every row keeps its indent (except new ones)
        self.new_value: str | None = None


def check(before: Plan, model: Model, after: Plan) -> None:
    view = after.view
    shown = [(r.kind, r.value) for r in view.rows]
    assert shown == [(k, v) for k, v, _, _ in model.rows]
    assert {r.value: r.tags for r in view.rows} == {v: t for _, v, _, t in model.rows}
    assert view.columns == model.columns
    assert {r["id"]: r for r in view.records} == model.records
    assert view.retired == model.retired
    old = {r.value: r.indent for r in before.view.rows}
    new = {r.value: r.indent for r in view.rows}
    if model.exact_indents is not None:  # indent_rows: exactly as asked
        assert new == model.exact_indents
    for value, indent in new.items():
        if value in old and model.exact_indents is None:
            assert indent <= old[value], f"{value} made deeper"
            if model.indents_kept:
                assert indent == old[value], f"{value} re-indented"
    # every row shown is written at the indent shown (nothing for the loader to clamp)
    for row in view.rows:
        assert row.written == row.indent, row


# ----------------------------------------------------------------------------- steps


def draw_step(data: st.DataObject, plan: Plan, model: Model, counter: list[int]) -> Step | None:
    rows = rows_of(plan)
    view = plan.view
    op = data.draw(
        st.sampled_from(
            [
                "add_row",
                "set_row_text",
                "delete_rows",
                "move_rows",
                "indent_rows",
                "add_requirement",
                "set_field",
                "delete_requirement",
                "set_tag",
                "add_column",
                "rename_column",
                "move_column",
                "remove_column",
            ]
        )
    )
    counter[0] += 1
    n = len(rows)

    def positions(min_size: int = 1) -> list[int]:
        return sorted(
            data.draw(st.sets(st.integers(0, n - 1), min_size=min_size, max_size=min(n, 3)))
        )

    if op in ("add_row", "add_requirement"):
        after = data.draw(st.none() | st.integers(0, n - 1)) if n else None
        deepest = 0 if after is None else rows[after].indent + 1
        indent = data.draw(st.integers(0, deepest + 1))
        at = 0 if after is None else after + 1
        if op == "add_row":
            kind = data.draw(st.sampled_from(["title", "note"]))
            text = data.draw(EDIT_TEXT) + f" {counter[0]}"  # unique among rows
            request = {"op": op, "kind": kind, "text": text}
            value = text
        else:
            kind = data.draw(st.sampled_from(["requirement", "assumption"]))
            statement = data.draw(EDIT_TEXT)
            request = {"op": op, "kind": kind, "statement": statement}
            value = None  # the new ID
            kind = "req"
        request |= {"after": None if after is None else address(plan, after), "indent": indent}
        if indent > deepest:
            return Step(request, "INDENT_NOT_ALLOWED")
        model.rows.insert(at, (kind, value or "", indent, {}))
        model.indents_kept = False
        model.new_value = "?" if value is None else value
        if op == "add_requirement":
            model.records["?"] = {"id": "?", "statement": request["statement"]}
            if request["kind"] == "assumption":
                model.records["?"]["kind"] = "assumption"
        return Step(request)

    if not n and op in ("set_row_text", "delete_rows", "move_rows", "indent_rows", "set_tag"):
        return None

    if op == "set_row_text":
        texts = [i for i, r in enumerate(rows) if r.kind in ("title", "note")]
        if not texts:
            return None
        pos = data.draw(st.sampled_from(texts))
        text = data.draw(EDIT_TEXT) + f" {counter[0]}"
        kind, _, indent, tags = model.rows[pos]
        model.rows[pos] = (kind, text, indent, tags)
        return Step({"op": op, "row": address(plan, pos), "text": text})

    if op == "delete_rows":
        chosen = [p for p in positions() if rows[p].arranged]
        if not chosen:
            return None
        request = {"op": op, "rows": [address(plan, p) for p in chosen]}
        if any(rows[p].kind == "req" for p in chosen):
            return Step(request, "NOT_ALLOWED")
        model.rows = [r for i, r in enumerate(model.rows) if i not in chosen]
        model.indents_kept = False
        return Step(request)

    if op == "move_rows":
        chosen = positions()
        after = data.draw(st.none() | st.integers(0, n - 1))
        request = {
            "op": op,
            "rows": [address(plan, p) for p in chosen],
            "after": None if after is None else address(plan, after),
        }
        if after in chosen:
            return Step(request, "NOT_ALLOWED")
        moving = [model.rows[p] for p in chosen]
        rest = [r for i, r in enumerate(model.rows) if i not in chosen]
        at = 0 if after is None else rest.index(model.rows[after]) + 1
        model.rows = rest[:at] + moving + rest[at:]
        model.indents_kept = False
        return Step(request)

    if op == "indent_rows":
        if data.draw(st.booleans()):
            chosen = positions()
        else:  # a row with the rows nested under it, as the viewer sends them
            first = data.draw(st.integers(0, n - 1))
            chosen = [first]
            for i in range(first + 1, n):
                if rows[i].indent <= rows[first].indent:
                    break
                chosen.append(i)
        delta = data.draw(st.sampled_from([-1, 1]))
        request = {"op": op, "rows": [address(plan, p) for p in chosen], "delta": delta}
        indents = [r.indent + (delta if i in chosen else 0) for i, r in enumerate(rows)]
        if not valid_outline(indents):
            return Step(request, "INDENT_NOT_ALLOWED")
        model.exact_indents = {r.value: indent for r, indent in zip(rows, indents, strict=True)}
        model.indents_kept = False
        return Step(request)

    records = view.records
    if op == "set_field":
        if not records:
            return None
        record = data.draw(st.sampled_from(records))
        name = data.draw(st.sampled_from(FIELDS))
        value = data.draw(EDIT_TEXT if name == "statement" else st.none() | EDIT_TEXT)
        new = dict(record)
        if value is None:
            new.pop(name, None)
        else:
            new[name] = value
        model.records[record["id"]] = new
        return Step(
            {
                "op": op,
                "id": record["id"],
                "fingerprint": view.record_prints[record["id"]],
                "field": name,
                "value": value,
            }
        )

    if op == "delete_requirement":
        if not records:
            return None
        record = data.draw(st.sampled_from(records))
        rid = record["id"]
        del model.records[rid]
        model.rows = [r for r in model.rows if not (r[0] == "req" and r[1] == rid)]
        model.retired.append(rid)
        model.indents_kept = False
        return Step({"op": op, "id": rid, "fingerprint": view.record_prints[rid]})

    if op == "set_tag":
        if not view.columns:
            return None
        pos = data.draw(st.integers(0, n - 1))
        column = data.draw(st.sampled_from([c for c, _ in view.columns]))
        value = data.draw(
            st.none()
            | st.sampled_from(TAG_VALUES)
            | EDIT_TEXT.map(lambda t: t.replace("\n", " ")).filter(str.strip)
        )
        kind, text, indent, tags = model.rows[pos]
        tags = dict(tags)
        if value is None:
            tags.pop(column, None)
        else:
            tags[column] = value
        model.rows[pos] = (kind, text, indent, tags)
        return Step({"op": op, "row": address(plan, pos), "column": column, "value": value})

    names = [name for _, name in view.columns]
    if op == "add_column":
        name = data.draw(st.sampled_from(["Owner", "Due date", "origin", "Phase: 2"]) | EDIT_TEXT)
        at = data.draw(st.none() | st.integers(0, len(names) + 1))
        request = {"op": op, "name": name} | ({} if at is None else {"at": at})
        if same_name(name) in {same_name(x) for x in names}:
            return Step(request, "COLUMN_NAME_TAKEN")
        position = len(names) if at is None else min(at, len(names))
        model.columns.insert(position, ("?", name))
        return Step(request)

    if not names:
        return None
    column = data.draw(st.sampled_from([c for c, _ in view.columns]))
    index = [c for c, _ in view.columns].index(column)
    if op == "rename_column":
        name = data.draw(st.sampled_from(["Owner", "Origin", "CATEGORY"]) | EDIT_TEXT)
        request = {"op": op, "id": column, "name": name}
        others = {same_name(x) for c, x in view.columns if c != column}
        if same_name(name) in others:
            return Step(request, "COLUMN_NAME_TAKEN")
        model.columns[index] = (column, name)
        return Step(request)
    if op == "move_column":
        to = data.draw(st.integers(0, len(names) + 1))
        moved = model.columns.pop(index)
        model.columns.insert(min(to, len(model.columns)), moved)
        return Step({"op": op, "id": column, "to": to})
    # remove_column
    model.columns.pop(index)
    model.rows = [
        (k, v, i, {c: x for c, x in t.items() if c != column}) for k, v, i, t in model.rows
    ]
    return Step({"op": op, "id": column})


@settings(
    max_examples=120,
    deadline=None,
    suppress_health_check=[HealthCheck.too_slow, HealthCheck.data_too_large],
)
@given(plans(), st.data())
def test_random_edits_keep_the_files_exact_and_read_back_as_expected(
    files: PlanTexts, data: st.DataObject
) -> None:
    plan = Plan(files)
    assert plan.view.rule_problems == [] and plan.view.schema_problems == []
    ever = set(plan.view.record_ids) | set(plan.view.retired)
    counter = [0]
    for _ in range(data.draw(st.integers(1, 6))):
        model = Model(plan)
        step = draw_step(data, plan, model, counter)
        if step is None:
            continue
        result, after = plan.apply(step.request)
        event(f"{step.request['op']} {result.status}")
        if step.refused is not None:
            assert result.status == 400, (step.request, result.answer)
            assert result.answer["problem"]["code"] == step.refused
            assert after.files == plan.files
            continue
        assert result.status == 200, (step.request, result.answer)
        check_result(plan, result, after)
        created = result.answer.get("created_id")
        if step.request["op"] == "add_requirement":
            assert created not in ever, created
            assert (
                kind_of(next(r for r in after.view.records if r["id"] == created))
                == step.request["kind"]
            )
            record = model.records.pop("?")
            model.records[created] = {**record, "id": created}
            model.rows = [
                (k, created if v == "" and k == "req" else v, i, t) for k, v, i, t in model.rows
            ]
            ever.add(created)
        if step.request["op"] == "add_column":
            model.columns = [(created if c == "?" else c, n) for c, n in model.columns]
        if model.new_value is not None:
            value = created if model.new_value == "?" else model.new_value
            assert after.shown(value).indent == step.request["indent"]
        check(plan, model, after)
        ever |= set(after.view.retired)
        plan = after
