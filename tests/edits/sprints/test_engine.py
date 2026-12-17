"""The sprint operations in the batch engine, the snapshot and the service (M05, #327)."""

from __future__ import annotations

import shutil
import time
import warnings
from pathlib import Path
from typing import Any

import pytest

from project_planner.edits import PlanFiles, apply_change
from project_planner.edits.sprints import fingerprints
from project_planner.service import create_app
from project_planner.snapshot.build import build_snapshot

from ..conftest import PLANS
from .conftest import TODAY, fixture_texts, folder_of

with warnings.catch_warnings():
    warnings.simplefilter("ignore")
    from starlette.testclient import TestClient

pytestmark = pytest.mark.unit


def sent_prints(folder: Path) -> dict[str, str]:
    """Every fingerprint of a series, a track or a backlog item the snapshot sends."""
    snap = build_snapshot(folder)
    out = {
        r["id"]: r["fingerprint"]
        for r in snap["rows"]
        if r["kind"] in ("sprint_series", "track") and "fingerprint" in r
    }
    out.update(
        {b["id"]: b["fingerprint"] for b in snap["sprints"]["backlog"] if "fingerprint" in b}
    )
    return out


@pytest.mark.parametrize("name", ["sprints", "assistant"])
def test_the_snapshots_fingerprints_are_the_ones_checked(name: str, tmp_path: Path) -> None:
    texts = fixture_texts(name)
    sent = sent_prints(folder_of(texts, tmp_path))
    ours = fingerprints(texts)
    assert sent
    assert {k: ours.get(k) for k in sent} == sent


def test_a_snapshot_fingerprint_is_accepted_by_every_kind(tmp_path: Path) -> None:
    texts = fixture_texts("sprints")
    sent = sent_prints(folder_of(texts, tmp_path))
    for request in (
        {"op": "set_series", "id": "DEV", "field": "name", "value": "Dev"},
        {"op": "set_track", "id": "A", "name": "Portal"},
        {"op": "set_backlog_item", "id": "SF-A02", "field": "estimate", "value": "9pd"},
        {"op": "set_backlog_item", "id": "F-ACCOUNT", "field": "name", "value": "Accounts 2"},
        {"op": "set_backlog_item", "id": "E-PORTAL", "field": "name", "value": "Portal 2"},
    ):
        result = apply_change(
            PlanFiles(texts), {**request, "fingerprint": sent[request["id"]]}, today=TODAY
        )
        assert result.status == 200, (request, result.answer)
    stale = apply_change(
        PlanFiles(texts), {"op": "set_track", "id": "A", "name": "x", "fingerprint": "0" * 12}
    )
    assert stale.status == 409


def test_the_answer_gives_the_fingerprint_the_snapshot_sends_next(tmp_path: Path) -> None:
    texts = fixture_texts("sprints")
    folder = folder_of(texts, tmp_path)
    before = sent_prints(folder)
    result = apply_change(
        PlanFiles(texts),
        {
            "op": "set_series",
            "id": "DEV",
            "field": "name",
            "value": "Dev",
            "fingerprint": before["DEV"],
        },
        today=TODAY,
    )
    assert result.status == 200
    for name, text in result.writes:
        assert text is not None
        (folder / name).write_bytes(text.encode("utf-8"))
    after = sent_prints(folder)
    [item] = [i for i in result.answer["items"] if i["id"] == "DEV"]
    assert item["fingerprint"] == after["DEV"] != before["DEV"]
    assert after["A"] == before["A"]  # a child's fingerprint does not change with its parent's


def test_a_batch_with_labels_and_a_fingerprint_read_before_it() -> None:
    texts = fixture_texts("sprints")
    before = fingerprints(texts)["DEV"]
    result = apply_change(
        PlanFiles(texts),
        {
            "op": "batch",
            "ops": [
                {
                    "op": "add_track",
                    "series": "DEV",
                    "name": "Third",
                    "label": "c",
                    "fingerprint": before,
                },
                {"op": "set_track", "id": "@c", "name": "Third team"},
                {"op": "add_backlog_item", "name": "Reports", "label": "e"},
                {
                    "op": "add_backlog_item",
                    "parent": "@e",
                    "name": "CSV",
                    "label": "f",
                    "track": "@c",
                },
                {
                    "op": "set_series",
                    "id": "DEV",
                    "field": "name",
                    "value": "Dev",
                    "fingerprint": before,
                },
                {"op": "place_item", "item": "@f", "sprint": "C1"},
            ],
        },
        today=TODAY,
    )
    assert result.status == 200, result.answer
    assert [c["id"] for c in result.answer["created"]] == ["C", "E-001", "F-001"]
    assert "C1: [F-001]" in (result.files.text("sprints.yaml") or "")
    assert "track: C" in (result.files.text("backlog.yaml") or "")


def test_a_batch_that_fails_writes_nothing() -> None:
    texts = fixture_texts("sprints")
    result = apply_change(
        PlanFiles(texts),
        {
            "op": "batch",
            "ops": [
                {"op": "add_track", "series": "DEV", "name": "Third"},
                {"op": "place_item", "item": "SF-A01", "sprint": "Q9"},
            ],
        },
        today=TODAY,
    )
    assert result.status == 400 and result.answer["problem"]["index"] == 1
    assert result.writes == ()


def test_two_step_deletion_by_the_engine_and_the_other_references_go() -> None:
    texts = fixture_texts("sprints")
    first = apply_change(PlanFiles(texts), {"op": "remove_series", "id": "DEV"}, today=TODAY)
    assert first.status == 400 and first.answer["problem"]["code"] == "NEEDS_CONFIRMATION"
    assert {"T-INTEGRATION", "SF-A01"} <= {d["id"] for d in first.answer["problem"]["dependents"]}
    done = apply_change(
        PlanFiles(texts), {"op": "remove_series", "id": "DEV", "confirmed": True}, today=TODAY
    )
    assert done.status == 200, done.answer
    assert "after: [DEV]" not in (done.files.text("wbs/30-release.yaml") or "")
    assert "retired_ids: [DEV, A, B]" in (done.files.text("plan.yaml") or "")
    deleted = {i["id"] for i in done.answer["items"] if i["change"] == "deleted"}
    assert {"DEV", "A", "B"} <= deleted
    again = apply_change(done.files, {"op": "delete_backlog_item", "id": "SF-A01"}, today=TODAY)
    assert again.status == 200  # nothing is placed any more


def test_a_sprint_edit_through_the_service(tmp_path: Path) -> None:
    folder = tmp_path / "plan"
    shutil.copytree(PLANS / "sprints", folder)
    with TestClient(create_app(folder)) as client:
        app: Any = client.app
        service = app.state.service
        deadline = time.monotonic() + 30
        while service.current.build_number == 0:
            assert time.monotonic() < deadline, "first build did not finish"
            time.sleep(0.02)
        snapshot = service.current.json()
        series = next(r for r in snapshot["rows"] if r["id"] == "DEV")
        body = {
            "op": "batch",
            "token": app.state.edit_token,
            "ops": [
                {
                    "op": "place_item",
                    "item": "SF-A09",
                    "sprint": "A5",
                    "fingerprint": series["fingerprint"],
                },
                {
                    "op": "add_backlog_item",
                    "name": "Extras",
                    "label": "x",
                    "origin": {"kind": "owner"},
                },
            ],
        }
        response = client.post("/api/edit", json=body, headers={"Origin": "http://testserver"})
        assert response.status_code == 200, response.text
        assert response.json()["created"] == [{"index": 1, "label": "x", "id": "E-001"}]
        assert "A5: [SF-A09]" in (folder / "sprints.yaml").read_bytes().decode("utf-8")
        assert "id: E-001" in (folder / "backlog.yaml").read_bytes().decode("utf-8")
        stale = client.post(
            "/api/edit",
            json={
                "op": "set_series",
                "token": app.state.edit_token,
                "id": "DEV",
                "field": "name",
                "value": "x",
                "fingerprint": series["fingerprint"],
            },
            headers={"Origin": "http://testserver"},
        )
        assert stale.status_code == 409, stale.text


def test_over_capacity_placement_is_accepted_and_the_snapshot_flags_it(tmp_path: Path) -> None:
    texts = fixture_texts("assistant")

    def sprint(files: dict[str, str | None], where: Path) -> dict[str, Any]:
        series = build_snapshot(folder_of(files, where))["sprints"]["series"][0]
        return next(s for s in series["sprints"] if s["id"] == "C1")

    assert sprint(texts, tmp_path / "a")["state"] == "room"
    files = PlanFiles(texts)
    for item in ("F-SHELVES", "F-SKIRTING"):  # 3 + 2 + 2 days into 4.8 days of capacity
        result = apply_change(
            files, {"op": "place_item", "item": item, "sprint": "C1"}, today=TODAY
        )
        assert result.status == 200, result.answer
        files = result.files
    over = sprint(dict(files.texts), tmp_path / "b")
    assert over["state"] == "over" and float(over["room"]) < 0
