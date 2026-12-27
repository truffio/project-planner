"""Requirements and the register by talking: TO #284-#289 (M17, #339)."""

from __future__ import annotations

import random
from collections.abc import Callable
from pathlib import Path
from typing import Any

from .helpers import check, copy_fixture
from .mcp_client import OWNER, Assistant, proposed, source

REQ = "requirements.yaml"
REG = "register.yaml"


def rows(a: Assistant) -> list[tuple[str, int]]:
    """The register as written: (requirement ID or text, indent)."""
    return [
        (r.get("req") or r.get("title") or r["note"], r.get("indent", 0))
        for r in a.data(REG)["rows"]
    ]


def add(statement: str, origin: dict[str, Any], **more: Any) -> dict[str, Any]:
    return {"op": "add_requirement", "statement": statement, "origin": origin, **more}


def test_to284_requirements_are_extracted_with_their_source(assistant: Assistant) -> None:
    """TO #284: quoted ones cite the document, a formulated one is proposed; IDs follow D52."""
    quoted = [
        ("rfp.md §2.3", "The contractor shall protect the floors and the stairs during the works."),
        ("rfp.md §2.4", "Waste shall be removed from the site at least once a week."),
        ("rfp.md §2.5",
         "Noisy work shall take place only between 08:00 and 18:00 on working days."),
    ]  # fmt: skip
    answer = assistant.change(
        "change_requirements",
        *(add(text, source(ref, text), level="L1") for ref, text in quoted),
        add("The contractor shall name a site contact.", proposed("implied by §1"), level="L1"),
        add("The street can take a skip.", proposed("the brief does not say"), kind="assumption",
            place_after={"id": "ASM-001"}, indent=1),
    )  # fmt: skip
    ids = [c["id"] for c in answer["created"]]
    # The next free number of each prefix.
    assert ids == ["REQ-032", "REQ-033", "REQ-034", "REQ-035", "ASM-002"]
    for rid, (ref, text) in zip(ids, quoted, strict=False):
        item = assistant.item(rid)
        assert item["statement"] == text
        origin = item["origin"]
        assert (origin["kind"], origin["ref"], origin["quote"]) == ("source", ref, text)
    contact = assistant.item("REQ-035")["origin"]
    assert (contact["kind"], contact["note"]) == ("proposed", "implied by §1")
    assert assistant.item("ASM-002")["kind"] == "assumption"
    shown = rows(assistant)
    assert shown[shown.index(("ASM-001", 1)) + 1] == ("ASM-002", 1)
    assert check(assistant.folder) == []


def test_to285_fields_change_and_multi_line_statements_stay_so(assistant: Assistant) -> None:
    """TO #285: a folded statement keeps its lines, whether it or another field changes (D54)."""
    before = assistant.files()[REQ].decode("utf-8").splitlines()
    assistant.change(
        "change_requirements",
        {"op": "set_field", "id": "REQ-021", "field": "status", "value": "Approved"},
    )
    after = assistant.files()[REQ].decode("utf-8").splitlines()
    changed = [(old, new) for old, new in zip(before, after, strict=True) if old != new]
    assert changed == [("    status: Draft", "    status: Approved")]

    # A new statement sent over several lines is kept over those lines, folded as it was.
    first = "All the wiring and the sockets shall be replaced with an"
    second = "installation that passes the electrical inspection."
    assistant.change(
        "change_requirements",
        {"op": "set_field", "id": "REQ-012", "field": "statement", "value": f"{first}\n{second}",
         "origin": OWNER},
    )  # fmt: skip
    assert assistant.item("REQ-012")["statement"] == f"{first} {second}"
    text = assistant.files()[REQ].decode("utf-8").replace("\r\n", "\n")
    assert f"    statement: >-\n      {first}\n      {second}\n" in text

    # Sent as one line, as an assistant reads it, it is kept over several lines too (#383).
    statement = f"{first} {second} The old wiring shall be taken out of the walls."
    assistant.change(
        "change_requirements",
        {"op": "set_field", "id": "REQ-012", "field": "statement", "value": statement,
         "origin": OWNER},
    )  # fmt: skip
    assert assistant.item("REQ-012")["statement"] == statement
    text = assistant.files()[REQ].decode("utf-8").replace("\r\n", "\n")
    record = text[text.index("  - id: REQ-012") : text.index("    rationale: The old wiring")]
    body = record.split("    statement: >-\n")[1].splitlines()
    assert len(body) == 3 and " ".join(line.strip() for line in body) == statement


def test_to286_a_deleted_id_is_never_given_again(assistant: Assistant) -> None:
    """TO #286: REQ-031 had the highest number; the next ones are still 032 and 033."""
    assistant.change("change_requirements", {"op": "delete_requirement", "id": "REQ-031"})
    assert "REQ-031" in assistant.data(REG)["retired_ids"]
    answer = assistant.change(
        "change_requirements",
        *(add(text, OWNER, place_after={"id": "REQ-002"}) for text in ("New pipes.", "No leaks.")),
    )
    assert [c["id"] for c in answer["created"]] == ["REQ-032", "REQ-033"]
    assert "REQ-031" not in assistant.files()[REQ].decode("utf-8")


# ============================================================================ the register


def test_to287_the_register_is_arranged_as_by_hand(
    tmp_path: Path, assistant: Assistant, assistant_on: Callable[[Path], Assistant]
) -> None:
    """TO #287: the assistant's one call and the viewer's edits write the same file."""
    assistant.change(
        "arrange_register",
        {"op": "add_row", "kind": "title", "text": "Safety", "label": "safety"},
        {"op": "move_rows", "rows": [{"id": "REQ-012"}, {"id": "REQ-020"}],
         "place_after": {"id": "@safety"}},
        {"op": "indent_rows", "rows": [{"id": "REQ-020"}], "delta": 1},
        {"op": "add_row", "kind": "note", "text": "Ask the inspector.", "indent": 1,
         "place_after": {"id": "@safety"}},
        {"op": "move_rows", "rows": [{"id": "REQ-005"}], "place_after": {"id": "ASM-001"}},
        {"op": "indent_rows", "rows": [{"id": "REQ-031"}], "delta": -1},
    )  # fmt: skip

    viewer = assistant_on(copy_fixture("assistant", tmp_path, as_name="by_hand"))

    def at(name: str) -> dict[str, Any]:
        """The row as the viewer names it: its place and fingerprint in the snapshot."""
        for r in viewer.snapshot()["register"]["rows"]:
            if name in (r.get("id"), r.get("text")):
                return {"index": r["index"], "fingerprint": r["fingerprint"]}
        raise KeyError(name)

    def edit(**request: Any) -> None:
        saved = viewer.viewer_edit(**request)
        assert saved.status_code == 200, saved.text

    last = viewer.snapshot()["register"]["rows"]
    end = max((r for r in last if r["index"] is not None), key=lambda r: r["index"])
    edit(op="add_row", kind="title", text="Safety", indent=0,
         after={"index": end["index"], "fingerprint": end["fingerprint"]})  # fmt: skip
    edit(op="move_rows", rows=[at("REQ-012"), at("REQ-020")], after=at("Safety"))
    edit(op="indent_rows", rows=[at("REQ-020")], delta=1)
    edit(op="add_row", kind="note", text="Ask the inspector.", indent=1, after=at("Safety"))
    edit(op="move_rows", rows=[at("REQ-005")], after=at("ASM-001"))
    edit(op="indent_rows", rows=[at("REQ-031")], delta=-1)

    assert assistant.files()[REG] == viewer.files()[REG]
    shown = [name for name, _ in rows(assistant)]
    assert shown[-4:] == ["Safety", "Ask the inspector.", "REQ-012", "REQ-020"]


def test_to288_columns_and_tags_are_managed_many_rows_at_a_time(assistant: Assistant) -> None:
    """TO #288: one call tags all; removing the column removes its tags and nothing else."""

    def tag(rid: str, column: str, value: str) -> dict[str, Any]:
        return {"op": "set_tag", "row": {"id": rid}, "column": column, "value": value}

    # REQ-021 is not in the register yet: a tag on it arranges it. Another column stays.
    assistant.change(
        "arrange_register",
        {"op": "add_column", "name": "Priority", "label": "p"},
        *(tag(rid, "@p", "High") for rid in ("REQ-020", "REQ-021", "REQ-001")),
    )
    without = assistant.files()

    from_rfp = [r["id"] for r in assistant.data(REQ)["requirements"]
                if r["provenance"].get("ref", "").startswith("rfp.md")]  # fmt: skip
    assert from_rfp == ["REQ-020", "REQ-021"]
    assistant.change(
        "arrange_register",
        {"op": "add_column", "name": "Origin", "label": "o"},
        *(tag(rid, "@o", "RFT") for rid in from_rfp),
    )
    tags = {r["req"]: r["tags"] for r in assistant.data(REG)["rows"] if r.get("tags")}
    assert tags == {
        "REQ-001": {"priority": "High"},
        "REQ-020": {"priority": "High", "origin": "RFT"},
        "REQ-021": {"priority": "High", "origin": "RFT"},
    }

    assistant.change("arrange_register", {"op": "rename_column", "id": "origin", "name": "From"})
    assistant.change("arrange_register", {"op": "move_column", "id": "origin", "to": 0})
    assert assistant.data(REG)["columns"] == [
        {"id": "origin", "name": "From"},  # the ID stays
        {"id": "priority", "name": "Priority"},
    ]
    assistant.change("arrange_register", {"op": "remove_column", "id": "origin", "confirmed": True})
    assert assistant.files() == without


def test_to289_a_requirement_appears_once_after_any_rearrangement(assistant: Assistant) -> None:
    """TO #289: 30 random moves and indents (seeded) lose and repeat nothing."""
    rng = random.Random(289)
    before = assistant.files()
    names = sorted(name for name, _ in rows(assistant))
    applied = 0
    for _ in range(200):
        shown = [r for r in assistant.call("get_register")["rows"] if r["index"] is not None]
        refs = [{"row": r["index"], "fingerprint": r["fingerprint"]} for r in shown]
        chosen = rng.sample(refs, rng.randint(1, 3))
        if rng.random() < 0.6:
            change = {"op": "move_rows", "rows": chosen, "place_after": rng.choice([*refs, None])}
        else:
            change = {"op": "indent_rows", "rows": chosen, "delta": rng.choice([-1, 1])}
        applied += assistant.send("arrange_register", change)["ok"]
        assert sorted(name for name, _ in rows(assistant)) == names
        if applied == 30:
            break
    assert applied == 30
    after = assistant.files()
    assert after[REG] != before[REG]
    assert {n: t for n, t in after.items() if n != REG} == {
        n: t for n, t in before.items() if n != REG
    }
    shown_ids = [r["id"] for r in assistant.snapshot()["register"]["rows"] if r.get("id")]
    assert len(shown_ids) == len(set(shown_ids)) == 9
    assert check(assistant.folder) == []
