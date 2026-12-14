"""Property tests of the WBS operations on generated plans (M03, #325).

Plans of every shape the operations meet: items in plan.yaml and in wbs/ files, LF or CRLF,
with or without BOM, blank lines between entries or not, comments, tasks written as one flow
mapping, dependencies in flow and block lists. Each example applies one operation and checks:

* a refusal or conflict writes nothing, and never because the change could not be written;
* the lines of every item the answer does not name are byte for byte what they were, and so
  are the lines outside the items;
* the plan read back is the plan expected (names, sizes, parents and order, dependencies);
* no problem appears; new IDs were never used; deleted IDs are retired;
* the fingerprints answered are the ones the next edit checks.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from typing import Any

import pytest
from hypothesis import HealthCheck, assume, event, given, settings
from hypothesis import strategies as st

from project_planner.edits import PlanFiles, apply_change
from project_planner.edits.wbs import item_fingerprints
from project_planner.edits.wbs._index import Index

from ..conftest import ANSWER_SCHEMA
from .helpers import TODAY, problem_codes

pytestmark = pytest.mark.property


@dataclass
class Item:
    id: str
    kind: str
    name: str
    children: list[Item] = field(default_factory=list)
    size: tuple[str, str] | None = None
    after: list[tuple[str, str, str | None]] = field(default_factory=list)
    flow: bool = False
    comment: bool = False
    after_block: bool = False
    typed_group: bool = False


@dataclass
class Gen:
    newline: str
    bom: bool
    blank: bool
    top_in_plan: list[Item]
    files: list[tuple[str, Item]]
    retired: list[str]

    def walk(self) -> list[Item]:
        out: list[Item] = []

        def down(item: Item) -> None:
            out.append(item)
            for child in item.children:
                down(child)

        for item in [*self.top_in_plan, *(i for _, i in self.files)]:
            down(item)
        return out


NAMES = st.sampled_from(["Alpha", "Wiring & pipes", "x", "Étage 2", "Plan: phase", "Q#1"])


@st.composite
def gen_plans(draw: Any) -> Gen:
    counter = Counter[str]()
    numbered = draw(st.booleans())
    done: list[Item] = []

    def new_id(kind: str) -> str:
        prefix = {"group": "G-", "task": "T-", "milestone": "M-"}[kind]
        counter[prefix] += 1
        if numbered:
            return f"{prefix}{counter[prefix]:03d}"
        return f"{prefix}{'ABCDEFGHIJKLMNOP'[counter[prefix] % 16]}{counter[prefix]}X"

    def item(depth: int) -> Item:
        kind = draw(
            st.sampled_from(
                ["task", "task", "milestone", "group"] if depth < 3 else ["task", "milestone"]
            )
        )
        it = Item(new_id(kind), kind, draw(NAMES))
        it.comment = draw(st.booleans())
        if kind == "group":
            n = draw(st.integers(0, 3))
            it.typed_group = n == 0
            it.children = [item(depth + 1) for _ in range(n)]
            it.typed_group = it.typed_group or not it.children
        else:
            if kind == "task" and draw(st.booleans()):
                it.size = (
                    draw(st.sampled_from(["duration", "effort"])),
                    draw(st.sampled_from(["2d", "4h", "1.5 days"])),
                )
            preds = [d for d in done if d.kind in ("task", "milestone")]
            if preds:
                for p in draw(
                    st.lists(st.sampled_from(preds), max_size=2, unique_by=lambda i: i.id)
                ):
                    it.after.append(
                        (
                            p.id,
                            draw(st.sampled_from(["FS", "SS", "FF"])),
                            draw(st.sampled_from([None, "1d", "-2h"])),
                        )
                    )
            it.flow = draw(st.booleans())
            it.after_block = draw(st.booleans())
            done.append(it)
        return it

    top_in_plan = [item(0) for _ in range(draw(st.integers(0, 2)))]
    files = []
    for k in range(draw(st.integers(0, 3))):
        root = Item(new_id("group"), "group", draw(NAMES))
        root.children = [item(1) for _ in range(draw(st.integers(0, 3)))]
        root.typed_group = not root.children
        files.append((f"wbs/{(k + 1) * 10}-f{k}.yaml", root))
    assume(top_in_plan or files)
    retired = ["T-900"] if draw(st.booleans()) else []
    return Gen(
        draw(st.sampled_from(["\n", "\r\n"])),
        draw(st.booleans()),
        draw(st.booleans()),
        top_in_plan,
        files,
        retired,
    )


def q(text: str) -> str:
    plain = all(c.isalnum() or c in " -." for c in text) and not text[0].isdigit()
    return text if plain else '"' + text.replace('"', '\\"') + '"'


def entry_lines(it: Item, dash: int, blank: bool) -> list[str]:
    pad = " " * (dash + 2)
    lead = " " * dash + "- "
    out = [" " * dash + "# about " + it.id] if it.comment else []
    if it.flow and not it.children and it.kind != "group":
        pairs = [f"id: {it.id}", f"name: {q(it.name)}"]
        if it.kind == "milestone":
            pairs.append("type: milestone")
        if it.size:
            pairs.append(f"{it.size[0]}: {it.size[1]}")
        if it.after:
            pairs.append("after: [" + ", ".join(dep_text(d) for d in it.after) + "]")
        return [*out, lead + "{" + ", ".join(pairs) + "}"]
    body = [f"id: {it.id}", f"name: {q(it.name)}"] + body_lines(it, blank)
    return [*out, lead + body[0], *(pad + b if b else b for b in body[1:])]


def dep_text(d: tuple[str, str, str | None]) -> str:
    pred, t, lag = d
    if t == "FS" and lag is None:
        return pred
    parts = (
        [f"item: {pred}"] + ([f"type: {t}"] if t != "FS" else []) + ([f"lag: {lag}"] if lag else [])
    )
    return "{" + ", ".join(parts) + "}"


def body_lines(it: Item, blank: bool) -> list[str]:
    """The keys after id and name, at column 0."""
    out: list[str] = []
    if it.kind == "milestone" or (it.kind == "group" and it.typed_group):
        out.append(f"type: {it.kind}")
    if it.size:
        out.append(f"{it.size[0]}: {it.size[1]}")
        out.append("# sized by hand")
    if it.after:
        if it.after_block:
            out.append("after:")
            out += [f"  - {dep_text(d)}" for d in it.after]
        else:
            out.append("after: [" + ", ".join(dep_text(d) for d in it.after) + "]")
    if it.kind == "group" and it.children:
        out.append("items:")
        for i, child in enumerate(it.children):
            if i and blank:
                out.append("")
            out += entry_lines(child, 2, blank)
    if it.size:
        out += ["provenance:", f"  {it.size[0]}: {{kind: owner, by: owner, date: 2026-12-01}}"]
    return out


def render(g: Gen) -> dict[str, str | None]:
    nl = g.newline
    bom = "\ufeff" if g.bom else ""
    plan = [
        "# generated plan",
        'format: "0.2"',
        "project:",
        "  id: GEN",
        "  name: Generated",
        "  start: 2027-01-04",
        "",
    ]
    if g.top_in_plan:
        plan.append("wbs:")
        for i, it in enumerate(g.top_in_plan):
            if i and g.blank:
                plan.append("")
            plan += entry_lines(it, 2, g.blank)
        plan.append("")
    if g.retired:
        plan.append("retired_ids: [" + ", ".join(g.retired) + "]")
    texts: dict[str, str | None] = {"plan.yaml": bom + nl.join(plan) + nl}
    for path, root in g.files:
        lines = ["# a file", f"id: {root.id}", f"name: {q(root.name)}", *body_lines(root, g.blank)]
        texts[path] = nl.join(lines) + nl
    return texts


OPS = [
    "add_item",
    "set_item",
    "move_item",
    "delete_item",
    "set_sizing",
    "clear_sizing",
    "add_dependency",
    "set_dependency",
    "remove_dependency",
]


@st.composite
def cases(draw: Any, op: str) -> tuple[dict[str, str | None], dict[str, Any]]:
    g = draw(gen_plans())
    texts = render(g)
    items = g.walk()
    ids = [i.id for i in items] + ["T-NOPE"]
    groups = [i.id for i in items if i.kind == "group"]
    tasks = [i.id for i in items if i.kind == "task"] or ids
    ends = [i.id for i in items if i.kind in ("task", "milestone")] or ids
    any_id = st.sampled_from(ids)
    request: dict[str, Any] = {"op": op}
    if op in ("add_item", "move_item"):
        if op == "add_item":
            request.update(
                kind=draw(st.sampled_from(["group", "task", "milestone"])), name=draw(NAMES)
            )
        else:
            request["id"] = draw(any_id)
        parent = draw(st.sampled_from([None, *groups]))
        request["parent"] = parent
        place = draw(st.sampled_from(["last", "first", "after"]))
        if place == "first":
            request["place_after"] = None
        elif place == "after":
            request["place_after"] = draw(any_id)
    elif op == "set_item":
        request["id"] = draw(any_id)
        request["name"] = draw(NAMES)
        if draw(st.booleans()):
            request["description"] = draw(st.sampled_from([None, "Two\nlines", "one: line"]))
    elif op == "delete_item":
        request.update(id=draw(any_id), confirmed=True)
    elif op == "set_sizing":
        request.update(id=draw(st.sampled_from(tasks)), origin={"kind": "owner"})
        request[draw(st.sampled_from(["effort", "duration"]))] = draw(
            st.sampled_from(["3d", "16h", "0d", "5"])
        )
    elif op == "clear_sizing":
        request["id"] = draw(st.sampled_from(tasks))
    else:
        request.update(
            predecessor=draw(st.sampled_from(ends)), successor=draw(st.sampled_from(ends))
        )
        if op != "remove_dependency":
            request["type"] = draw(st.sampled_from(["FS", "SS", "FF", "SF"]))
            if draw(st.booleans()):
                request["lag"] = draw(st.sampled_from(["2d", "-1d", "+4h"]))
    return texts, request


def model(texts: dict[str, str | None]) -> dict[str, Any]:
    plan = PlanFiles(texts).plan()
    nodes = {n.id: n for n in plan.project.nodes}
    children: dict[str | None, list[str]] = {}
    for n in sorted(nodes.values(), key=lambda n: (n.order, n.id)):
        children.setdefault(n.parent_id, []).append(n.id)
    return {
        "names": {k: n.name for k, n in nodes.items()},
        "parents": {k: n.parent_id for k, n in nodes.items()},
        "children": children,
        "sizes": {k: i.sizing_text for k, i in plan.wbs.items()},
        "deps": {(d.pred_id, d.succ_id): str(d.type) for d in plan.project.dependencies},
        "retired": set(plan.retired_ids),
    }


def content(text: str) -> list[str]:
    """The lines of an item that hold keys or values (not blank lines or comments)."""
    return [line for line in text.split("\n") if line.strip() and not line.strip().startswith("#")]


def descendants(m: dict[str, Any], item_id: str) -> list[str]:
    out = [item_id]
    for child in m["children"].get(item_id, []):
        out += descendants(m, child)
    return out


@pytest.mark.parametrize("op", OPS)
@settings(suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much], deadline=None)
@given(data=st.data())
def test_one_operation_on_a_generated_plan(op: str, data: Any) -> None:
    texts, request = data.draw(cases(op))
    before = Index(texts)
    assert not before.unreadable
    old = model(texts)
    result = apply_change(PlanFiles(texts), request, today=TODAY)
    code = result.answer.get("problem", {}).get("code", "")
    event(f"{request['op']} {result.status} {code}".strip())
    assert not list(ANSWER_SCHEMA.iter_errors(result.answer)), result.answer
    if result.status != 200:
        assert result.writes == ()
        message = str(result.answer.get("problem", {}).get("message", ""))
        assert "cannot be written line by line" not in message, (request, message)
        return
    after_texts = {**texts, **dict(result.writes)}
    after = Index(after_texts)
    new = model(after_texts)
    named = {i["id"] for i in result.answer.get("items", ())}
    # untouched items: their own lines as they were
    # (comment and blank lines between entries may change hands when an entry goes: they are
    # checked below as a whole)
    old_own, new_own = before.own_texts(), after.own_texts()
    for key, (_, lines) in old_own.items():
        if key[1] not in named and key in new_own:
            assert content(new_own[key][1]) == content(lines), (key, request)
    gone_spans = {
        (n.file, line)
        for n in before.all_nodes()
        if n.id in named and n.id not in {i.id for i in after.all_nodes()}
        for line in range(n.first, n.last + 1)
    }
    kept_comments = Counter(
        before.lines(name)[i].strip()
        for name in before.docs
        for i in range(len(before.lines(name)))
        if before.lines(name)[i].strip().startswith("#") and (name, i + 1) not in gone_spans
    )
    comments_after = Counter(
        line.strip()
        for name in after.docs
        for line in after.lines(name)
        if line.strip().startswith("#")
    )
    assert not kept_comments - comments_after, (kept_comments - comments_after, request)
    # line endings and BOM kept
    for name, text in result.writes:
        was = texts.get(name)
        if text is None or was is None:
            continue
        assert text.startswith("\ufeff") == was.startswith("\ufeff")
        if "\r\n" in was:
            assert text.count("\n") == text.count("\r\n"), name
        else:
            assert "\r" not in text, name
    # the lines of plan.yaml outside the WBS keep their order and bytes
    frame = [line for line in str(texts["plan.yaml"]).splitlines() if line[:1] not in " -"]
    frame_after = [
        line for line in str(after_texts["plan.yaml"]).splitlines() if line[:1] not in " -"
    ]
    strip = ("retired_ids:", "wbs:")
    assert [f for f in frame if f and not f.startswith(strip)] == [
        f for f in frame_after if f and not f.startswith(strip)
    ]
    # no problem appears
    grown = problem_codes(after_texts) - problem_codes(texts)
    assert not grown, (grown, request)
    # the fingerprints answered are the current ones
    prints = {k[1]: v for k, v in item_fingerprints(after_texts).items()}
    for item in result.answer.get("items", ()):
        if "fingerprint" in item and item["kind"] in ("group", "task", "milestone"):
            assert prints.get(item["id"]) == item["fingerprint"], item
    # the plan read back
    expected = {k: (dict(v) if isinstance(v, dict) else v) for k, v in old.items()}
    if op == "set_item":
        expected["names"][request["id"]] = request["name"]
    elif op == "set_sizing":
        size = "effort" if "effort" in request else "duration"
        expected["sizes"][request["id"]] = request[size]
    elif op == "clear_sizing":
        expected["sizes"][request["id"]] = None
    elif op == "add_dependency" or op == "set_dependency":
        expected["deps"][(request["predecessor"], request["successor"])] = request["type"]
    elif op == "remove_dependency":
        expected["deps"].pop((request["predecessor"], request["successor"]), None)
    elif op == "delete_item" and request["id"] in old["names"]:
        gone = set(descendants(old, request["id"]))
        for part in ("names", "parents", "sizes"):
            expected[part] = {k: v for k, v in expected[part].items() if k not in gone}
        expected["deps"] = {k: v for k, v in expected["deps"].items() if not gone & set(k)}
        assert gone <= new["retired"]
    elif op == "add_item":
        made = result.answer["created_id"]
        assert made not in before.used and made not in old["retired"]
        assert new["parents"][made] == request["parent"]
        expected["names"][made] = request["name"]
        expected["parents"][made] = request["parent"]
        expected["sizes"][made] = None
    elif op == "move_item":
        assert new["parents"][request["id"]] == request["parent"]
        expected["parents"][request["id"]] = request["parent"]
        siblings = [s for s in new["children"].get(request["parent"], []) if s != request["id"]]
        where = request.get("place_after", "last")
        at = new["children"][request["parent"]].index(request["id"])
        if where is None:
            assert at == 0
        elif where == "last":
            assert at == len(siblings)
        elif where != request["id"]:
            assert at == siblings.index(where) + 1
    for part in ("names", "parents", "sizes", "deps"):
        assert new[part] == expected[part], (part, request)
    assert old["retired"] <= new["retired"]
