"""``POST /api/edit`` of the service, end to end (R12, #220): TO #187, #191, #192, #193, #194.

The service app (:func:`project_planner.service.create_app`) runs on a temporary copy of the
``register`` fixture, driven by Starlette's ``TestClient``: the token is read from
``app.state.edit_token`` (and, once, from the page's meta tag) and every request carries
``Origin: http://testserver``. What the viewer shows (messages, *Saving…*, *Copy*) is Playwright's
(R14); here the answers, the files and the next snapshot are checked.
"""

from __future__ import annotations

import contextlib
import hashlib
import os
import re
import stat
import threading
import time
import warnings
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import httpx
import pytest

from project_planner.service import create_app
from project_planner.service.editing import LOCK_TIMEOUT_ENV

from .helpers import build, changed_lines, check, copy_fixture, git, init_repo

with warnings.catch_warnings():  # starlette suggests another HTTP client; httpx works the same
    warnings.simplefilter("ignore")
    from starlette.testclient import TestClient

ORIGIN = "http://testserver"  # the TestClient's served address
REQ = "requirements.yaml"
REG = "register.yaml"

windows_only = pytest.mark.skipif(
    os.name != "nt", reason="exclusive file locks and the read-only attribute are Windows features"
)


def sha(folder: Path, name: str) -> str:
    return hashlib.sha256((folder / name).read_bytes()).hexdigest()


class Running:
    """A service on a plan folder with the requests the viewer would send."""

    def __init__(self, client: TestClient, folder: Path) -> None:
        self.client = client
        self.folder = folder
        self.app: Any = client.app
        self.token: str = self.app.state.edit_token

    def snapshot(self) -> dict[str, Any]:
        response = self.client.get("/api/snapshot")
        assert response.status_code == 200
        data: dict[str, Any] = response.json()
        return data

    def record(self, rid: str) -> dict[str, Any]:
        return next(r for r in self.snapshot()["requirements"]["records"] if r["id"] == rid)

    def post(self, body: dict[str, Any], *, origin: str | None = ORIGIN) -> httpx.Response:
        headers = {"Origin": origin} if origin is not None else {}
        return self.client.post("/api/edit", json={"token": self.token, **body}, headers=headers)

    def wait_for(self, what: str, predicate: Callable[[dict[str, Any]], bool]) -> dict[str, Any]:
        """The snapshot, once the watcher has rebuilt it and ``predicate`` holds."""
        deadline = time.monotonic() + 20
        while True:
            snap = self.snapshot()
            if predicate(snap):
                return snap
            assert time.monotonic() < deadline, f"the snapshot never showed: {what}"
            time.sleep(0.1)


@pytest.fixture
def serve() -> Iterator[Callable[..., Running]]:
    with contextlib.ExitStack() as stack:

        def start(folder: Path, **kwargs: Any) -> Running:
            client = stack.enter_context(TestClient(create_app(folder, **kwargs)))
            running = Running(client, folder)
            deadline = time.monotonic() + 30
            while running.app.state.service.current.build_number == 0:
                assert time.monotonic() < deadline, "the first build did not finish"
                time.sleep(0.02)
            return running

        yield start


def replace_in(path: Path, old: str, new: str) -> None:
    """The agent's edit: ``old`` (once in the file) becomes ``new``, the rest byte for byte."""
    data = path.read_bytes()
    assert data.count(old.encode()) == 1, old
    path.write_bytes(data.replace(old.encode(), new.encode()))


def at(folder: Path, **match: Any) -> dict[str, str | int]:
    """``{"index", "fingerprint"}`` of the register row matching ``match``, from a fresh build."""
    for r in build(folder)["register"]["rows"]:
        if all(r.get(k) == v for k, v in match.items()):
            return {"index": r["index"], "fingerprint": r["fingerprint"]}
    raise KeyError(match)


def fp(folder: Path, rid: str) -> str:
    return str(
        next(r for r in build(folder)["requirements"]["records"] if r["id"] == rid)["fingerprint"]
    )


# ------------------------------------------------------------------------------ TO #187


def test_a_requirements_id_cannot_be_changed(tmp_path: Path, serve: Callable[..., Running]) -> None:
    """TO #187 (the API part): `set_field {field: id}` answers 400 and the files are unchanged.
    The token is the one the served page carries. (That the viewer offers no field is
    Playwright's.)"""
    folder = copy_fixture("register", tmp_path)
    svc = serve(folder)
    page = svc.client.get("/").text
    token = re.search(r'<meta name="planner-edit-token" content="([^"]+)"', page)
    assert token and token.group(1) == svc.token  # the viewer reads its token from the page
    before = {name: sha(folder, name) for name in (REQ, REG)}

    response = svc.post(
        {
            "op": "set_field",
            "id": "PRJ-004",
            "fingerprint": svc.record("PRJ-004")["fingerprint"],
            "field": "id",
            "value": "PRJ-999",
        }
    )
    assert response.status_code == 400
    assert response.json()["problem"]["code"] == "FIELD_LOCKED"
    assert {name: sha(folder, name) for name in (REQ, REG)} == before  # the file is unchanged
    assert svc.record("PRJ-004")["id"] == "PRJ-004"
    # Not from another site, and not without the page's token: nothing gets written either.
    assert (
        svc.post(
            {"op": "add_row", "kind": "note", "after": None, "indent": 0, "text": "x"},
            origin="http://evil.example",
        ).status_code
        == 403
    )
    assert {name: sha(folder, name) for name in (REQ, REG)} == before


# ------------------------------------------------------------------------------ TO #191


STEPS = [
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


def _request(step: str, folder: Path) -> dict[str, Any]:
    """The request of ``step`` against the files as they are now."""
    if step == "add_row":
        return {
            "op": "add_row",
            "kind": "title",
            "after": at(folder, kind="note"),
            "indent": 1,
            "text": "Penalties",
        }
    if step == "set_row_text":
        return {"op": "set_row_text", "row": at(folder, text="Schedule"), "text": "Timing"}
    if step == "delete_rows":
        return {"op": "delete_rows", "rows": [at(folder, text="Penalties")]}
    if step == "move_rows":
        return {
            "op": "move_rows",
            "rows": [at(folder, id="COM-003")],
            "after": at(folder, text="Project"),
        }
    if step == "indent_rows":
        return {"op": "indent_rows", "rows": [at(folder, id="TEC-014")], "delta": 1}
    if step == "add_requirement":
        return {
            "op": "add_requirement",
            "kind": "requirement",
            "after": at(folder, id="TEC-013"),
            "indent": 1,
            "statement": "Every study desk shall have a reading lamp.",
        }
    if step == "set_field":
        return {
            "op": "set_field",
            "id": "PRJ-004",
            "fingerprint": fp(folder, "PRJ-004"),
            "field": "status",
            "value": "Draft",
        }
    if step == "delete_requirement":
        return {"op": "delete_requirement", "id": "PRJ-010", "fingerprint": fp(folder, "PRJ-010")}
    if step == "set_tag":
        return {
            "op": "set_tag",
            "row": at(folder, id="COM-001"),
            "column": "origin",
            "value": "Design",
        }
    if step == "add_column":
        return {"op": "add_column", "name": "Phase"}
    if step == "rename_column":
        return {"op": "rename_column", "id": "phase", "name": "Stage"}
    if step == "move_column":
        return {"op": "move_column", "id": "category", "to": 0}
    if step == "remove_column":
        return {"op": "remove_column", "id": "phase"}
    raise AssertionError(step)


#: What each step may change: ``{file: (removed lines, added lines)}``, exactly.
EXPECTED: dict[str, dict[str, tuple[list[str], list[str]]]] = {
    "add_row": {REG: ([], ["  - {title: Penalties, indent: 1}"]), REQ: ([], [])},
    "set_row_text": {
        REG: (["  - {title: Schedule, indent: 1}"], ["  - {title: Timing, indent: 1}"]),
        REQ: ([], []),
    },
    "delete_rows": {REG: (["  - {title: Penalties, indent: 1}"], []), REQ: ([], [])},
    "move_rows": {  # the same line, in another place
        REG: (
            ["  - {req: COM-003, indent: 1, tags: {origin: RFT, category: Commercial}}"],
            ["  - {req: COM-003, indent: 1, tags: {origin: RFT, category: Commercial}}"],
        ),
        REQ: ([], []),
    },
    "indent_rows": {
        REG: (
            ["  - {req: TEC-014, indent: 1, tags: {origin: RFT, category: Technical}}"],
            ["  - {req: TEC-014, indent: 2, tags: {origin: RFT, category: Technical}}"],
        ),
        REQ: ([], []),
    },
    "add_requirement": {
        REQ: (
            [],
            [
                "  - id: TEC-033",
                "    statement: Every study desk shall have a reading lamp.",
                "",  # the blank line that separates records
            ],
        ),
        REG: ([], ["  - {req: TEC-033, indent: 1}"]),
    },
    "set_field": {REQ: (["    status: Approved"], ["    status: Draft"]), REG: ([], [])},
    "delete_requirement": {  # the record's own lines leave requirements.yaml: see the test
        REG: (
            [
                "  - {req: PRJ-010, indent: 1, tags: {origin: RFT, category: Project}}",
                "retired_ids: [PRJ-006, PRJ-007, PRJ-008, PRJ-009]",
            ],
            ["retired_ids: [PRJ-006, PRJ-007, PRJ-008, PRJ-009, PRJ-010]"],
        ),
    },
    "set_tag": {
        REG: (
            ["  - {req: COM-001, indent: 1, tags: {origin: RFT, category: Commercial}}"],
            ["  - {req: COM-001, indent: 1, tags: {origin: Design, category: Commercial}}"],
        ),
        REQ: ([], []),
    },
    "add_column": {REG: ([], ["  - {id: phase, name: Phase}"]), REQ: ([], [])},
    "rename_column": {
        REG: (["  - {id: phase, name: Phase}"], ["  - {id: phase, name: Stage}"]),
        REQ: ([], []),
    },
    "move_column": {  # the same line, in another place
        REG: (["  - {id: origin, name: Origin}"], ["  - {id: origin, name: Origin}"]),
        REQ: ([], []),
    },
    "remove_column": {REG: (["  - {id: phase, name: Stage}"], []), REQ: ([], [])},
}


def _record_lines(text: str, rid: str) -> list[str]:
    """The lines of record ``rid`` in requirements.yaml: from its `- id:` to the next record."""
    lines = text.splitlines()
    start = lines.index(f"  - id: {rid}")
    end = next(
        (
            i
            for i in range(start + 1, len(lines))
            if lines[i].startswith("  - id:") or lines[i].lstrip().startswith("#")
        ),
        len(lines),
    )
    return lines[start:end]


def _comments_and_blanks(text: str) -> list[str]:
    return [ln for ln in text.splitlines() if not ln.strip() or ln.lstrip().startswith("#")]


def test_every_viewer_edit_is_in_the_files_at_once_as_a_small_change(
    tmp_path: Path, serve: Callable[..., Running]
) -> None:
    """TO #191: one of each of the 13 operations through `/api/edit`; after each 200 the file
    already holds the change, `git diff` touches only the lines of the record or row concerned,
    comments and spacing are byte-identical, and `planner check` reports nothing new. (Random
    edit sequences are R05's property tests, `tests/edits`.)"""
    home = tmp_path / "home"
    folder = copy_fixture("register", tmp_path)
    for name in (
        REQ,
        REG,
    ):  # comments and blank lines are kept in both files (the fixture has them)
        text = (folder / name).read_text(encoding="utf-8")
        assert text.count("\n#") >= 1 or text.startswith("#")
        assert "\n\n" in text
    init_repo(folder, home)
    svc = serve(folder)
    assert check(folder) == []

    for step in STEPS:
        request = _request(step, folder)
        before = {name: (folder / name).read_text(encoding="utf-8") for name in (REQ, REG)}
        response = svc.post(request)
        assert response.status_code == 200, f"{step}: {response.text}"
        assert response.json()["ok"] is True
        # The file already holds the change (read at once, no waiting for the watcher).
        after = {name: (folder / name).read_text(encoding="utf-8") for name in (REQ, REG)}
        assert after != before, step
        diff = {name: changed_lines(folder, home, name) for name in (REQ, REG)}
        for name in (REQ, REG):
            removed, added = diff[name]
            # Only the lines concerned changed: never a comment (and, outside the operations
            # that add or delete a whole record, never a blank line).
            for line in removed + added:
                assert not line.lstrip().startswith("#"), (step, name, line)
                if step not in ("add_requirement", "delete_requirement"):
                    assert line.strip(), (step, name)
            if step not in ("add_requirement", "delete_requirement"):
                assert _comments_and_blanks(after[name]) == _comments_and_blanks(before[name])
            else:
                comments = [ln for ln in _comments_and_blanks(after[name]) if ln.strip()]
                assert comments == [ln for ln in _comments_and_blanks(before[name]) if ln.strip()]
        expected = dict(EXPECTED[step])
        if step == "delete_requirement":  # exactly the record's own lines leave requirements.yaml
            expected[REQ] = (_record_lines(before[REQ], "PRJ-010"), [])
        assert set(expected) == {REQ, REG}, step
        for name, (removed, added) in expected.items():
            assert sorted(diff[name][0]) == sorted(removed), (step, name)
            assert sorted(diff[name][1]) == sorted(added), (step, name)
        assert check(folder) == [], step  # no new problem
        # Commit, so that the next operation's diff is its own.
        git(folder, home, "commit", "-q", "-a", "-m", step)
    # The watcher followed all of it: the snapshot shows the last file contents.
    final = build(folder)
    svc.wait_for(
        "the last edit", lambda s: s["register"]["columns"] == final["register"]["columns"]
    )


# ------------------------------------------------------------------------------ TO #192


def test_edits_by_the_owner_and_an_agent_in_the_same_file_are_both_kept(
    tmp_path: Path, serve: Callable[..., Running]
) -> None:
    """TO #192: an agent changes TEC-012, then `set_field` on PRJ-004 with the fingerprint of the
    earlier snapshot answers 200; the file and the next snapshot hold both changes."""
    folder = copy_fixture("register", tmp_path)
    svc = serve(folder)
    earlier = svc.record("PRJ-004")["fingerprint"]  # from the snapshot before the agent's change

    replace_in(
        folder / REQ,
        "statement: The entrance shall be step-free.",
        "statement: The entrance shall be step-free on both streets.",
    )
    mine = "Phase A shall be complete within five weeks of contract award."
    response = svc.post(
        {
            "op": "set_field",
            "id": "PRJ-004",
            "fingerprint": earlier,
            "field": "statement",
            "value": mine,
        }
    )
    assert response.status_code == 200, response.text
    text = (folder / REQ).read_text(encoding="utf-8")
    assert "The entrance shall be step-free on both streets." in text  # the agent's change
    assert mine in text  # the owner's change
    snap = svc.wait_for(
        "both changes",
        lambda s: (
            any(
                r["id"] == "PRJ-004" and r["statement"] == mine
                for r in s["requirements"]["records"]
            )
            and any(
                r["id"] == "TEC-012" and r["statement"].endswith("on both streets.")
                for r in s["requirements"]["records"]
            )
        ),
    )
    assert snap["problems"] == []


# ------------------------------------------------------------------------------ TO #193


def test_an_edit_that_clashes_with_an_agents_change_is_not_lost(
    tmp_path: Path, serve: Callable[..., Running]
) -> None:
    """TO #193: the agent rewrites PRJ-004's statement on disk; the owner then saves their own:
    409 with *yours* and *theirs*, the file and the view hold the agent's text."""
    folder = copy_fixture("register", tmp_path)
    svc = serve(folder)
    opened = svc.record("PRJ-004")  # the viewer has PRJ-004 open for editing
    theirs = "Phase A shall be complete within seven weeks of contract award."
    replace_in(
        folder / REQ,
        "Phase A shall be complete within six weeks of contract award.",
        theirs,
    )
    agent_version = sha(folder, REQ)
    mine = "Phase A shall be complete within four weeks."
    response = svc.post(
        {
            "op": "set_field",
            "id": "PRJ-004",
            "fingerprint": opened["fingerprint"],
            "field": "statement",
            "value": mine,
        }
    )
    assert response.status_code == 409
    conflict = response.json()["conflict"]
    assert conflict["item"] == {"kind": "requirement", "id": "PRJ-004"}  # the viewer names PRJ-004
    assert conflict["yours"] == mine  # shown with Copy
    assert conflict["theirs"] == theirs
    assert sha(folder, REQ) == agent_version  # the file holds the agent's text
    assert mine not in (folder / REQ).read_text(encoding="utf-8")
    snap = svc.wait_for(
        "the agent's text",
        lambda s: any(
            r["id"] == "PRJ-004" and r["statement"] == theirs for r in s["requirements"]["records"]
        ),
    )
    assert all(mine != r["statement"] for r in snap["requirements"]["records"])  # and the view


# ------------------------------------------------------------------------------ TO #194


def _set_status(svc: Running, rid: str, value: str) -> httpx.Response:
    return svc.post(
        {
            "op": "set_field",
            "id": rid,
            "fingerprint": fp(svc.folder, rid),
            "field": "status",
            "value": value,
        }
    )


def _set_tag(svc: Running, rid: str, column: str, value: str) -> httpx.Response:
    return svc.post(
        {"op": "set_tag", "row": at(svc.folder, id=rid), "column": column, "value": value}
    )


@windows_only
def test_saving_works_even_if_a_plan_file_was_read_only(
    tmp_path: Path, serve: Callable[..., Running]
) -> None:
    """TO #194 (read-only): a requirement edit and a register edit both answer 200 and both
    files hold the changes."""
    folder = copy_fixture("register", tmp_path)
    svc = serve(folder)
    for name in (REQ, REG):
        os.chmod(folder / name, stat.S_IREAD)  # the Windows read-only attribute
        assert not os.access(folder / name, os.W_OK)
    try:
        first = _set_status(svc, "PRJ-004", "Draft")
        second = _set_tag(svc, "COM-001", "origin", "Design")
        assert (first.status_code, second.status_code) == (200, 200), first.text + second.text
        assert "status: Draft" in (folder / REQ).read_text(encoding="utf-8")
        assert "{req: COM-001, indent: 1, tags: {origin: Design, category: Commercial}}" in (
            folder / REG
        ).read_text(encoding="utf-8")
    finally:
        for name in (REQ, REG):
            os.chmod(folder / name, stat.S_IREAD | stat.S_IWRITE)
    assert check(folder) == []


class ExclusiveLock:
    """Holds a file open with no sharing at all, as a spreadsheet or a sync client may."""

    def __init__(self, path: Path) -> None:
        import ctypes
        from ctypes import wintypes

        self._k32 = ctypes.WinDLL("kernel32", use_last_error=True)  # type: ignore[attr-defined]
        create = self._k32.CreateFileW
        create.restype = wintypes.HANDLE
        create.argtypes = [
            wintypes.LPCWSTR,
            wintypes.DWORD,
            wintypes.DWORD,
            wintypes.LPVOID,
            wintypes.DWORD,
            wintypes.DWORD,
            wintypes.HANDLE,
        ]
        self._k32.CloseHandle.argtypes = [wintypes.HANDLE]
        generic_read, no_sharing, open_existing, normal = 0x80000000, 0, 3, 0x80
        handle = create(str(path), generic_read, no_sharing, None, open_existing, normal, None)
        if handle in (None, wintypes.HANDLE(-1).value):
            raise OSError(ctypes.get_last_error(), f"cannot lock {path}")  # type: ignore[attr-defined]
        self._handle: Any = handle

    def release(self) -> None:
        if self._handle is not None:
            self._k32.CloseHandle(self._handle)
            self._handle = None


def release_after(lock: ExclusiveLock, seconds: float) -> threading.Thread:
    thread = threading.Thread(target=lambda: (time.sleep(seconds), lock.release()), daemon=True)
    thread.start()
    return thread


@windows_only
def test_a_file_locked_for_3_s_is_saved_once_it_is_free(
    tmp_path: Path, serve: Callable[..., Running]
) -> None:
    """TO #194 (a short lock): with a file held under an exclusive lock released after 3 s, the
    edit answers 200 once the lock is gone and the file holds the change."""
    folder = copy_fixture("register", tmp_path)
    svc = serve(folder)
    fingerprint = fp(folder, "PRJ-004")
    lock = ExclusiveLock(folder / REQ)
    with pytest.raises(PermissionError):
        (folder / REQ).read_bytes()  # it really is locked
    releaser = release_after(lock, 3.0)
    started = time.monotonic()
    try:
        response = svc.post(
            {
                "op": "set_field",
                "id": "PRJ-004",
                "fingerprint": fingerprint,
                "field": "status",
                "value": "Draft",
            }
        )
    finally:
        releaser.join(10)
        lock.release()
    assert response.status_code == 200, response.text
    assert time.monotonic() - started >= 2.5  # it waited for the lock
    assert "    status: Draft\n" in (folder / REQ).read_text(encoding="utf-8")
    assert check(folder) == []
    assert not list(folder.glob("*.tmp"))


@windows_only
@pytest.mark.parametrize(
    ("timeout", "held"),
    [
        pytest.param(1.5, 4.0, id="shortened-1.5s-timeout-4s-lock"),
        pytest.param(30.0, 40.0, id="as-written-30s-timeout-40s-lock", marks=pytest.mark.slow),
    ],
)
def test_a_long_lock_answers_503_and_the_resend_saves_it(
    tmp_path: Path,
    serve: Callable[..., Running],
    monkeypatch: pytest.MonkeyPatch,
    timeout: float,
    held: float,
) -> None:
    """TO #194 (a long lock, D53): with the lock held past the service's own retries the API
    answers 503 `{retry, file}` and writes nothing; the viewer's resend, repeated after `retry`
    seconds, saves the change once the lock is released; the only answers are 503 then 200, no
    failure. Run as written (a 40 s lock, the 30 s timeout) and shortened to 4 s and 1.5 s with
    the test hook `PLANNER_TEST_LOCK_TIMEOUT_S`."""
    monkeypatch.setenv(LOCK_TIMEOUT_ENV, str(timeout))
    folder = copy_fixture("register", tmp_path)
    svc = serve(folder)
    assert svc.app.state.editor.lock_timeout == timeout
    request = {
        "op": "set_tag",
        "row": at(folder, id="COM-001"),
        "column": "category",
        "value": "Money",
    }
    lock = ExclusiveLock(folder / REG)
    releaser = release_after(lock, held)
    started = time.monotonic()
    answers: list[httpx.Response] = []
    try:
        while True:  # the viewer: resend the same request after `retry` seconds, until it works
            response = svc.post(request)
            answers.append(response)
            if response.status_code != 503:
                break
            if len(answers) == 1:
                # after the service's own retries, before the lock is released
                assert timeout - 0.1 < time.monotonic() - started < held
                assert response.json() == {"retry": 2, "file": REG}
                assert response.headers["retry-after"] == "2"
            assert time.monotonic() - started < held + 30
            time.sleep(response.json()["retry"])
    finally:
        releaser.join(10)
        lock.release()
    codes = [a.status_code for a in answers]
    assert codes[0] == 503 and codes[-1] == 200 and set(codes[:-1]) == {503}, codes
    assert not [c for c in codes if c in (400, 403, 409, 500)]  # no failure at any point
    assert "{req: COM-001, indent: 1, tags: {origin: RFT, category: Money}}" in (
        folder / REG
    ).read_text(encoding="utf-8")  # the change is in the file once the lock is released
    assert not list(folder.glob("*.tmp"))
    assert check(folder) == []
