"""View > Industry standards (#363): Import standard posts a standard file's text, which is added as
one edit of the viewer; Save standard gives the file of one standard back to the page."""

from __future__ import annotations

import json
import warnings
from pathlib import Path
from typing import Any

import pytest
import yaml

from project_planner.service import create_app
from project_planner.service.projects import RecentProjects

with warnings.catch_warnings():  # starlette 1.x suggests httpx2; httpx works the same here
    warnings.simplefilter("ignore")
    from starlette.testclient import TestClient

from .conftest import ContentBuilder, write

ORIGIN = "http://testserver"
STANDARD = """\
rows:
  - {title: Coaches}
  - {req: A, indent: 1}
requirements:
  - id: A
    statement: Every coach holds a first-aid certificate.
"""


def make_plan(folder: Path) -> Path:
    write(folder / "plan.yaml", 'format: "0.2"\nproject:\n  id: P\n  name: Season\n')
    write(folder / "requirements.yaml", "requirements:\n  - id: REQ-001\n    statement: Fence.\n")
    return folder


def app_for(folder: Path, tmp_path: Path) -> Any:
    return create_app(folder, ContentBuilder(), recent=RecentProjects(tmp_path / "config"))


def post(client: TestClient, path: str, body: dict[str, Any], token: str | None = None) -> Any:
    sent = {"token": token if token is not None else client.app.state.edit_token, **body}  # type: ignore[attr-defined]
    return client.post(path, content=json.dumps(sent).encode(), headers={"Origin": ORIGIN})


def test_a_standard_is_imported_and_saved_back(tmp_path: Path) -> None:
    folder = make_plan(tmp_path / "plan")
    with TestClient(app_for(folder, tmp_path)) as client:
        answer = post(client, "/api/standards/import", {"name": "Regulation", "text": STANDARD})
        assert answer.status_code == 200, answer.text
        assert answer.json()["ok"] is True
        register = yaml.safe_load((folder / "register.yaml").read_text(encoding="utf-8"))
        assert register["std_rows"][0] == {"title": "Regulation"}
        assert register["std_rows"][2]["req"] == "STD-001"
        records = yaml.safe_load((folder / "requirements.yaml").read_text(encoding="utf-8"))
        assert [r["id"] for r in records["requirements"]] == ["REQ-001", "STD-001"]

        saved = post(client, "/api/standards/export", {"name": "Regulation"})
        assert saved.status_code == 200, saved.text
        body = saved.json()
        assert body["file_name"] == "Regulation.yaml"
        data = yaml.safe_load(body["text"])
        assert [r["id"] for r in data["requirements"]] == ["STD-001"]
        assert data["rows"][0] == {"title": "Coaches"}


def test_a_file_that_is_not_a_standard_writes_nothing(tmp_path: Path) -> None:
    folder = make_plan(tmp_path / "plan")
    before = (folder / "requirements.yaml").read_text(encoding="utf-8")
    with TestClient(app_for(folder, tmp_path)) as client:
        answer = post(client, "/api/standards/import", {"name": "X", "text": "- a\n"})
        assert answer.status_code == 400
        assert answer.json()["problem"]["code"] == "INVALID_VALUE"
        assert "requirements list" in answer.json()["problem"]["message"]
        missing = post(client, "/api/standards/export", {"name": "Nothing"})
        assert missing.status_code == 400
        assert missing.json()["problem"]["code"] == "NOT_FOUND"
    assert (folder / "requirements.yaml").read_text(encoding="utf-8") == before
    assert not (folder / "register.yaml").exists()


@pytest.mark.parametrize("path", ["/api/standards/import", "/api/standards/export"])
def test_the_standard_routes_need_the_viewer_page(tmp_path: Path, path: str) -> None:
    folder = make_plan(tmp_path / "plan")
    app = app_for(folder, tmp_path)
    with TestClient(app) as client:
        body = {"name": "Regulation", "text": STANDARD}
        assert post(client, path, body, token="wrong").status_code == 403
        sent = json.dumps({"token": app.state.edit_token, **body}).encode()
        foreign = client.post(path, content=sent, headers={"Origin": "http://evil.example"})
        assert foreign.status_code == 403
        assert client.get(path).status_code == 405
    assert not (folder / "register.yaml").exists()
