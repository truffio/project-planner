"""The ``planner`` command line: ``planner check`` and ``planner view``.

``planner check [FOLDER]`` lists every problem in a plan folder in one pass (for agents and
people); ``planner view [FOLDER]`` serves the live viewer on localhost.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import sys
from collections.abc import Sequence
from pathlib import Path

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


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="planner", description="Check and view project plans kept as YAML files."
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
        description="Serve the live viewer on this computer; Ctrl+C stops it.",
    )
    view.add_argument("folder", nargs="?", default=".", help="plan folder (default: current)")
    view.add_argument("--port", type=int, default=8765, help="port (default: 8765)")
    view.add_argument("--no-browser", action="store_true", help="do not open the browser")
    view.set_defaults(func=_view)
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
        parser.print_help()
        return 2
    code: int = args.func(args)
    return code
