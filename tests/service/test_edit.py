"""``POST /api/edit`` with real files (R07, #216): TO #192, #193, #194 and the write rules.

The ``register`` fixture is copied to a temporary folder and served with the real snapshot
builder. Every answer is validated against ``contract/edit.schema.json``.
"""

from __future__ import annotations

import contextlib
import errno
import hashlib
import json
import os
import shutil
import stat
import threading
import time
import warnings
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import httpx
import jsonschema
import pytest

from project_planner.edits import _io as io_module
from project_planner.service import create_app
from project_planner.service.editing import LOCK_TIMEOUT_ENV, RETRY_AFTER, lock_timeout_from_env

with warnings.catch_warnings():  # starlette 1.x suggests httpx2; httpx works the same here
    warnings.simplefilter("ignore")
    from starlette.testclient import TestClient

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "tests" / "fixtures" / "plans"
EDIT_SCHEMA = json.loads((ROOT / "contract" / "edit.schema.json").read_text(encoding="utf-8"))
ORIGIN = "http://testserver"  # the TestClient's served address
REQ = "requirements.yaml"
REG = "register.yaml"

ANSWER_BY_STATUS = {
    200: "EditOk",
    400: "EditProblemAnswer",
    403: "EditProblemAnswer",
    409: "EditConflictAnswer",
    503: "EditRetryAnswer",
}

windows_only = pytest.mark.skipif(
    os.name != "nt", reason="exclusive file locks are a Windows feature"
)


def check_answer(response: httpx.Response) -> dict[str, Any]:
    """The answer body, after checking it is the contract's answer for its status."""
    body: dict[str, Any] = response.json()
    kind = ANSWER_BY_STATUS[response.status_code]
    for name in (kind, "EditAnswer"):
        validator = jsonschema.Draft202012Validator(
            {"$ref": f"#/$defs/{name}", "$defs": EDIT_SCHEMA["$defs"]}
        )
        validator.validate(body)
    return body


def check_request(body: dict[str, Any]) -> None:
    jsonschema.Draft202012Validator(EDIT_SCHEMA).validate(body)


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def stray_temp_files(folder: Path) -> list[str]:
    return sorted(p.name for p in folder.rglob("*.tmp"))


@pytest.fixture
def register_plan(tmp_path: Path) -> Path:
    """A copy of the ``register`` fixture, with LF line endings whatever the checkout has."""
    folder = tmp_path / "register"
    shutil.copytree(FIXTURES / "register", folder)
    for path in folder.glob("*.yaml"):
        path.write_bytes(path.read_bytes().replace(b"\r\n", b"\n"))
    return folder


class Editing:
    """A running app on a plan folder, with helpers to read the snapshot and send edits."""

    def __init__(self, client: TestClient) -> None:
        self.client = client
        self.app: Any = client.app
        self.service = self.app.state.service
        self.editor = self.app.state.editor
        self.token: str = self.app.state.edit_token
        self.folder: Path = self.service.folder

    def snapshot(self) -> dict[str, Any]:
        data: dict[str, Any] = self.service.current.json()
        return data

    def record(self, rid: str) -> dict[str, Any]:
        return next(r for r in self.snapshot()["requirements"]["records"] if r["id"] == rid)

    def row(self, **match: Any) -> dict[str, Any]:
        rows = self.snapshot()["register"]["rows"]
        return next(r for r in rows if all(r.get(k) == v for k, v in match.items()))

    def post(self, body: dict[str, Any], *, origin: str | None = ORIGIN) -> httpx.Response:
        full = {"token": self.token, **body}
        check_request(full)
        headers = {"Origin": origin} if origin is not None else {}
        return self.client.post("/api/edit", json=full, headers=headers)

    def wait_snapshot(
        self, predicate: Callable[[dict[str, Any]], bool], timeout: float = 15
    ) -> None:
        deadline = time.monotonic() + timeout
        while not predicate(self.snapshot()):
            assert time.monotonic() < deadline, "no snapshot with the change"
            time.sleep(0.05)


@pytest.fixture
def editing() -> Iterator[Callable[..., Editing]]:
    with contextlib.ExitStack() as stack:

        def start(folder: Path, **kwargs: Any) -> Editing:
            client = stack.enter_context(TestClient(create_app(folder, **kwargs)))
            ed = Editing(client)
            deadline = time.monotonic() + 30
            while ed.service.current.build_number == 0:
                assert time.monotonic() < deadline, "first build did not finish"
                time.sleep(0.02)
            return ed

        yield start


def statement_of(ed: Editing, rid: str) -> str:
    return str(ed.record(rid)["statement"])


def replace_in(path: Path, old: str, new: str) -> None:
    data = path.read_bytes()
    assert data.count(old.encode()) == 1, old
    path.write_bytes(data.replace(old.encode(), new.encode()))


# ---------------------------------------------------------------------------- basics


def test_set_field_writes_the_record_and_the_snapshot_follows(
    register_plan: Path, editing: Callable[..., Editing]
) -> None:
    ed = editing(register_plan)
    before = (register_plan / REQ).read_text(encoding="utf-8")
    reg_before = sha(register_plan / REG)
    prj4 = ed.record("PRJ-004")
    res = ed.post(
        {
            "op": "set_field",
            "id": "PRJ-004",
            "fingerprint": prj4["fingerprint"],
            "field": "status",
            "value": "Draft",
        }
    )
    assert res.status_code == 200, res.text
    answer = check_answer(res)
    assert answer["ok"] is True
    [written] = answer["requirements"]
    assert written["id"] == "PRJ-004"
    after = (register_plan / REQ).read_text(encoding="utf-8")
    changed = [
        (a, b) for a, b in zip(before.splitlines(), after.splitlines(), strict=True) if a != b
    ]
    assert changed == [("    status: Approved", "    status: Draft")]
    assert sha(register_plan / REG) == reg_before
    assert res.headers["cache-control"] == "no-store"
    # The watcher rebuilds as for any change; the new fingerprint is the one answered.
    ed.wait_snapshot(
        lambda s: any(
            r["id"] == "PRJ-004" and r["fields"].get("status") == "Draft"
            for r in s["requirements"]["records"]
        )
    )
    assert ed.record("PRJ-004")["fingerprint"] == written["fingerprint"]
    assert stray_temp_files(register_plan) == []


def test_edit_keeps_bytes_and_line_endings(
    register_plan: Path, editing: Callable[..., Editing]
) -> None:
    """CRLF line endings, a BOM and the rest of the file are kept byte for byte."""
    for name in (REQ, REG):
        path = register_plan / name
        path.write_bytes(b"\xef\xbb\xbf" + path.read_bytes().replace(b"\n", b"\r\n"))
    ed = editing(register_plan)
    title = ed.row(kind="title", text="Schedule")
    res = ed.post(
        {
            "op": "set_row_text",
            "row": {"index": title["index"], "fingerprint": title["fingerprint"]},
            "text": "Timing",
        }
    )
    assert res.status_code == 200, res.text
    check_answer(res)
    data = (register_plan / REG).read_bytes()
    assert data.startswith(b"\xef\xbb\xbf")
    assert b"  - {title: Timing, indent: 1}\r\n" in data
    assert data.count(b"\n") == data.count(b"\r\n")


def test_edits_in_a_row_use_the_answered_fingerprints(
    register_plan: Path, editing: Callable[..., Editing]
) -> None:
    ed = editing(register_plan)
    fp = ed.record("TEC-013")["fingerprint"]
    for value in ("Draft", "Approved", "Rejected"):
        res = ed.post(
            {
                "op": "set_field",
                "id": "TEC-013",
                "fingerprint": fp,
                "field": "status",
                "value": value,
            }
        )
        assert res.status_code == 200, res.text
        fp = check_answer(res)["requirements"][0]["fingerprint"]
    assert "status: Rejected" in (register_plan / REQ).read_text(encoding="utf-8")


def test_answers_and_snapshots_carry_the_number_of_the_write(
    register_plan: Path, editing: Callable[..., Editing]
) -> None:
    """``edit_seq`` says for sure which writes a snapshot holds (#400), also after a restart."""
    ed = editing(register_plan)
    start = ed.snapshot()["meta"]["edit_seq"]
    seen: list[tuple[int, int]] = []  # (held by the snapshot, columns in it)
    build = ed.service._build_fn

    def numbers() -> tuple[int, int]:
        snap = ed.snapshot()
        return snap["meta"]["edit_seq"], len(snap["register"]["columns"])

    before = numbers()[1]
    reading, go_on = threading.Event(), threading.Event()

    def slow_build(folder: Path) -> dict[str, Any]:
        snapshot: dict[str, Any] = build(folder)  # the files are read
        reading.set()
        assert go_on.wait(20)
        return snapshot

    ed.service._build_fn = slow_build
    answers = []
    try:
        for name in ("One", "Two"):  # the second is written while the first is being built
            response = ed.client.post(
                "/api/edit",
                json={"op": "add_column", "name": name, "token": ed.token},
                headers={"Origin": ORIGIN},
            )
            answers.append(check_answer(response)["edit_seq"])
            assert reading.wait(20)
        assert answers == [start + 1, start + 2]
        sub = ed.service.subscribe()
        go_on.set()
        while len(seen) < 2:
            if (event := sub.get(20)) is not None and event.name == "ready":
                seen.append(numbers())
                if seen[-1][0] == answers[-1]:
                    break
    finally:
        go_on.set()
        ed.service._build_fn = build
    assert seen[-1] == (answers[-1], before + 2)
    for held, columns in seen:  # never claims a write it does not hold
        assert columns - before >= held - start

    refused = ed.client.post(
        "/api/edit",
        json={"op": "add_column", "name": "One", "token": ed.token},
        headers={"Origin": ORIGIN},
    )
    assert refused.status_code == 400 and "edit_seq" not in refused.json()
    again = editing(register_plan)  # the service started again: the numbers go on growing
    assert again.snapshot()["meta"]["edit_seq"] > answers[-1]


def test_refused_edit_writes_nothing(register_plan: Path, editing: Callable[..., Editing]) -> None:
    ed = editing(register_plan)
    before = {name: sha(register_plan / name) for name in (REQ, REG)}
    prj4 = ed.record("PRJ-004")
    res = ed.post(
        {
            "op": "set_field",
            "id": "PRJ-004",
            "fingerprint": prj4["fingerprint"],
            "field": "id",
            "value": "PRJ-999",
        }
    )
    assert res.status_code == 400
    assert check_answer(res)["problem"]["code"] == "FIELD_LOCKED"
    # A body that does not match the schema (checked in code, not with jsonschema).
    res = ed.client.post(
        "/api/edit",
        json={"token": ed.token, "op": "set_field", "id": "PRJ-004"},
        headers={"Origin": ORIGIN},
    )
    assert res.status_code == 400
    assert check_answer(res)["problem"]["code"] == "INVALID_REQUEST"
    assert {name: sha(register_plan / name) for name in (REQ, REG)} == before


def test_new_requirement_never_takes_another_plan_id(
    register_plan: Path, editing: Callable[..., Editing]
) -> None:
    """``other_ids`` come from the last snapshot: a WBS task named REQ-001 is passed over."""
    wbs = register_plan / "wbs"
    wbs.mkdir()
    (wbs / "10-work.yaml").write_text(
        "id: G-WORK\nname: Work\nitems:\n  - id: REQ-001\n    name: Survey\n    duration: 3d\n",
        encoding="utf-8",
    )
    ed = editing(register_plan)
    assert "REQ-001" in ed.editor.other_ids()
    res = ed.post(
        {
            "op": "add_requirement",
            "kind": "requirement",
            "after": None,
            "indent": 0,
            "statement": "A new requirement at the top.",
        }
    )
    assert res.status_code == 200, res.text
    assert check_answer(res)["created_id"] == "REQ-002"


def test_other_ids_are_loaded_again_only_when_other_files_change(
    register_plan: Path, editing: Callable[..., Editing]
) -> None:
    ed = editing(register_plan)
    editor = ed.editor
    editor.other_ids()
    loads = editor.plan_loads
    fp = ed.record("TEC-013")["fingerprint"]
    for value in ("Draft", "Approved"):  # edits of the register files: no new load
        res = ed.post(
            {
                "op": "set_field",
                "id": "TEC-013",
                "fingerprint": fp,
                "field": "status",
                "value": value,
            }
        )
        assert res.status_code == 200, res.text
        fp = check_answer(res)["requirements"][0]["fingerprint"]
    assert editor.plan_loads == loads
    wbs = register_plan / "wbs"
    wbs.mkdir()
    (wbs / "10-work.yaml").write_text(
        "id: G-WORK\nname: Work\nitems:\n  - id: TEC-034\n    name: Survey\n    duration: 3d\n",
        encoding="utf-8",
    )
    assert "TEC-034" in editor.other_ids()
    assert editor.plan_loads == loads + 1


def test_two_file_edit_writes_both_files(
    register_plan: Path, editing: Callable[..., Editing]
) -> None:
    ed = editing(register_plan)
    tec13 = ed.row(kind="req", id="TEC-013")
    res = ed.post(
        {
            "op": "add_requirement",
            "kind": "requirement",
            "after": {"index": tec13["index"], "fingerprint": tec13["fingerprint"]},
            "indent": 1,
            "statement": "Every desk shall have a lamp.",
        }
    )
    assert res.status_code == 200, res.text
    assert check_answer(res)["created_id"] == "TEC-033"
    assert "Every desk shall have a lamp." in (register_plan / REQ).read_text(encoding="utf-8")
    assert "{req: TEC-033, indent: 1}" in (register_plan / REG).read_text(encoding="utf-8")


def test_legacy_layout_is_refused(tmp_path: Path, editing: Callable[..., Editing]) -> None:
    folder = tmp_path / "legacy"
    shutil.copytree(FIXTURES / "legacy-requirements", folder)
    ed = editing(folder)
    res = ed.post(
        {
            "op": "add_requirement",
            "kind": "requirement",
            "after": None,
            "indent": 0,
            "statement": "Anything.",
        }
    )
    assert res.status_code == 400
    assert check_answer(res)["problem"]["code"] == "LEGACY_LAYOUT"
    assert not (folder / REQ).exists()


def test_unreadable_file_is_reported(register_plan: Path, editing: Callable[..., Editing]) -> None:
    ed = editing(register_plan)
    (register_plan / REG).write_bytes(b"rows:\n  - {title: \xff\xfe}\n")
    before = sha(register_plan / REG)
    res = ed.post({"op": "add_row", "kind": "note", "after": None, "indent": 0, "text": "Hello"})
    assert res.status_code == 400
    problem = check_answer(res)["problem"]
    assert problem["code"] == "FILE_NOT_READABLE"
    assert "register.yaml" in problem["message"]
    assert sha(register_plan / REG) == before


# ---------------------------------------------------------------------------- TO #192, #193


def test_agent_write_and_owner_edit_are_both_kept(
    register_plan: Path, editing: Callable[..., Editing]
) -> None:
    """TO #192: an agent changes TEC-012, then the owner saves PRJ-004 with the older snapshot."""
    ed = editing(register_plan)
    prj4 = ed.record("PRJ-004")
    replace_in(
        register_plan / REQ,
        "statement: The entrance shall be step-free.",
        "statement: The entrance shall be step-free on both streets.",
    )
    res = ed.post(
        {
            "op": "set_field",
            "id": "PRJ-004",
            "fingerprint": prj4["fingerprint"],
            "field": "statement",
            "value": "Phase A shall be complete within five weeks.",
        }
    )
    assert res.status_code == 200, res.text
    check_answer(res)
    text = (register_plan / REQ).read_text(encoding="utf-8")
    assert "step-free on both streets." in text
    assert "Phase A shall be complete within five weeks." in text
    ed.wait_snapshot(
        lambda s: (
            {r["id"]: r["statement"] for r in s["requirements"]["records"]}.get("PRJ-004")
            == "Phase A shall be complete within five weeks."
        )
    )
    assert statement_of(ed, "TEC-012") == "The entrance shall be step-free on both streets."


def test_agent_write_and_owner_register_edit_are_both_kept(
    register_plan: Path, editing: Callable[..., Editing]
) -> None:
    """The same in register.yaml: an agent adds a row at the end, the owner retitles a row."""
    ed = editing(register_plan)
    title = ed.row(kind="title", text="Reading room")
    replace_in(
        register_plan / REG,
        "  - {req: ASM-002, indent: 1, tags: {category: Technical}}\n",
        "  - {req: ASM-002, indent: 1, tags: {category: Technical}}\n"
        "  - {note: Added by an agent.}\n",
    )
    res = ed.post(
        {
            "op": "set_row_text",
            "row": {"index": title["index"], "fingerprint": title["fingerprint"]},
            "text": "Reading rooms",
        }
    )
    assert res.status_code == 200, res.text
    check_answer(res)
    text = (register_plan / REG).read_text(encoding="utf-8")
    assert "{note: Added by an agent.}" in text
    assert "{title: Reading rooms, indent: 1}" in text


def test_conflict_on_the_same_item_answers_409(
    register_plan: Path, editing: Callable[..., Editing]
) -> None:
    """TO #193: an agent rewrites PRJ-004's statement; the owner's save of it is a conflict."""
    ed = editing(register_plan)
    prj4 = ed.record("PRJ-004")
    replace_in(
        register_plan / REQ,
        "Phase A shall be complete within six weeks of contract award.",
        "Phase A shall be complete within seven weeks of contract award.",
    )
    agent_version = sha(register_plan / REQ)
    mine = "Phase A shall be complete within four weeks."
    res = ed.post(
        {
            "op": "set_field",
            "id": "PRJ-004",
            "fingerprint": prj4["fingerprint"],
            "field": "statement",
            "value": mine,
        }
    )
    assert res.status_code == 409
    conflict = check_answer(res)["conflict"]
    assert conflict["item"] == {"kind": "requirement", "id": "PRJ-004"}
    assert conflict["yours"] == mine
    assert conflict["theirs"] == "Phase A shall be complete within seven weeks of contract award."
    assert sha(register_plan / REQ) == agent_version  # nothing written
    ed.wait_snapshot(
        lambda s: any(
            r["id"] == "PRJ-004" and "seven weeks" in r["statement"]
            for r in s["requirements"]["records"]
        )
    )


# ---------------------------------------------------------------------------- TO #194: read-only


def test_read_only_files_are_saved_and_stay_writable(
    register_plan: Path, editing: Callable[..., Editing]
) -> None:
    ed = editing(register_plan)
    for name in (REQ, REG):
        os.chmod(register_plan / name, stat.S_IREAD)
        assert not os.access(register_plan / name, os.W_OK)
    try:
        prj4 = ed.record("PRJ-004")
        res = ed.post(
            {
                "op": "set_field",
                "id": "PRJ-004",
                "fingerprint": prj4["fingerprint"],
                "field": "rationale",
                "value": "The city wants the library open by autumn.",
            }
        )
        assert res.status_code == 200, res.text
        check_answer(res)
        com1 = ed.row(kind="req", id="COM-001")
        res = ed.post(
            {
                "op": "set_tag",
                "row": {"index": com1["index"], "fingerprint": com1["fingerprint"]},
                "column": "origin",
                "value": "Design",
            }
        )
        assert res.status_code == 200, res.text
        check_answer(res)
        assert "rationale: The city wants the library open by autumn." in (
            register_plan / REQ
        ).read_text(encoding="utf-8")
        assert "{req: COM-001, indent: 1, tags: {origin: Design, category: Commercial}}" in (
            register_plan / REG
        ).read_text(encoding="utf-8")
        for name in (REQ, REG):
            assert os.access(register_plan / name, os.W_OK), name
    finally:
        for name in (REQ, REG):
            os.chmod(register_plan / name, stat.S_IREAD | stat.S_IWRITE)


# ---------------------------------------------------------------------------- TO #194: locks


class ExclusiveLock:
    """Holds a file open with no sharing at all (as Excel or a sync client may), on Windows."""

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
        self._handle = handle

    def release(self) -> None:
        if self._handle is not None:
            self._k32.CloseHandle(self._handle)
            self._handle = None


def release_later(lock: ExclusiveLock, seconds: float) -> threading.Thread:
    thread = threading.Thread(target=lambda: (time.sleep(seconds), lock.release()), daemon=True)
    thread.start()
    return thread


@windows_only
def test_locked_file_released_after_3_s_answers_200(
    register_plan: Path, editing: Callable[..., Editing]
) -> None:
    ed = editing(register_plan)
    prj4 = ed.record("PRJ-004")
    lock = ExclusiveLock(register_plan / REQ)
    with pytest.raises(PermissionError):
        (register_plan / REQ).read_bytes()
    releaser = release_later(lock, 3.0)
    start = time.monotonic()
    try:
        res = ed.post(
            {
                "op": "set_field",
                "id": "PRJ-004",
                "fingerprint": prj4["fingerprint"],
                "field": "status",
                "value": "Draft",
            }
        )
    finally:
        releaser.join(10)
        lock.release()
    elapsed = time.monotonic() - start
    assert res.status_code == 200, res.text
    check_answer(res)
    assert 2.5 < elapsed < 10
    assert "  - id: PRJ-004\n    level: L0\n    requirement_type: Constraint\n" in (
        register_plan / REQ
    ).read_text(encoding="utf-8")
    assert stray_temp_files(register_plan) == []


@windows_only
def test_lock_held_past_the_timeout_answers_503_then_the_resend_succeeds(
    register_plan: Path, editing: Callable[..., Editing]
) -> None:
    """A lock held 40 s, with the 30 s timeout shortened to 1 s for the test."""
    ed = editing(register_plan, lock_timeout=1.0)
    com1 = ed.row(kind="req", id="COM-001")
    body = {
        "op": "set_tag",
        "row": {"index": com1["index"], "fingerprint": com1["fingerprint"]},
        "column": "category",
        "value": "Money",
    }
    before = sha(register_plan / REG)
    lock = ExclusiveLock(register_plan / REG)
    try:
        start = time.monotonic()
        res = ed.post(body)
        assert 0.9 < time.monotonic() - start < 5
        assert res.status_code == 503
        assert check_answer(res) == {"retry": RETRY_AFTER, "file": REG}
        assert res.headers["retry-after"] == str(RETRY_AFTER)
    finally:
        lock.release()
    assert sha(register_plan / REG) == before  # nothing written
    res = ed.post(body)  # the viewer resends the same request
    assert res.status_code == 200, res.text
    check_answer(res)
    assert "{req: COM-001, indent: 1, tags: {origin: RFT, category: Money}}" in (
        register_plan / REG
    ).read_text(encoding="utf-8")
    assert stray_temp_files(register_plan) == []


def lock_error(target: Path) -> OSError:
    """The error a locked file gives: a sharing violation on Windows, EBUSY elsewhere."""
    if os.name == "nt":
        return PermissionError(errno.EACCES, "The process cannot access the file", str(target))
    return OSError(errno.EBUSY, "Device or resource busy", str(target))


class FlakyReplace:
    """``os.replace`` that fails as if the file were locked for some targets, then works."""

    def __init__(self, fail: Callable[[Path, int], bool]) -> None:
        self.real = os.replace
        self.fail = fail
        self.calls: dict[str, int] = {}

    def __call__(self, src: Any, dst: Any) -> None:
        target = Path(dst)
        n = self.calls.get(target.name, 0)
        self.calls[target.name] = n + 1
        if self.fail(target, n):
            raise lock_error(target)
        self.real(src, dst)


def test_replace_blocked_for_a_while_is_retried(
    register_plan: Path, editing: Callable[..., Editing], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Portable: the replace fails as if locked five times, then works (backoff, then 200)."""
    ed = editing(register_plan)
    flaky = FlakyReplace(lambda target, n: target.name == REQ and n < 5)
    monkeypatch.setattr(io_module.os, "replace", flaky)
    prj4 = ed.record("PRJ-004")
    res = ed.post(
        {
            "op": "set_field",
            "id": "PRJ-004",
            "fingerprint": prj4["fingerprint"],
            "field": "status",
            "value": "Draft",
        }
    )
    assert res.status_code == 200, res.text
    assert flaky.calls[REQ] == 6
    assert stray_temp_files(register_plan) == []


def test_second_file_locked_puts_the_first_back_and_answers_503(
    register_plan: Path, editing: Callable[..., Editing], monkeypatch: pytest.MonkeyPatch
) -> None:
    """A new requirement writes both files; if register.yaml stays locked, nothing is written."""
    ed = editing(register_plan, lock_timeout=0.5)
    before = {name: sha(register_plan / name) for name in (REQ, REG)}
    tec13 = ed.row(kind="req", id="TEC-013")
    body = {
        "op": "add_requirement",
        "kind": "requirement",
        "after": {"index": tec13["index"], "fingerprint": tec13["fingerprint"]},
        "indent": 1,
        "statement": "Every desk shall have a lamp.",
    }
    locked = {"on": True}
    flaky = FlakyReplace(lambda target, n: target.name == REG and locked["on"])
    monkeypatch.setattr(io_module.os, "replace", flaky)
    res = ed.post(body)
    assert res.status_code == 503
    assert check_answer(res) == {"retry": RETRY_AFTER, "file": REG}
    assert {name: sha(register_plan / name) for name in (REQ, REG)} == before
    assert stray_temp_files(register_plan) == []
    locked["on"] = False
    res = ed.post(body)
    assert res.status_code == 200, res.text
    assert check_answer(res)["created_id"] == "TEC-033"  # the same ID: the first try left no trace
    assert (register_plan / REQ).read_text(encoding="utf-8").count(
        "Every desk shall have a lamp."
    ) == 1


def test_lock_timeout_test_hook(monkeypatch: pytest.MonkeyPatch, register_plan: Path) -> None:
    monkeypatch.setenv(LOCK_TIMEOUT_ENV, "2.5")
    assert lock_timeout_from_env() == 2.5
    assert create_app(register_plan).state.editor.lock_timeout == 2.5
    monkeypatch.setenv(LOCK_TIMEOUT_ENV, "soon")
    assert lock_timeout_from_env() == 30.0
    monkeypatch.delenv(LOCK_TIMEOUT_ENV)
    assert create_app(register_plan).state.editor.lock_timeout == 30.0


# ---------------------------------------------------------------------------- atomicity


def test_crash_between_temporary_write_and_replace_leaves_the_file_intact(
    register_plan: Path, editing: Callable[..., Editing], monkeypatch: pytest.MonkeyPatch
) -> None:
    ed = editing(register_plan)
    before = {name: (register_plan / name).read_bytes() for name in (REQ, REG)}
    seen: list[bytes] = []

    def crash(src: Any, dst: Any) -> None:
        seen.append(Path(src).read_bytes())  # the new content was fully written aside
        raise OSError(5, "simulated crash before the replace")

    monkeypatch.setattr(io_module.os, "replace", crash)
    prj4 = ed.record("PRJ-004")
    res = ed.post(
        {
            "op": "set_field",
            "id": "PRJ-004",
            "fingerprint": prj4["fingerprint"],
            "field": "status",
            "value": "Draft",
        }
    )
    assert res.status_code == 500
    assert seen and b"status: Draft" in seen[0]
    assert {name: (register_plan / name).read_bytes() for name in (REQ, REG)} == before
    assert stray_temp_files(register_plan) == []
    monkeypatch.undo()
    # The service is still usable: the next edit goes through.
    res = ed.post(
        {
            "op": "set_field",
            "id": "PRJ-004",
            "fingerprint": prj4["fingerprint"],
            "field": "status",
            "value": "Draft",
        }
    )
    assert res.status_code == 200, res.text


def test_a_bug_in_the_edit_layer_writes_nothing(
    register_plan: Path, editing: Callable[..., Editing], monkeypatch: pytest.MonkeyPatch
) -> None:
    from project_planner import edits

    ed = editing(register_plan)
    before = {name: sha(register_plan / name) for name in (REQ, REG)}

    def broken(*args: Any) -> Any:
        raise RuntimeError("bug")

    monkeypatch.setattr(edits, "apply", broken)
    res = ed.post({"op": "add_row", "kind": "note", "after": None, "indent": 0, "text": "Hello"})
    assert res.status_code == 500
    assert {name: sha(register_plan / name) for name in (REQ, REG)} == before


# ---------------------------------------------------------------------------- order


def test_concurrent_requests_are_applied_one_at_a_time_in_arrival_order(
    register_plan: Path, editing: Callable[..., Editing]
) -> None:
    ed = editing(register_plan)
    editor = ed.editor
    queue = ed.app.state.edits
    gate = threading.Event()
    order: list[str] = []
    real_apply = editor._apply

    def slow_apply(request: Any) -> Any:
        order.append(request["text"])
        gate.wait(30)  # the first request holds the editor until every other one is waiting
        time.sleep(0.02)
        return real_apply(request)

    editor._apply = slow_apply
    n = 6
    answers: dict[int, httpx.Response] = {}

    def send(i: int) -> None:
        answers[i] = ed.post(
            {"op": "add_row", "kind": "note", "after": None, "indent": 0, "text": f"Note {i}"}
        )

    threads = []
    for i in range(n):
        thread = threading.Thread(target=send, args=(i,), daemon=True)
        thread.start()
        threads.append(thread)
        deadline = time.monotonic() + 10
        while queue.waiting < i + 1:  # request i has arrived before request i+1 is sent
            assert time.monotonic() < deadline
            time.sleep(0.005)
    gate.set()
    for thread in threads:
        thread.join(30)
    assert all(answers[i].status_code == 200 for i in range(n)), answers
    for i in range(n):
        check_answer(answers[i])
    assert order == [f"Note {i}" for i in range(n)]
    assert editor.max_concurrent == 1
    # Every note added at the top: the last one applied is first.
    lines = [
        line
        for line in (register_plan / REG).read_text(encoding="utf-8").splitlines()
        if line.startswith("  - {note: Note ")
    ]
    assert lines == [f"  - {{note: Note {i}}}" for i in reversed(range(n))]
