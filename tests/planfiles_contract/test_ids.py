"""ID-rule tests (R01 #209): the prefix comes from the nearest record of the same kind above,
REQ-/ASM- otherwise; the number follows the highest ever used (retired IDs included) and keeps
its width. The register fixture's expected IDs are those of its README and the procedures."""

from __future__ import annotations

import pytest
import yaml
from hypothesis import given
from hypothesis import strategies as st

from project_planner.planfiles.ids import (
    DEFAULT_ID_PREFIXES,
    DEFAULT_ID_WIDTH,
    NumberedId,
    new_record_id,
    split_id,
)
from project_planner.planfiles.model import RecordKind

from .conftest import PLANS

pytestmark = pytest.mark.unit

R = RecordKind.REQUIREMENT
A = RecordKind.ASSUMPTION


# --------------------------------------------------------------------------- split_id


@pytest.mark.parametrize(
    ("record_id", "expected"),
    [
        ("TEC-013", NumberedId("TEC-", 13, 3)),
        ("L1-ELEC-002", NumberedId("L1-ELEC-", 2, 3)),
        ("R7", NumberedId("R", 7, 1)),
        ("REQ-0001", NumberedId("REQ-", 1, 4)),
        ("A.B_C-10", NumberedId("A.B_C-", 10, 2)),
        ("SAFETY", None),
        ("2024", None),
        ("TEC-01a", None),
        ("TEC-٣", None),  # only ASCII digits count
    ],
)
def test_split_id(record_id: str, expected: NumberedId | None):
    assert split_id(record_id) == expected
    if expected is not None:
        assert str(expected) == record_id


def test_defaults():
    assert DEFAULT_ID_PREFIXES == {
        R: "REQ-",
        A: "ASM-",
        RecordKind.SOW: "SOW-",
        RecordKind.STANDARD: "STD-",
    }
    assert DEFAULT_ID_WIDTH == 3


# --------------------------------------------------------------------------- the rule


def test_prefix_from_the_nearest_record_above():
    above = [("COM-001", R), ("PRJ-004", R), ("TEC-013", R)]
    used = ["COM-001", "PRJ-004", "TEC-013"]
    assert new_record_id(R, above, used) == "TEC-014"
    assert new_record_id(R, above[:2], used) == "PRJ-005"
    assert new_record_id("requirement", above[:1], used) == "COM-002"


def test_prefix_from_the_nearest_record_of_the_same_kind():
    above = [("ASM-001", A), ("PRJ-004", R), ("TEC-013", R)]
    used = ["ASM-001", "ASM-002", "PRJ-004", "TEC-013"]
    assert new_record_id(A, above, used) == "ASM-003"
    assert new_record_id(R, [("PRJ-004", R), ("RISK-07", A)], ["PRJ-004", "RISK-07"]) == "PRJ-005"
    assert new_record_id(A, [("PRJ-004", R), ("RISK-07", A)], ["PRJ-004", "RISK-07"]) == "RISK-08"


def test_fallback_prefixes():
    assert new_record_id(R, [], []) == "REQ-001"
    assert new_record_id(A, [], []) == "ASM-001"
    # Records of the other kind above do not give a prefix.
    assert new_record_id(A, [("TEC-013", R)], ["TEC-013"]) == "ASM-001"
    assert new_record_id(R, [("ASM-004", A)], ["ASM-004"]) == "REQ-001"


def test_fallback_counts_ids_used_with_the_default_prefix():
    # REQ-007 exists below the insertion point: REQ-001 is not reused.
    assert new_record_id(R, [], ["REQ-007", "TEC-001"]) == "REQ-008"
    assert new_record_id(A, [], ["ASM-001", "ASM-002"]) == "ASM-003"


def test_records_without_a_trailing_number_are_passed_over():
    above = [("TEC-013", R), ("SAFETY", R), ("2024", R)]
    assert new_record_id(R, above, ["TEC-013", "SAFETY", "2024"]) == "TEC-014"
    assert new_record_id(R, [("SAFETY", R)], ["SAFETY"]) == "REQ-001"


def test_retired_ids_are_counted():
    assert new_record_id(R, [("TEC-013", R)], ["TEC-013", "TEC-040"]) == "TEC-041"
    # PRJ-010 deleted and retired: the next PRJ is still PRJ-011.
    assert new_record_id(R, [("PRJ-005", R)], ["PRJ-004", "PRJ-005", "PRJ-010"]) == "PRJ-011"


def test_highest_number_not_the_nearest():
    used = ["TEC-001", "TEC-032", "TEC-002"]
    assert new_record_id(R, [("TEC-001", R)], used) == "TEC-033"


def test_number_width_is_kept():
    assert new_record_id(R, [("TEC-013", R)], ["TEC-013", "TEC-032"]) == "TEC-033"
    assert new_record_id(R, [("R7", R)], ["R7"]) == "R8"
    assert new_record_id(R, [("R9", R)], ["R9"]) == "R10"
    assert new_record_id(R, [("REQ-0099", R)], ["REQ-0099"]) == "REQ-0100"
    assert new_record_id(R, [("TEC-999", R)], ["TEC-999"]) == "TEC-1000"
    # The same highest number written with two widths: the wider is kept.
    assert new_record_id(R, [("X-7", R)], ["X-7", "X-007"]) == "X-008"


def test_prefixes_must_match_exactly():
    used = ["TEC-013", "XTEC-050", "TEC-0130", "tec-099", "TEC-13a"]
    # TEC-0130 is TEC- number 130, the highest, written 4 wide; XTEC- and tec- are other
    # prefixes, and TEC-13a has no trailing number.
    assert new_record_id(R, [("TEC-013", R)], used) == "TEC-0131"


def test_unknown_kind_is_refused():
    with pytest.raises(ValueError):
        new_record_id("title", [], [])
    with pytest.raises(ValueError):
        new_record_id(R, [("X-1", "note")], [])


@given(
    st.lists(st.sampled_from(["TEC-", "PRJ-", "ASM-", "REQ-"]), max_size=8),
    st.lists(st.integers(min_value=0, max_value=1200), max_size=8),
    st.sampled_from([R, A]),
)
def test_a_new_id_is_never_one_in_use(prefixes: list[str], numbers: list[int], kind: RecordKind):
    used = [f"{p}{n:03d}" for p, n in zip(prefixes, numbers, strict=False)]
    above = [(rid, R if not rid.startswith("ASM-") else A) for rid in used]
    new = new_record_id(kind, above, used)
    assert new not in used
    parts = split_id(new)
    assert parts is not None and parts.number >= 1


# --------------------------------------------------------------------------- register fixture


def _fixture_order() -> tuple[list[tuple[str, RecordKind]], list[str]]:
    """Records of the register fixture in display order, and every ID ever used."""
    folder = PLANS / "register"
    records = yaml.safe_load((folder / "requirements.yaml").read_text(encoding="utf-8"))
    register = yaml.safe_load((folder / "register.yaml").read_text(encoding="utf-8"))
    kinds = {r["id"]: RecordKind(r.get("kind", "requirement")) for r in records["requirements"]}
    arranged = [row["req"] for row in register["rows"] if "req" in row]
    order = arranged + [rid for rid in kinds if rid not in arranged]
    return [(rid, kinds[rid]) for rid in order], [*kinds, *register["retired_ids"]]


def _below(rid: str) -> list[tuple[str, RecordKind]]:
    order, _ = _fixture_order()
    return order[: [r for r, _ in order].index(rid) + 1]


def test_register_fixture_new_ids():
    order, used = _fixture_order()
    assert new_record_id(R, _below("TEC-013"), used) == "TEC-033"
    assert new_record_id(A, _below("TEC-013"), used) == "ASM-003"
    assert new_record_id(R, _below("PRJ-005"), used) == "PRJ-011"
    assert new_record_id(R, _below("COM-002"), used) == "COM-004"
    assert new_record_id(R, [], used) == "REQ-001"
    assert new_record_id(R, order, used) == "TEC-033"
    # Deleting PRJ-010 moves it to retired_ids: the next PRJ is still PRJ-011.
    assert new_record_id(R, _below("PRJ-005"), [*used, "PRJ-010"]) == "PRJ-011"
