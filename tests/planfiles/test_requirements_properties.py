"""Property tests of the requirements readers (R03, #211).

* Any valid ``requirements.yaml`` / ``register.yaml`` pair loads without exceptions and
  without problems, and the register shows every record exactly once.
* Unusable entries (random values in place of records, rows, columns, tags, level-file
  lines) never crash the loader; every record still appears once in the register.
"""

from __future__ import annotations

import tempfile
from pathlib import Path
from typing import Any

import pytest
import yaml
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from project_planner.planfiles.fingerprint import fingerprint_lines, split_lines
from project_planner.planfiles.loader import Loader
from project_planner.planfiles.model import LoadedPlan, Problem

from .conftest import HEADER

pytestmark = pytest.mark.property

SETTINGS = settings(max_examples=60, deadline=None, suppress_health_check=[HealthCheck.too_slow])

_id = st.from_regex(r"[A-Z]{2,4}-[0-9]{1,3}", fullmatch=True)
_text = st.text(
    alphabet=st.characters(blacklist_categories=("Cs", "Cc")), min_size=1, max_size=30
).filter(lambda s: s.strip() != "")
_word = st.from_regex(r"[A-Za-z][A-Za-z0-9 ]{0,12}", fullmatch=True)


def _load(files: dict[str, str]) -> LoadedPlan:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        for rel, text in {"plan.yaml": HEADER, **files}.items():
            path = root / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
        return Loader().load(root)


def _dump(data: Any) -> str:
    return yaml.safe_dump(data, allow_unicode=True, sort_keys=False, width=60)


@st.composite
def valid_pair(draw: st.DrawFn) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    ids = draw(st.lists(_id, min_size=0, max_size=12, unique=True))
    records: list[dict[str, Any]] = []
    for rid in ids:
        record: dict[str, Any] = {"id": rid, "statement": draw(_text)}
        if draw(st.booleans()):
            record["kind"] = draw(st.sampled_from(["requirement", "assumption"]))
        if draw(st.booleans()):
            record["level"] = draw(st.sampled_from(["L0", "L1", 2]))
        if draw(st.booleans()):
            record["requirement_type"] = draw(_word)
        if draw(st.booleans()):
            record["provenance"] = {"kind": "proposed", "by": "agent"}
        if draw(st.booleans()):
            record["extra_key"] = draw(st.one_of(_word, st.lists(_word, max_size=3)))
        records.append(record)
    columns = [{"id": f"c{i}", "name": f"Col {i}"} for i in range(draw(st.integers(0, 3)))]
    arranged = draw(st.permutations(ids))[: draw(st.integers(0, len(ids)))]
    rows: list[dict[str, Any]] = []
    indent = -1
    for rid in arranged:
        for _ in range(draw(st.integers(0, 1))):
            indent = draw(st.integers(0, indent + 1))
            rows.append({draw(st.sampled_from(["title", "note"])): draw(_text), "indent": indent})
        indent = draw(st.integers(0, indent + 1))
        row: dict[str, Any] = {"req": rid, "indent": indent}
        if columns and draw(st.booleans()):
            row["tags"] = {c["id"]: draw(_word) for c in columns if draw(st.booleans())}
        rows.append(row)
    register = {"columns": columns, "rows": rows, "retired_ids": ["OLD-1"]}
    return records, register


@SETTINGS
@given(pair=valid_pair())
def test_any_valid_pair_loads_cleanly(pair: tuple[list[dict[str, Any]], dict[str, Any]]) -> None:
    records, register = pair
    rows_text = "".join(
        "  - " + yaml.safe_dump(row, default_flow_style=True, width=10**6, allow_unicode=True)
        for row in register["rows"]
    )
    register_text = (
        _dump({"columns": register["columns"]})
        + ("rows:\n" + rows_text if rows_text else "rows: []\n")
        + _dump({"retired_ids": register["retired_ids"]})
    )
    requirements_text = _dump({"requirements": records})
    plan = _load({"requirements.yaml": requirements_text, "register.yaml": register_text})
    assert plan.problems == ()
    assert [r.id for r in plan.requirement_records] == [r["id"] for r in records]
    assert len(plan.register.rows) == len(register["rows"])
    shown = [r.req_id for r in plan.register_rows() if r.req_id is not None]
    assert sorted(shown) == sorted(r["id"] for r in records)
    lines = split_lines(requirements_text)
    for record in plan.requirement_records:
        assert record.location.line is not None and record.last_line is not None
        span = (record.location.line, record.last_line)
        assert record.fingerprint == fingerprint_lines(lines, span)
        assert lines[span[0] - 1].lstrip().startswith("- ")
    for row in plan.register.rows:
        assert row.location is not None and row.last_line == row.location.line


_scalar = st.one_of(
    st.none(), st.booleans(), st.integers(-3, 9), _text, _id, st.sampled_from(["", "~", "—"])
)
_value = st.recursive(
    _scalar,
    lambda inner: st.one_of(
        st.lists(inner, max_size=3),
        st.dictionaries(st.sampled_from(["id", "req", "x"]), inner, max_size=3),
    ),
    max_leaves=6,
)
_keys = st.sampled_from(
    [
        "id", "kind", "level", "type", "requirement_type", "statement", "status",
        "provenance", "parents", "Parent(s)", "req", "title", "note", "indent", "tags", "other",
    ]
)  # fmt: skip
_entry = st.one_of(_value, st.dictionaries(_keys, _value, max_size=6))


@SETTINGS
@given(
    records=st.one_of(_value, st.lists(_entry, max_size=8)),
    columns=st.one_of(_value, st.lists(_entry, max_size=4)),
    rows=st.one_of(_value, st.lists(_entry, max_size=10)),
    retired=_value,
    level_lines=st.lists(
        st.one_of(
            st.sampled_from(["```req", "```asm", "```", "```REQ", "  more", "ID: X-1", "Type:"]),
            st.builds(lambda k, v: f"{k}: {v}", _keys, _word),
            _text,
        ),
        max_size=20,
    ),
)
def test_unusable_entries_never_crash(
    records: Any, columns: Any, rows: Any, retired: Any, level_lines: list[str]
) -> None:
    plan = _load(
        {
            "requirements.yaml": _dump({"requirements": records}),
            "register.yaml": _dump({"columns": columns, "rows": rows, "retired_ids": retired}),
            "requirements/L0.md": "\n".join(level_lines) + "\n",
        }
    )
    assert all(isinstance(p, Problem) for p in plan.problems)
    ids = [r.id for r in plan.requirement_records]
    assert len(ids) == len(set(ids))
    shown = [r.req_id for r in plan.register_rows() if r.req_id is not None]
    assert sorted(shown) == sorted(ids)
    plan.to_dict()


@SETTINGS
@given(text=st.text(max_size=200), register=st.text(max_size=200))
def test_any_text_never_crashes(text: str, register: str) -> None:
    plan = _load({"requirements.yaml": text, "register.yaml": register, "requirements/L1.md": text})
    assert all(isinstance(p, Problem) for p in plan.problems)
