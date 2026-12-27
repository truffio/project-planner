"""The ``planner`` command line: ``check``, ``view``, ``mcp``, ``edit`` and ``migrate``.

``planner check [FOLDER]`` lists every problem in a plan folder in one pass (for agents and
people); ``planner view [FOLDER]`` serves the live viewer on localhost. ``planner`` alone starts the
viewer too, or opens the browser on the one already running (#396).

``planner mcp [FOLDER]`` is the stdio MCP server an AI assistant starts: it relays to the
folder's planner service, starting it in the background if needed
(:mod:`project_planner.mcp.bridge`). Exit codes: 0 the assistant closed stdin, 1 no service
could be found or started, 2 usage error.

``planner edit FOLDER OPERATION [options]`` runs one of the edit layer's 13 operations on
``requirements.yaml`` and ``register.yaml`` (the same checks as the viewer), writing atomically.
Rows are addressed by index; the current fingerprints are read by the command itself.
Exit codes: 0 done (or already done), 1 refused (nothing written), 2 usage error, 3 conflict
(the item changed meanwhile), 4 a file stayed locked for the whole wait.

``planner migrate FOLDER`` converts a plan of the old layout (format 0.1) to format 0.2.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import sys
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from project_planner import __version__
from project_planner.planfiles import check_folder
from project_planner.planfiles.model import Problem

__all__ = ["format_problem", "main", "problem_to_dict"]


def _location(p: Problem) -> str:
    file = p.file or "."
    return f"{file}:{p.line}:" if p.line is not None else f"{file}:"


def format_problem(p: Problem) -> str:
    """One line: ``file:line: severity CODE item.field: message (expected: ...; fallback)``."""
    what = ".".join(x for x in (p.item_id, p.field) if x)
    parts = [_location(p), str(p.severity.value), p.code]
    if what:
        parts.append(f"{what}:")
    else:
        parts[-1] += ":"
    line = " ".join(parts) + f" {p.message}"
    notes = []
    if p.expected:
        notes.append(f"expected: {p.expected}")
    if p.fallback is not None:
        notes.append(str(p.fallback.value))
    if notes:
        line += f" ({'; '.join(notes)})"
    return line


def problem_to_dict(p: Problem) -> dict[str, object]:
    """Stable JSON form of a problem (same keys always present)."""
    return {
        "file": p.file,
        "line": p.line,
        "severity": str(p.severity.value),
        "code": p.code,
        "item": p.item_id,
        "field": p.field,
        "message": p.message,
        "expected": p.expected,
        "fallback": str(p.fallback.value) if p.fallback is not None else None,
    }


def _plural(n: int, word: str) -> str:
    return f"{n} {word}" + ("" if n == 1 else "s")


def _check(args: argparse.Namespace) -> int:
    folder = Path(args.folder)
    if not folder.is_dir():
        print(f"planner: not a folder: {folder}", file=sys.stderr)
        return 2
    problems = sorted(check_folder(folder), key=Problem.sort_key)
    errors = sum(1 for p in problems if p.is_error)
    if args.json:
        print(json.dumps([problem_to_dict(p) for p in problems], indent=2, ensure_ascii=True))
    elif not problems:
        print("No problems found.")
    else:
        for p in problems:
            print(format_problem(p))
        others = len(problems) - errors
        print(f"{_plural(errors, 'error')}, {_plural(others, 'other problem')}.")
    return 1 if errors else 0


def _view(args: argparse.Namespace) -> int:
    from project_planner.service import serve

    folder: Path | None
    if args.folder is None:
        # No folder given: the plan in the current folder, else the start screen (File menu).
        folder = Path.cwd() if (Path.cwd() / "plan.yaml").is_file() else None
    else:
        folder = Path(args.folder)
        if not folder.is_dir():
            print(f"planner: not a folder: {folder}", file=sys.stderr)
            return 2
    try:
        serve(folder, port=args.port, open_browser=not args.no_browser)
    except KeyboardInterrupt:
        pass
    except OSError as exc:
        print(f"planner: cannot start the viewer: {exc}", file=sys.stderr)
        return 1
    return 0


def _running_viewer(folder: Path | None) -> str | None:
    """The page of a planner already running for ``folder``, or, without a folder, of the one on the
    usual port whatever plan it shows."""
    if folder is not None:
        from project_planner.mcp.bridge import find_service

        info = find_service(folder)
        return info.mcp_url.removesuffix("mcp") if info is not None else None

    import http.client

    from project_planner.service import DEFAULT_PORT

    conn = http.client.HTTPConnection("127.0.0.1", DEFAULT_PORT, timeout=2.0)
    try:
        conn.request("GET", "/api/workspace")
        answer = json.loads(conn.getresponse().read())
    except (OSError, http.client.HTTPException, ValueError):
        return None  # nothing there, or another program
    finally:
        conn.close()
    if isinstance(answer, dict) and {"folder", "recent", "suggested_parent"} <= answer.keys():
        return f"http://127.0.0.1:{DEFAULT_PORT}/"
    return None


def _start(parser: argparse.ArgumentParser) -> int:
    """``planner`` alone: the viewer, with nothing to remember (#396)."""
    import webbrowser

    here = Path.cwd()
    url = _running_viewer(here if (here / "plan.yaml").is_file() else None)
    if url is not None:
        print(f"The planner is already running: opening {url}", flush=True)
        webbrowser.open(url)
        return 0
    print(
        "Starting the planner; it opens in your browser.\n"
        "Keep this window open while you use it. To stop the planner, close this window.",
        flush=True,
    )
    return _view(parser.parse_args(["view"]))


def _mcp(args: argparse.Namespace) -> int:
    from project_planner.mcp.bridge import run

    return run(
        Path(args.folder),
        start=not args.no_start,
        port=args.port,
        start_timeout=args.start_timeout,
    )


# ----------------------------------------------------------------------------
# planner edit
# ----------------------------------------------------------------------------

EXIT_OK = 0
EXIT_REFUSED = 1
EXIT_USAGE = 2
EXIT_CONFLICT = 3
EXIT_LOCKED = 4

_PLACEHOLDER = "0" * 12
"""Fingerprint sent for a record that is not there: the edit layer answers conflict / done."""
_RECHECKS = 3
_LOCK_OPTION_HELP = "seconds to wait for a locked file (default: 30)"


class _Usage(Exception):
    """A bad argument of ``planner edit`` (exit 2)."""


class _Resolver:
    """Reads the fingerprints and indents an agent does not want to type from the file texts."""

    def __init__(self, texts: Any) -> None:
        from project_planner.edits._records import Records
        from project_planner.edits._register import Register
        from project_planner.edits._yaml import parse_doc

        req = parse_doc("requirements.yaml", texts.requirements or "")
        reg = parse_doc("register.yaml", texts.register or "")
        self.records = Records(req)
        self.register = Register(reg, self.records)

    def row_fingerprint(self, index: int) -> str:
        rows = self.register.original
        if index >= len(rows):
            count = len(rows)
            where = f"0 to {count - 1}" if count else "none"
            raise _Usage(f"there is no row at index {index} (register.yaml has {count}: {where})")
        entry = rows[index].entry
        assert entry is not None
        return str(entry.fingerprint)

    def record_fingerprint(self, record_id: str) -> str:
        record = self.records.by_id.get(record_id)
        return str(record.entry.fingerprint) if record is not None else _PLACEHOLDER

    def last_row(self) -> dict[str, Any] | None:
        shown = self.register.display()
        if not shown:
            return None
        row = shown[-1]
        if row.virtual or row.entry is None:
            return {"id": row.value}
        return {"index": row.entry.index, "fingerprint": str(row.entry.fingerprint)}

    def shown_indent(self, ref: dict[str, Any] | None) -> int:
        if ref is None:
            return 0
        if "id" in ref:
            found = self.register.row_for(ref["id"])
            return (found.shown or 0) if found is not None else 0
        rows = self.register.original
        if 0 <= ref["index"] < len(rows):
            return rows[ref["index"]].shown or 0
        return 0


def _row_token(token: str, res: _Resolver | None, *, plain: bool = False) -> dict[str, Any]:
    """A row for the edit layer, from ``7``, ``7@<fingerprint>``, ``<ID>`` or ``id:<ID>``."""
    token = token.strip()
    if not token:
        raise _Usage("a row is missing (expected an index such as 7, or a requirement ID)")
    index_text, _, given = token.partition("@")
    if index_text.isdigit():
        index = int(index_text)
        if given:
            return {"index": index, "fingerprint": given}
        if res is None:
            return {"index": index, "fingerprint": _PLACEHOLDER}
        return {"index": index, "fingerprint": res.row_fingerprint(index)}
    if plain:
        raise _Usage(f"{token!r}: a title or note is addressed by its row index (e.g. 7)")
    record_id = token[3:] if token.startswith("id:") else token
    if not record_id:
        raise _Usage("id: needs a requirement ID")
    return {"id": record_id}


def _row_or_edge(token: str, res: _Resolver | None) -> dict[str, Any] | None:
    """A row, or ``None`` for ``top`` (the top of the register); ``end`` is the last row shown."""
    word = token.strip().lower()
    if word == "top":
        return None
    if word == "end":
        return res.last_row() if res is not None else None
    return _row_token(token, res)


def _row_list(text: str, res: _Resolver | None, *, plain: bool = False) -> list[dict[str, Any]]:
    tokens = [t for t in (part.strip() for part in text.split(",")) if t]
    if not tokens:
        raise _Usage("--rows needs at least one row, e.g. --rows 7,8")
    return [_row_token(t, res, plain=plain) for t in tokens]


def _with_fingerprint(row: dict[str, Any], args: argparse.Namespace) -> dict[str, Any]:
    given: str | None = args.fingerprint
    if given is not None and "index" in row:
        return {"index": row["index"], "fingerprint": given}
    return row


def _record_fingerprint(args: argparse.Namespace, res: _Resolver | None) -> str:
    given: str | None = args.fingerprint
    if given is not None:
        return given
    return res.record_fingerprint(args.id) if res is not None else _PLACEHOLDER


def _indent_of(
    args: argparse.Namespace, res: _Resolver | None, after: dict[str, Any] | None
) -> int:
    if args.indent is not None:
        return int(args.indent)
    return res.shown_indent(after) if res is not None else 0


def _build_add_row(args: argparse.Namespace, res: _Resolver | None) -> dict[str, Any]:
    after = _row_or_edge(args.after, res)
    return {
        "op": "add_row",
        "kind": args.kind,
        "after": after,
        "indent": _indent_of(args, res, after),
        "text": args.text,
    }


def _build_set_row_text(args: argparse.Namespace, res: _Resolver | None) -> dict[str, Any]:
    row = _with_fingerprint(_row_token(args.row, res, plain=True), args)
    return {"op": "set_row_text", "row": row, "text": args.text}


def _build_delete_rows(args: argparse.Namespace, res: _Resolver | None) -> dict[str, Any]:
    return {"op": "delete_rows", "rows": _row_list(args.rows, res, plain=True)}


def _build_move_rows(args: argparse.Namespace, res: _Resolver | None) -> dict[str, Any]:
    return {
        "op": "move_rows",
        "rows": _row_list(args.rows, res),
        "after": _row_or_edge(args.after, res),
    }


def _build_indent_rows(args: argparse.Namespace, res: _Resolver | None) -> dict[str, Any]:
    return {"op": "indent_rows", "rows": _row_list(args.rows, res), "delta": args.delta}


def _build_add_requirement(args: argparse.Namespace, res: _Resolver | None) -> dict[str, Any]:
    after = _row_or_edge(args.after, res)
    return {
        "op": "add_requirement",
        "kind": args.kind,
        "after": after,
        "indent": _indent_of(args, res, after),
        "statement": args.statement,
    }


def _build_set_field(args: argparse.Namespace, res: _Resolver | None) -> dict[str, Any]:
    return {
        "op": "set_field",
        "id": args.id,
        "fingerprint": _record_fingerprint(args, res),
        "field": args.field,
        "value": None if args.clear else args.value,
    }


def _build_delete_requirement(args: argparse.Namespace, res: _Resolver | None) -> dict[str, Any]:
    return {
        "op": "delete_requirement",
        "id": args.id,
        "fingerprint": _record_fingerprint(args, res),
    }


def _build_change_kind(args: argparse.Namespace, res: _Resolver | None) -> dict[str, Any]:
    row = _with_fingerprint(_row_token(args.row, res), args)
    return {"op": "change_kind", "row": row, "kind": args.kind}


def _build_set_tag(args: argparse.Namespace, res: _Resolver | None) -> dict[str, Any]:
    row = _with_fingerprint(_row_token(args.row, res), args)
    return {
        "op": "set_tag",
        "row": row,
        "column": args.column,
        "value": None if args.clear else args.value,
    }


def _build_add_column(args: argparse.Namespace, res: _Resolver | None) -> dict[str, Any]:
    request: dict[str, Any] = {"op": "add_column", "name": args.name}
    if args.at is not None:
        request["at"] = args.at
    return request


def _build_rename_column(args: argparse.Namespace, res: _Resolver | None) -> dict[str, Any]:
    return {"op": "rename_column", "id": args.id, "name": args.name}


def _build_move_column(args: argparse.Namespace, res: _Resolver | None) -> dict[str, Any]:
    return {"op": "move_column", "id": args.id, "to": args.to}


def _build_remove_column(args: argparse.Namespace, res: _Resolver | None) -> dict[str, Any]:
    return {"op": "remove_column", "id": args.id}


_AFTER_HELP = "the row it goes directly below: a row, 'top' (the top) or 'end' (the last row shown)"


def _fingerprint_option(p: argparse.ArgumentParser, what: str) -> None:
    p.add_argument(
        "--fingerprint",
        metavar="FP",
        help=f"the fingerprint of the {what} you read (default: read from the file); "
        "the edit is a conflict (exit 3) if it changed",
    )


def _args_add_row(p: argparse.ArgumentParser) -> None:
    p.add_argument("--after", required=True, metavar="ROW", help=_AFTER_HELP)
    p.add_argument("--kind", required=True, choices=["title", "note"])
    p.add_argument("--text", required=True)
    p.add_argument("--indent", type=int, metavar="N", help="default: the indent of the row above")


def _args_set_row_text(p: argparse.ArgumentParser) -> None:
    p.add_argument("--row", required=True, metavar="INDEX", help="index of a title or note")
    p.add_argument("--text", required=True)
    _fingerprint_option(p, "row")


def _args_delete_rows(p: argparse.ArgumentParser) -> None:
    p.add_argument(
        "--rows",
        required=True,
        metavar="INDEXES",
        help="indexes of titles and notes, e.g. 3,5 (requirements: delete-requirement)",
    )


def _args_move_rows(p: argparse.ArgumentParser) -> None:
    p.add_argument(
        "--rows",
        required=True,
        metavar="ROWS",
        help="the rows to move, in the order shown, e.g. 7,8 (name the rows nested under a title)",
    )
    p.add_argument("--after", required=True, metavar="ROW", help=_AFTER_HELP)


def _args_indent_rows(p: argparse.ArgumentParser) -> None:
    p.add_argument("--rows", required=True, metavar="ROWS", help="every row that changes, e.g. 7,8")
    p.add_argument(
        "--delta",
        required=True,
        type=int,
        choices=[1, -1],
        help="1 indents, -1 outdents (write --delta=-1)",
    )


def _args_add_requirement(p: argparse.ArgumentParser) -> None:
    p.add_argument("--after", required=True, metavar="ROW", help=_AFTER_HELP)
    p.add_argument("--kind", choices=["requirement", "assumption"], default="requirement")
    p.add_argument("--statement", required=True)
    p.add_argument("--indent", type=int, metavar="N", help="default: the indent of the row above")


def _args_set_field(p: argparse.ArgumentParser) -> None:
    p.add_argument("--id", required=True, help="the requirement's ID")
    p.add_argument(
        "--field",
        required=True,
        help="statement, level, requirement_type, kind, status, rationale, provenance.ref, "
        "or any other key",
    )
    value = p.add_mutually_exclusive_group(required=True)
    value.add_argument("--value", help="the new value (text)")
    value.add_argument("--clear", action="store_true", help="remove the key")
    _fingerprint_option(p, "record")


def _args_delete_requirement(p: argparse.ArgumentParser) -> None:
    p.add_argument("--id", required=True, help="the requirement's ID (retired: never given again)")
    _fingerprint_option(p, "record")


def _args_change_kind(p: argparse.ArgumentParser) -> None:
    p.add_argument("--row", required=True, metavar="ROW")
    p.add_argument(
        "--kind",
        required=True,
        choices=("title", "note", "requirement", "assumption", "sow", "standard"),
        help="the row's new kind (a record made a title or note is deleted, its ID retired)",
    )
    _fingerprint_option(p, "row")


def _args_set_tag(p: argparse.ArgumentParser) -> None:
    p.add_argument("--row", required=True, metavar="ROW")
    p.add_argument("--column", required=True, metavar="COLUMN_ID")
    value = p.add_mutually_exclusive_group(required=True)
    value.add_argument("--value", help="the tag (free text)")
    value.add_argument("--clear", action="store_true", help="clear the cell")
    _fingerprint_option(p, "row")


def _args_add_column(p: argparse.ArgumentParser) -> None:
    p.add_argument("--name", required=True)
    p.add_argument("--at", type=int, metavar="POSITION", help="0-based position (default: last)")


def _args_rename_column(p: argparse.ArgumentParser) -> None:
    p.add_argument("--id", required=True, help="the column's id")
    p.add_argument("--name", required=True)


def _args_move_column(p: argparse.ArgumentParser) -> None:
    p.add_argument("--id", required=True, help="the column's id")
    p.add_argument("--to", required=True, type=int, metavar="POSITION", help="0-based position")


def _args_remove_column(p: argparse.ArgumentParser) -> None:
    p.add_argument("--id", required=True, help="the column's id")


_OPERATIONS: tuple[tuple[str, str, Callable[..., None], Callable[..., dict[str, Any]]], ...] = (
    ("add-row", "add a title or a note below a row", _args_add_row, _build_add_row),
    ("set-row-text", "change a title or a note", _args_set_row_text, _build_set_row_text),
    ("delete-rows", "delete titles and notes", _args_delete_rows, _build_delete_rows),
    ("move-rows", "move rows below another row", _args_move_rows, _build_move_rows),
    ("indent-rows", "indent or outdent rows", _args_indent_rows, _build_indent_rows),
    (
        "add-requirement",
        "add a requirement or an assumption",
        _args_add_requirement,
        _build_add_requirement,
    ),
    ("set-field", "set or clear a field of a requirement", _args_set_field, _build_set_field),
    (
        "delete-requirement",
        "delete a requirement and retire its ID",
        _args_delete_requirement,
        _build_delete_requirement,
    ),
    (
        "change-kind",
        "turn a row into another kind in place",
        _args_change_kind,
        _build_change_kind,
    ),
    ("set-tag", "set or clear one tag of a row", _args_set_tag, _build_set_tag),
    ("add-column", "add a tag column", _args_add_column, _build_add_column),
    ("rename-column", "rename a tag column", _args_rename_column, _build_rename_column),
    ("move-column", "move a tag column", _args_move_column, _build_move_column),
    ("remove-column", "remove a tag column", _args_remove_column, _build_remove_column),
)

_EDIT_EPILOG = """\
rows: a row is its index in register.yaml (7); with its fingerprint (7@3fa9c1d2e4b5) to detect
a change by someone else; or the ID of a requirement that has no row yet (TEC-031 or id:TEC-031).
The fingerprints are read from the files unless given, so a plain index always means "the row
now at that index". Use --fingerprint to refuse the edit if the item changed since you read it.

exit codes: 0 done (or already done), 1 refused (nothing written), 2 usage error, 3 conflict
(the item changed), 4 a file stayed locked for the whole wait (--lock-timeout).
"""


def _describe_item(item: dict[str, Any]) -> str:
    kind = item.get("kind", "item")
    if kind == "row":
        where = f"row {item['index']}" if "index" in item else "row"
        return f"{where} ({item['id']})" if "id" in item else where
    return f"{kind} {item['id']}" if "id" in item else str(kind)


def _quote(value: str | None) -> str:
    return "(gone, or no text)" if value is None else json.dumps(value, ensure_ascii=False)


def _print_ok(answer: dict[str, Any], op: str, changed: bool) -> None:
    if not changed:
        print(f"Nothing to change: {op} was already done.")
        return
    print(f"Done: {op}.")
    if "created_id" in answer:
        print(f"created_id: {answer['created_id']}")
    for record in answer.get("requirements", []):
        print(f"requirements.yaml: {record['id']} fingerprint {record['fingerprint']}")
    for row in answer.get("rows", []):
        who = f" ({row['id']})" if "id" in row else ""
        print(f"register.yaml: row {row['index']}{who} fingerprint {row['fingerprint']}")


def _report(args: argparse.Namespace, result: Any) -> int:
    answer: dict[str, Any] = result.answer
    if args.json:
        print(json.dumps(answer, indent=2, ensure_ascii=False))
    if result.status == 200:
        if not args.json:
            _print_ok(answer, args.operation, bool(result.writes))
        return EXIT_OK
    if result.status == 409:
        conflict = answer["conflict"]
        if not args.json:
            print(
                f"planner: conflict: {_describe_item(conflict['item'])} was changed by someone "
                f"else since it was read; nothing was written.\n"
                f"  yours:  {_quote(conflict['yours'])}\n"
                f"  theirs: {_quote(conflict['theirs'])}",
                file=sys.stderr,
            )
        return EXIT_CONFLICT
    problem = answer["problem"]
    if not args.json:
        print(f"planner: refused ({problem['code']}): {problem['message']}", file=sys.stderr)
    return EXIT_REFUSED


def _error(text: str, code: int) -> int:
    print(f"planner: {text}", file=sys.stderr)
    return code


def _edit(args: argparse.Namespace) -> int:
    from project_planner.edits import PlanTexts, apply, decode, encode
    from project_planner.edits._io import FileLocked, other_ids_of, read_bytes, write_all
    from project_planner.planfiles import load_folder
    from project_planner.planfiles.legacy_requirements import level_file_paths

    folder = Path(args.folder)
    if not (folder / "plan.yaml").is_file():
        return _error(f"not a plan folder (no plan.yaml): {folder}", EXIT_USAGE)
    timeout: float = args.lock_timeout
    names = ("requirements.yaml", "register.yaml")
    waited = f"waited {timeout:g} s"

    for _ in range(_RECHECKS):
        try:
            raw = [read_bytes(folder / name, retry_for=timeout) for name in names]
            texts = PlanTexts(
                requirements=None if raw[0] is None else decode(raw[0]),
                register=None if raw[1] is None else decode(raw[1]),
                legacy=bool(level_file_paths(folder)),
                other_ids=other_ids_of(load_folder(folder)),
            )
        except FileLocked as exc:
            return _error(f"{exc}; {waited}. Nothing was changed.", EXIT_LOCKED)
        except UnicodeDecodeError:
            return _error(
                "requirements.yaml or register.yaml is not UTF-8 text; fix it first.",
                EXIT_REFUSED,
            )
        resolver: _Resolver | None
        try:
            resolver = _Resolver(texts)
        except Exception:  # noqa: BLE001 - an unreadable file: the edit layer words the refusal
            resolver = None
        try:
            request = args.build(args, resolver)
        except _Usage as exc:
            return _error(str(exc), EXIT_USAGE)
        result = apply(texts, request)
        if result.status == 200 and result.writes:
            try:  # the files must still be what the edit was worked out from
                again = [read_bytes(folder / name, retry_for=timeout) for name in names]
            except FileLocked as exc:
                return _error(f"{exc}; {waited}. Nothing was changed.", EXIT_LOCKED)
            if again != raw:
                continue
            try:
                write_all(folder, [(n, encode(t)) for n, t in result.writes], retry_for=timeout)
            except FileLocked as exc:
                return _error(
                    f"{exc}; {waited}. Run the command again when the file is free "
                    f"(the files are written one at a time: check them with planner check).",
                    EXIT_LOCKED,
                )
            except OSError as exc:
                return _error(f"cannot write {exc.filename or folder}: {exc}", EXIT_REFUSED)
        return _report(args, result)
    return _error("the files keep changing under the command; run it again.", EXIT_CONFLICT)


# ----------------------------------------------------------------------------
# planner migrate
# ----------------------------------------------------------------------------


def _migrate(args: argparse.Namespace) -> int:
    from project_planner.edits._io import FileLocked
    from project_planner.migrate import plan_migration, run_migration

    folder = Path(args.folder)
    if not folder.is_dir():
        return _error(f"not a folder: {folder}", EXIT_USAGE)
    migration = plan_migration(folder)
    if migration.status == "refused":
        print(migration.report, file=sys.stderr)
        return EXIT_REFUSED
    if migration.status == "unchanged":
        print(migration.report)
        return EXIT_OK
    try:
        run_migration(migration, retry_for=args.lock_timeout)
    except FileLocked as exc:
        return _error(
            f"{exc}; waited {args.lock_timeout:g} s. The migration stopped: run it again when "
            f"the file is free (git status shows what was written).",
            EXIT_LOCKED,
        )
    except OSError as exc:
        return _error(f"the migration stopped: {exc}", EXIT_REFUSED)
    print(migration.report)
    return EXIT_OK


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="planner",
        description="Check and view project plans kept as YAML files. Without a command: open the "
        "viewer in the browser.",
    )
    parser.add_argument("--version", action="version", version=f"planner {__version__}")
    sub = parser.add_subparsers(dest="command", metavar="COMMAND")

    check = sub.add_parser(
        "check",
        help="list every problem in a plan folder",
        description="List every problem in a plan folder. Exit 1 if any is an error.",
    )
    check.add_argument("folder", nargs="?", default=".", help="plan folder (default: current)")
    check.add_argument("--json", action="store_true", help="print a JSON array of problems")
    check.set_defaults(func=_check)

    view = sub.add_parser(
        "view",
        help="open the live viewer for a plan folder",
        description="Serve the live viewer on this computer; Ctrl+C stops it. Without a "
        "folder, it shows the plan of the current folder, or else a start screen where you "
        "open or create a project (File menu).",
    )
    view.add_argument(
        "folder",
        nargs="?",
        default=None,
        help="plan folder (default: the current folder if it holds a plan, else none)",
    )
    view.add_argument("--port", type=int, default=8765, help="port (default: 8765)")
    view.add_argument("--no-browser", action="store_true", help="do not open the browser")
    view.set_defaults(func=_view)

    mcp = sub.add_parser(
        "mcp",
        help="connect an AI assistant to a plan (MCP server on stdin/stdout)",
        description="Connect an AI assistant to the plan in FOLDER: an MCP server on stdin and "
        "stdout, started by the assistant, e.g. 'claude mcp add planner -- planner mcp' in "
        "the plan folder. It uses the folder's running planner service (the one 'planner "
        "view' runs), or starts it in the background, and relays the assistant's messages to "
        "it. It stops when the assistant closes stdin; the service keeps running and stops "
        "by itself once idle.",
    )
    mcp.add_argument("folder", nargs="?", default=".", help="plan folder (default: current)")
    mcp.add_argument(
        "--port",
        type=int,
        default=None,
        help="port for a service it starts (default: as 'planner view', 8765 or a free one)",
    )
    mcp.add_argument(
        "--no-start",
        action="store_true",
        help="only connect to a running service; never start one",
    )
    mcp.add_argument(
        "--start-timeout",
        type=float,
        default=30.0,
        metavar="SECONDS",
        help="how long to wait for a service it starts (default: 30)",
    )
    mcp.set_defaults(func=_mcp)

    edit = sub.add_parser(
        "edit",
        help="edit requirements.yaml and register.yaml (13 operations)",
        description="Run one edit operation on the requirements and the register of a plan "
        "folder, with the same checks as the viewer; files are written atomically.",
        epilog=_EDIT_EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    edit.add_argument("folder", help="plan folder")
    operations = edit.add_subparsers(
        dest="operation", metavar="OPERATION", title="operations", required=True
    )
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--json", action="store_true", help="print the answer as JSON")
    common.add_argument(
        "--lock-timeout", type=float, default=30.0, metavar="SECONDS", help=_LOCK_OPTION_HELP
    )
    for name, text, add_arguments, build in _OPERATIONS:
        op = operations.add_parser(
            name,
            help=text,
            description=text[0].upper() + text[1:] + ".",
            parents=[common],
            epilog=_EDIT_EPILOG,
            formatter_class=argparse.RawDescriptionHelpFormatter,
        )
        add_arguments(op)
        op.set_defaults(func=_edit, build=build)

    migrate = sub.add_parser(
        "migrate",
        help="convert a plan of the old layout (format 0.1) to format 0.2",
        description="Convert requirements/L*.md into requirements.yaml and register.yaml, drop "
        "the Parent(s) fields and the tasks' requirements lists (listed), and set format 0.2. "
        "Does nothing on a plan that is already converted.",
    )
    migrate.add_argument("folder", nargs="?", default=".", help="plan folder (default: current)")
    migrate.add_argument(
        "--lock-timeout", type=float, default=30.0, metavar="SECONDS", help=_LOCK_OPTION_HELP
    )
    migrate.set_defaults(func=_migrate)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Run the command line; returns the exit code."""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            with contextlib.suppress(ValueError, OSError):
                reconfigure(errors="replace")
    parser = _parser()
    args = parser.parse_args(argv)
    if not getattr(args, "func", None):
        return _start(parser)
    code: int = args.func(args)
    return code
