"""The File menu: open and create projects, the recent list, the start screen without a project,
and the ``project`` event that makes every open page reload (``contract/events.md``)."""

from __future__ import annotations

import json
import os
import shutil
import sys
import sysconfig
import warnings
from datetime import date
from pathlib import Path
from typing import Any

import httpx
import pytest

from project_planner.service import create_app, projects
from project_planner.service.projects import (
    NewPlan,
    PlanCreationError,
    RecentProjects,
    create_plan,
    project_id_from_name,
)

with warnings.catch_warnings():  # starlette 1.x suggests httpx2; httpx works the same here
    warnings.simplefilter("ignore")
    from starlette.testclient import TestClient

from .conftest import ContentBuilder, SSEClient, write

ORIGIN = "http://testserver"  # the TestClient's served address


def make_plan(folder: Path, name: str) -> Path:
    write(folder / "plan.yaml", f'format: "0.2"\nproject:\n  id: P\n  name: {name}\n')
    return folder


def post(client: TestClient, path: str, body: dict[str, Any], token: str | None = None) -> Any:
    sent = {"token": token if token is not None else client.app.state.edit_token, **body}  # type: ignore[attr-defined]
    return client.post(path, content=json.dumps(sent).encode(), headers={"Origin": ORIGIN})


# --- the command an assistant starts (#402) ---------------------------------------------------

PROGRAM = "planner.exe" if os.name == "nt" else "planner"


def program_in(folder: Path) -> Path:
    write(folder / PROGRAM, "")
    (folder / PROGRAM).chmod(0o755)
    return folder / PROGRAM


@pytest.fixture
def venv_scripts(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """The service runs in a virtual environment, as after ``planner.bat``."""
    scripts = tmp_path / "my checkout" / ".venv" / "Scripts"
    program_in(scripts)
    monkeypatch.setattr(sys, "prefix", str(scripts.parent))
    monkeypatch.setattr(sysconfig, "get_path", lambda name: str(scripts))
    monkeypatch.setenv("PATH", str(tmp_path / "nothing"))
    return scripts


def test_the_word_planner_is_offered_when_it_is_on_the_path(
    tmp_path: Path, venv_scripts: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    program_in(tmp_path / "bin")
    monkeypatch.setenv("PATH", str(tmp_path / "bin"))
    assert projects.mcp_command() == "planner mcp"


def test_the_full_path_is_offered_when_planner_is_not_on_the_path(
    tmp_path: Path, venv_scripts: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    quote = '"' if os.name == "nt" else "'"
    expected = f"{quote}{venv_scripts / PROGRAM}{quote} mcp"
    assert projects.mcp_command() == expected
    # Not found either: the program in the current folder, or in the active environment only.
    program_in(tmp_path / "here")
    monkeypatch.chdir(tmp_path / "here")
    monkeypatch.setenv("PATH", os.pathsep.join(["", ".", str(venv_scripts)]))
    assert projects.mcp_command() == expected
    # A new project's instructions and the Work with AI page give the same command.
    folder = create_plan(NewPlan(tmp_path / "Shed", "Shed", "SHED", date(2027, 5, 3), git=False))
    agents = (folder / "AGENTS.md").read_text(encoding="utf-8")
    assert f"`claude mcp add planner -- {expected}`" in agents
    with TestClient(app_for(folder, tmp_path)) as client:
        assert client.get("/api/workspace").json()["mcp_command"] == expected


def test_python_is_offered_when_the_planner_program_is_missing(venv_scripts: Path) -> None:
    (venv_scripts / PROGRAM).unlink()
    assert projects.planner_program() == [sys.executable, "-m", "project_planner"]


# --- creating a plan ------------------------------------------------------------------------


def test_a_new_plan_checks_clean_and_carries_the_agent_instructions(tmp_path: Path) -> None:
    from project_planner.planfiles import check_folder  # what `planner check` runs

    folder = create_plan(
        NewPlan(tmp_path / "Shed", "Garden shed", "SHED", date(2027, 5, 3), git=False)
    )
    assert folder == (tmp_path / "Shed").resolve()
    assert (folder / "plan.yaml").read_text(encoding="utf-8") == (
        'format: "0.2"\n\nproject:\n  id: SHED\n  name: "Garden shed"\n  start: 2027-05-03\n'
    )
    agents = (folder / "AGENTS.md").read_text(encoding="utf-8")
    assert '"Garden shed"' in agents and "planner check ." in agents
    assert f"`claude mcp add planner -- {projects.mcp_command()}`" in agents
    assert (folder / "CLAUDE.md").read_text(encoding="utf-8") == "@AGENTS.md\n"
    assert not (folder / ".git").exists()
    assert list(check_folder(folder)) == []  # "No problems found."


@pytest.mark.skipif(shutil.which("git") is None, reason="needs git")
def test_a_new_plan_can_start_a_git_repository(tmp_path: Path) -> None:
    folder = create_plan(NewPlan(tmp_path / "p", "P", "P", date(2027, 1, 4), git=True))
    assert (folder / ".git").is_dir()


def test_a_name_with_quotes_stays_valid_yaml(tmp_path: Path) -> None:
    import yaml

    folder = create_plan(
        NewPlan(tmp_path / "q", 'Rob\'s "big" shed: phase 1', "Q", date(2027, 1, 4), git=False)
    )
    data = yaml.safe_load((folder / "plan.yaml").read_text(encoding="utf-8"))
    assert data["project"]["name"] == 'Rob\'s "big" shed: phase 1'


@pytest.mark.parametrize(
    ("setup", "name", "project_id", "message"),
    [
        ("non-empty", "P", "P", "is not empty"),
        ("no-parent", "P", "P", "does not exist"),
        ("empty-dir", "", "P", "name"),
        ("empty-dir", "P", "bad id", "project ID"),
        ("relative", "P", "P", "full path"),
    ],
)
def test_a_plan_is_never_written_where_it_should_not_be(
    tmp_path: Path, setup: str, name: str, project_id: str, message: str
) -> None:
    folder = tmp_path / "target"
    if setup == "non-empty":
        write(folder / "notes.txt", "keep me")
    elif setup == "no-parent":
        folder = tmp_path / "missing" / "target"
    elif setup == "empty-dir":
        folder.mkdir()
    else:
        folder = Path("relative-folder")
    with pytest.raises(PlanCreationError, match=message):
        create_plan(NewPlan(folder, name, project_id, date(2027, 1, 4), git=False))
    if setup == "non-empty":
        assert sorted(p.name for p in folder.iterdir()) == ["notes.txt"]
    if setup == "empty-dir":
        assert list(folder.iterdir()) == []


def test_an_existing_empty_folder_is_used(tmp_path: Path) -> None:
    (tmp_path / "empty").mkdir()
    folder = create_plan(NewPlan(tmp_path / "empty", "P", "P", date(2027, 1, 4), git=False))
    assert (folder / "plan.yaml").is_file()


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("House renovation", "HOUSE-RENO"),
        ("Shed", "SHED"),
        ("Garden shed", "GARDEN-SHED"),
        ("Extraordinarily", "EXTRAORDIN"),
        ("2027 budget", "P2027-BUDGET"),
        ("   ", "PLAN"),
        ("Café extension", "CAF-EXTE"),
    ],
)
def test_project_ids_are_proposed_from_the_name(name: str, expected: str) -> None:
    assert project_id_from_name(name) == expected


# --- recent projects ------------------------------------------------------------------------


def test_recent_projects_newest_first_without_duplicates_or_missing(tmp_path: Path) -> None:
    recent = RecentProjects(tmp_path / "config")
    a = make_plan(tmp_path / "a", "A")
    b = make_plan(tmp_path / "b", "B")
    gone = make_plan(tmp_path / "gone", "Gone")
    for folder, name in [(a, "A"), (gone, "Gone"), (b, "B"), (a, "A again")]:
        recent.add(folder, name)
    shutil.rmtree(gone)
    assert recent.list() == [
        {"folder": str(a), "name": "A again"},
        {"folder": str(b), "name": "B"},
    ]


def test_recent_projects_keep_ten(tmp_path: Path) -> None:
    recent = RecentProjects(tmp_path / "config")
    for i in range(12):
        recent.add(make_plan(tmp_path / f"p{i}", f"P{i}"), f"P{i}")
    names = [i["name"] for i in recent.list()]
    assert names == [f"P{i}" for i in range(11, 1, -1)]


def test_a_broken_recent_file_is_an_empty_list(tmp_path: Path) -> None:
    write(tmp_path / "config" / "recent.json", "{not json")
    assert RecentProjects(tmp_path / "config").list() == []


# --- the service ------------------------------------------------------------------------------


def app_for(folder: Path | None, tmp_path: Path, picker: Any = None) -> Any:
    return create_app(
        folder,
        ContentBuilder(),
        recent=RecentProjects(tmp_path / "config"),
        picker=picker or (lambda initial, title: None),
    )


def test_without_a_project_the_service_serves_the_start_screen(tmp_path: Path) -> None:
    with TestClient(app_for(None, tmp_path)) as client:
        snap = client.get("/api/snapshot")
        assert snap.status_code == 404
        assert snap.json()["problem"]["code"] == "NO_PROJECT"
        info = client.get("/api/workspace").json()
        assert info["folder"] is None
        assert info["recent"] == []
        assert isinstance(info["git"], bool) and isinstance(info["picker"], bool)
        edit = post(client, "/api/edit", {"op": "add_row"})
        assert edit.status_code == 400
        assert edit.json()["problem"]["code"] == "NO_PROJECT"


def test_opening_a_project_switches_the_service_and_remembers_it(tmp_path: Path) -> None:
    first = make_plan(tmp_path / "first", "First")
    second = make_plan(tmp_path / "second", "Second")
    app = app_for(first, tmp_path)
    with TestClient(app) as client:
        assert client.get("/api/workspace").json()["folder"] == str(first.resolve())
        answer = post(client, "/api/project/open", {"folder": str(second)})
        assert answer.status_code == 200, answer.text
        assert answer.json() == {"ok": True, "folder": str(second.resolve())}
        assert app.state.service.folder == second.resolve()
        info = client.get("/api/workspace").json()
        assert info["folder"] == str(second.resolve())
        assert [r["name"] for r in info["recent"]] == ["Second", "First"]
        assert info["suggested_parent"] == str(tmp_path.resolve())


@pytest.mark.parametrize(
    ("folder", "code"),
    [("missing", "NOT_A_FOLDER"), ("not-a-plan", "NO_PLAN"), ("", "NOT_A_FOLDER")],
)
def test_opening_a_folder_without_a_plan_is_refused(tmp_path: Path, folder: str, code: str) -> None:
    (tmp_path / "not-a-plan").mkdir()
    path = str(tmp_path / folder) if folder else ""
    app = app_for(None, tmp_path)
    with TestClient(app) as client:
        answer = post(client, "/api/project/open", {"folder": path})
        assert answer.status_code == 400
        assert answer.json()["problem"]["code"] == code
        assert app.state.service is None


def test_creating_a_project_writes_it_and_opens_it(tmp_path: Path) -> None:
    app = app_for(None, tmp_path)
    target = tmp_path / "New plan"
    with TestClient(app) as client:
        answer = post(
            client,
            "/api/project/new",
            {"folder": str(target), "name": "New plan", "start": "2027-02-01", "git": False},
        )
        assert answer.status_code == 200, answer.text
        assert app.state.service.folder == target.resolve()
        text = (target / "plan.yaml").read_text(encoding="utf-8")
        assert "id: NEW-PLAN" in text and "start: 2027-02-01" in text
        refused = post(
            client,
            "/api/project/new",
            {"folder": str(target), "name": "Again", "start": "2027-02-01", "git": False},
        )
        assert refused.status_code == 400
        assert refused.json()["problem"]["code"] == "CANNOT_CREATE"
        bad_date = post(
            client,
            "/api/project/new",
            {"folder": str(tmp_path / "x"), "name": "X", "start": "soon", "git": False},
        )
        assert bad_date.json()["problem"]["code"] == "CANNOT_CREATE"
        assert not (tmp_path / "x").exists()


def test_the_folder_dialog_answer_is_passed_on(tmp_path: Path) -> None:
    asked: list[tuple[str | None, str]] = []

    def picker(initial: str | None, title: str) -> str | None:
        asked.append((initial, title))
        return "C:\\Plans\\House"

    with TestClient(app_for(None, tmp_path, picker)) as client:
        answer = post(client, "/api/project/pick", {"initial": "C:\\Plans", "title": "Open"})
        assert answer.json() == {"folder": "C:\\Plans\\House"}
    assert asked == [("C:\\Plans", "Open")]


@pytest.mark.parametrize("path", ["/api/project/open", "/api/project/new", "/api/project/pick"])
def test_the_project_routes_need_the_viewer_page(tmp_path: Path, path: str) -> None:
    other = make_plan(tmp_path / "other", "Other")
    app = app_for(None, tmp_path, lambda initial, title: pytest.fail("no dialog"))
    with TestClient(app) as client:
        body = {"folder": str(other), "name": "X", "start": "2027-01-04"}
        assert post(client, path, body, token="wrong").status_code == 403
        sent = json.dumps({"token": app.state.edit_token, **body}).encode()
        foreign = client.post(path, content=sent, headers={"Origin": "http://evil.example"})
        assert foreign.status_code == 403
        assert client.get(path).status_code == 405
        assert app.state.service is None


def test_open_pages_are_told_to_reload_when_another_project_opens(
    tmp_path: Path, live_server: Any
) -> None:
    first = make_plan(tmp_path / "first", "First")
    second = make_plan(tmp_path / "second", "Second")
    live = live_server(app_for(first, tmp_path))
    sse = SSEClient(live.url + "/api/events")
    idle_app = app_for(None, tmp_path)
    idle = live_server(idle_app)
    idle_sse = SSEClient(idle.url + "/api/events")
    try:
        sse.next("ready")
        with httpx.Client() as client:
            for server, folder in [(live, second), (idle, first)]:
                token = server.server.config.app.state.edit_token
                answer = client.post(
                    server.url + "/api/project/open",
                    content=json.dumps({"token": token, "folder": str(folder)}).encode(),
                    headers={"Origin": server.url},
                )
                assert answer.status_code == 200, answer.text
        assert sse.next("project")["data"] == {
            "folder": str(second.resolve()),
            "by": "owner-viewer",
        }
        assert idle_sse.next("project")["data"] == {
            "folder": str(first.resolve()),
            "by": "owner-viewer",
        }
        assert sse.closed.wait(5) and idle_sse.closed.wait(5)
        # A page that reloads follows the new project.
        again = SSEClient(live.url + "/api/events")
        try:
            assert again.next("ready")["data"]["state"]
        finally:
            again.close()
    finally:
        sse.close()
        idle_sse.close()
        live.stop()
        idle.stop()


def test_no_home_folder_leaves_the_recent_list_empty_and_still_serves(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # A bare environment (the packaged wheel's test starts `planner view` like this): no home
    # folder, no settings folder. The service must still start and answer; nothing is remembered.
    def no_home() -> Path:
        raise RuntimeError("Could not determine home directory.")

    for var in ("PLANNER_CONFIG_DIR", "APPDATA", "XDG_CONFIG_HOME"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setattr(Path, "home", staticmethod(no_home))
    recent = RecentProjects()
    assert recent.path is None
    recent.add(tmp_path, "X")
    assert recent.list() == []
    monkeypatch.chdir(tmp_path)
    app = create_app(None, ContentBuilder(), picker=lambda initial, title: None)
    with TestClient(app) as client:
        info = client.get("/api/workspace").json()
    assert info["recent"] == []
    assert info["suggested_parent"] == str(tmp_path)


def test_a_project_opened_by_the_assistant_says_so_in_the_event(
    tmp_path: Path, live_server: Any
) -> None:
    """The plans tool opens another plan: the project event carries by: assistant (M12)."""
    import anyio
    from mcp import Client
    from mcp.client.streamable_http import streamable_http_client
    from mcp.shared._httpx_utils import create_mcp_http_client

    first = make_plan(tmp_path / "first", "First")
    second = make_plan(tmp_path / "second", "Second")
    app = app_for(first, tmp_path)
    live = live_server(app)
    sse = SSEClient(live.url + "/api/events")

    async def open_second() -> dict[str, Any]:
        headers = {"Authorization": f"Bearer {app.state.mcp_token}"}
        async with (
            create_mcp_http_client(headers=headers) as http,
            Client(streamable_http_client(live.url + "/mcp", http_client=http), mode="legacy") as c,
        ):
            result = await c.call_tool("plans", {"action": "open", "folder": str(second)})
            answer: dict[str, Any] = result.structured_content
            return answer

    try:
        sse.next("ready")
        assert anyio.run(open_second)["ok"] is True
        assert sse.next("project")["data"] == {"folder": str(second.resolve()), "by": "assistant"}
    finally:
        sse.close()
        live.stop()
