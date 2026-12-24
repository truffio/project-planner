"""A WBS batch through the service's /api/edit (M03, #325)."""

from __future__ import annotations

import shutil
import time
import warnings
from pathlib import Path

import pytest
import yaml

from project_planner.service import create_app

from .helpers import ASSISTANT, folder_texts

with warnings.catch_warnings():
    warnings.simplefilter("ignore")
    from starlette.testclient import TestClient

pytestmark = pytest.mark.unit


def test_add_item_and_add_dependency_in_one_batch_with_a_label(tmp_path: Path) -> None:
    folder = tmp_path / "plan"
    shutil.copytree(ASSISTANT, folder)
    for name, text in folder_texts(folder).items():  # CRLF on every platform (helpers)
        (folder / name).write_bytes((text or "").encode("utf-8"))
    with TestClient(create_app(folder)) as client:
        app = client.app
        service = app.state.service  # type: ignore[attr-defined]
        deadline = time.monotonic() + 30
        while service.current.build_number == 0:
            assert time.monotonic() < deadline, "first build did not finish"
            time.sleep(0.02)
        body = {
            "op": "batch",
            "token": app.state.edit_token,  # type: ignore[attr-defined]
            "ops": [
                {
                    "op": "add_item",
                    "kind": "task",
                    "parent": "G-IT",
                    "name": "Smart heating",
                    "label": "heating",
                    "origin": {"kind": "owner"},
                },
                {"op": "add_dependency", "predecessor": "T-WIFI", "successor": "@heating"},
            ],
        }
        response = client.post("/api/edit", json=body, headers={"Origin": "http://testserver"})
        assert response.status_code == 200, response.text
        answer = response.json()
        assert answer["created"] == [{"index": 0, "label": "heating", "id": "T-001"}]
        [item] = [i for i in answer["items"] if i["id"] == "T-001"]
        assert item["change"] == "added"
        text = (folder / "wbs" / "40-it.yaml").read_bytes().decode("utf-8")
        assert "\r\n  - id: T-001\r\n    name: Smart heating\r\n    after: [T-WIFI]\r\n" in text
        data = yaml.safe_load(text)
        assert data["items"][-1]["after"] == ["T-WIFI"]
        deadline = time.monotonic() + 15
        while True:
            rows = {r["id"]: r for r in service.current.json()["rows"]}
            if "T-001" in rows:
                break
            assert time.monotonic() < deadline, "no snapshot with the new task"
            time.sleep(0.05)
        assert rows["T-001"]["fingerprint"] == item["fingerprint"]


def test_the_first_item_of_a_blank_plan_creates_the_wbs_folder(tmp_path: Path) -> None:
    """#345: a plan made by Create project has no wbs/ folder; the first item makes it."""
    import datetime as dt

    from project_planner.service.projects import NewPlan, create_plan

    folder = create_plan(
        NewPlan(tmp_path / "blank", "Blank", "BLANK", dt.date(2026, 12, 15), False)
    )
    with TestClient(create_app(folder)) as client:
        app = client.app
        service = app.state.service  # type: ignore[attr-defined]
        deadline = time.monotonic() + 30
        while service.current.build_number == 0:
            assert time.monotonic() < deadline, "first build did not finish"
            time.sleep(0.02)
        body = {
            "op": "add_item",
            "token": app.state.edit_token,  # type: ignore[attr-defined]
            "kind": "task",
            "parent": None,
            "name": "Create the team roster",
            "origin": {"kind": "owner"},
        }
        response = client.post("/api/edit", json=body, headers={"Origin": "http://testserver"})
        assert response.status_code == 200, response.text
        [written] = list((folder / "wbs").glob("*.yaml"))
        assert (
            yaml.safe_load(written.read_text(encoding="utf-8"))["name"] == "Create the team roster"
        )
        assert not [p for p in (folder / "wbs").iterdir() if p.suffix == ".tmp"]
