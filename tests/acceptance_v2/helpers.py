"""Helpers for the v2 acceptance suite (T18, #147).

Everything goes through the public entry points of the plan-file toolkit:
:func:`project_planner.planfiles.load_folder` / :func:`~project_planner.planfiles.check_folder`
and :func:`project_planner.snapshot.build_snapshot`. Fixtures in ``tests/fixtures/plans`` are
never edited in place: tests copy them to a temporary folder first.
"""

from __future__ import annotations

import copy
import datetime as dt
import json
import os
import shutil
import subprocess
import sys
from collections.abc import Callable, Iterable, Mapping
from decimal import Decimal
from pathlib import Path
from typing import Any

import yaml

from project_planner.planfiles import check_folder
from project_planner.planfiles.model import Problem
from project_planner.snapshot import build_snapshot

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "src"
PLANS = ROOT / "tests" / "fixtures" / "plans"

D = Decimal

# --------------------------------------------------------------------------- folders


def fixture(name: str) -> Path:
    """The read-only fixture folder ``name`` (``"calc/A01"``)."""
    path = PLANS / name
    assert path.is_dir(), f"no fixture {name}"
    return path


def copy_fixture(name: str, tmp_path: Path, as_name: str | None = None) -> Path:
    """A writable copy of fixture ``name`` in ``tmp_path``."""
    dst = tmp_path / (as_name or name.replace("/", "_"))
    shutil.copytree(fixture(name), dst)
    return dst


def edit_text(folder: Path, rel: str, old: str, new: str, count: int = 1) -> None:
    """Replace ``old`` by ``new`` (``count`` times) in ``folder/rel``, keeping its line endings."""
    path = folder / rel
    raw = path.read_bytes().decode("utf-8")
    if "\r\n" in raw:
        old, new = old.replace("\n", "\r\n"), new.replace("\n", "\r\n")
    assert old in raw, f"{old!r} not found in {rel}"
    path.write_bytes(raw.replace(old, new, count).encode("utf-8"))


def read_yaml(path: Path) -> Any:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def write_yaml(path: Path, data: Any, **kwargs: Any) -> None:
    kwargs.setdefault("sort_keys", False)
    kwargs.setdefault("allow_unicode", True)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(yaml.safe_dump(data, **kwargs).encode("utf-8"))


def edit_yaml(folder: Path, rel: str, change: Callable[[Any], None]) -> None:
    """Load ``folder/rel``, let ``change`` modify it in place, write it back."""
    data = read_yaml(folder / rel)
    change(data)
    write_yaml(folder / rel, data)


def find_item(items: Iterable[Any], item_id: str) -> Any:
    """The WBS item ``item_id`` in a (nested) list of YAML items, or ``KeyError``."""
    for item in items:
        if item.get("id") == item_id:
            return item
        found = _maybe(item.get("items") or [], item_id)
        if found is not None:
            return found
    raise KeyError(item_id)


def _maybe(items: Iterable[Any], item_id: str) -> Any:
    try:
        return find_item(items, item_id)
    except KeyError:
        return None


def write_plan(
    folder: Path,
    wbs: list[dict[str, Any]],
    *,
    people: list[dict[str, Any]] | None = None,
    calendar: dict[str, Any] | None = None,
    project: dict[str, Any] | None = None,
    extra: dict[str, Any] | None = None,
) -> Path:
    """Write a small ``plan.yaml`` (a snippet plan) into ``folder`` and return the folder."""
    plan: dict[str, Any] = {
        "format": "0.2",
        "project": {
            "id": "SNIP",
            "name": "Snippet",
            "start": dt.date(2026, 10, 5),
            **(project or {}),
        },
    }
    if calendar is not None:
        plan["calendar"] = calendar
    if people is not None:
        plan["people"] = people
    plan["wbs"] = wbs
    plan.update(extra or {})
    write_yaml(folder / "plan.yaml", plan)
    return folder


# --------------------------------------------------------------------------- results


def build(folder: Path | str) -> dict[str, Any]:
    """The snapshot of a folder or of a fixture name."""
    path = folder if isinstance(folder, Path) else fixture(folder)
    return build_snapshot(path)  # type: ignore[return-value]


def check(folder: Path | str) -> list[Problem]:
    path = folder if isinstance(folder, Path) else fixture(folder)
    return sorted(check_folder(path), key=Problem.sort_key)


def key(problem: Problem) -> tuple[str, str | None, str | None]:
    """``(code, item, field)``: what identifies a problem across edits."""
    return (problem.code, problem.item_id, problem.field)


def keys(problems: Iterable[Problem]) -> list[tuple[str, str | None, str | None]]:
    return [key(p) for p in problems]


def row(snap: Mapping[str, Any], row_id: str) -> Any:
    for r in snap["rows"]:
        if r["id"] == row_id:
            return r
    raise KeyError(row_id)


def row_ids(snap: Mapping[str, Any]) -> list[str]:
    return [r["id"] for r in snap["rows"]]


def codes(flags: Iterable[Mapping[str, Any]] | None) -> list[str]:
    return [f["code"] for f in flags or []]


def person(snap: Mapping[str, Any], person_id: str) -> Any:
    for p in snap["people"]:
        if p["id"] == person_id:
            return p
    raise KeyError(person_id)


def person_loading(snap: Mapping[str, Any], person_id: str) -> Any:
    for p in snap["loading"]["people"]:
        if p["person"] == person_id:
            return p
    raise KeyError(person_id)


def dependency(snap: Mapping[str, Any], pred: str, succ: str) -> Any:
    for d in snap["dependencies"]:
        if d["pred"] == pred and d["succ"] == succ:
            return d
    raise KeyError((pred, succ))


def dates(snap: Mapping[str, Any], row_id: str) -> tuple[str | None, str | None]:
    r = row(snap, row_id)["results"]
    return r["start"], r["finish"]


def oct26(day: int, clock: str) -> str:
    """``oct26(5, "09:00")`` is ``"2026-10-05T09:00"``."""
    return f"2026-10-{day:02d}T{clock}"


def day_axis(snap: Mapping[str, Any]) -> list[str]:
    """The ISO dates of the snapshot's shared day axis."""
    cal = snap["calendar"]
    if not cal["start"]:
        return []
    start = dt.date.fromisoformat(cal["start"])
    end = dt.date.fromisoformat(cal["end"])
    return [(start + dt.timedelta(days=i)).isoformat() for i in range((end - start).days + 1)]


def by_day(snap: Mapping[str, Any], series: list[str | None]) -> dict[str, str | None]:
    """A daily series as ``{iso date: value}`` (``None`` on non-working dates)."""
    return dict(zip(day_axis(snap), series, strict=True))


def working_days(snap: Mapping[str, Any], series: list[str | None]) -> dict[str, Decimal]:
    """The working-day values of a daily series as Decimals."""
    return {d: Decimal(v) for d, v in by_day(snap, series).items() if v is not None}


def period_summary(
    snap: Mapping[str, Any], person_id: str, first: str, last: str
) -> dict[str, Decimal]:
    """Average, peak and assigned work of a person over ``first..last`` (inclusive).

    The contract's rules (contract/README.md, "Loading summaries"): *average* is the mean of
    ``avg`` over the working days of the period, *peak* the max of ``peak`` (or ``avg`` where
    ``peak`` is absent), *assigned work* the sum of ``avg / 100`` in person-days. Three separate
    figures.
    """
    p = person_loading(snap, person_id)
    avg = by_day(snap, p["avg"])
    peak = by_day(snap, p["peak"]) if "peak" in p else avg
    span = [d for d in avg if first <= d <= last and avg[d] is not None]
    assert span, f"no working day in {first}..{last}"
    values = [Decimal(avg[d]) for d in span]  # type: ignore[arg-type]
    return {
        "average": sum(values) / len(values),
        "peak": max(Decimal(peak[d] if peak[d] is not None else avg[d]) for d in span),  # type: ignore[arg-type]
        "assigned_days": sum(values) / 100,
    }


def strip_keys(data: Any, names: set[str]) -> Any:
    """A deep copy of ``data`` without the mapping keys in ``names``."""
    if isinstance(data, dict):
        return {k: strip_keys(v, names) for k, v in data.items() if k not in names}
    if isinstance(data, list):
        return [strip_keys(v, names) for v in data]
    return data


def calculated(snap: Mapping[str, Any], *, ignore_files: bool = False) -> dict[str, Any]:
    """Everything calculated in a snapshot: all of it except ``meta``.

    ``ignore_files`` also drops every ``file`` / ``files`` key (for plans laid out in other
    files). Edit fingerprints (``fingerprint``, ``calendar_fingerprint``) identify the text
    as written, not a result, and are always left out, as is ``in_git`` (a fact about
    where the folder sits, not a calculated result).
    """
    data = copy.deepcopy({k: v for k, v in snap.items() if k != "meta"})
    data = strip_keys(data, {"fingerprint", "calendar_fingerprint", "in_git"})
    if ignore_files:
        data = strip_keys(data, {"file", "files", "line"})
    return data  # type: ignore[no-any-return]


def snapshot_json(snap: Mapping[str, Any]) -> Any:
    """The snapshot as plain JSON data."""
    return json.loads(json.dumps(snap))


# --------------------------------------------------------------------------- rewriting


class _QuotingDumper(yaml.SafeDumper):
    """Dumps every text value double-quoted (numbers, dates and booleans stay bare)."""


def _quoted(dumper: yaml.SafeDumper, value: str) -> yaml.ScalarNode:
    return dumper.represent_scalar("tag:yaml.org,2002:str", value, style='"')


_QuotingDumper.add_representer(str, _quoted)


def _plan_yaml_files(folder: Path) -> list[Path]:
    names = ["plan.yaml", "backlog.yaml", "sprints.yaml"]
    files = [folder / n for n in names if (folder / n).is_file()]
    files += sorted((folder / "wbs").glob("*.yaml")) if (folder / "wbs").is_dir() else []
    return files


def rewrite_yaml(folder: Path, style: str) -> None:
    """Rewrite every plan YAML file with other key order, quoting, spacing and layout.

    The content is the same; only what the format leaves free changes:

    * ``block-sorted``: block style, keys in alphabetical order, 4-space indent, wide lines.
    * ``flow-quoted``: flow style, every text value double-quoted, keys in reverse order.
    * ``folded``: block style, keys sorted, and the ``wbs/*.yaml`` files folded into the ``wbs:``
      list of ``plan.yaml`` (same items, same order).
    """
    files = _plan_yaml_files(folder)
    loaded = {f: read_yaml(f) for f in files}

    def reverse(data: Any) -> Any:
        if isinstance(data, dict):
            return {k: reverse(v) for k, v in reversed(list(data.items()))}
        if isinstance(data, list):
            return [reverse(v) for v in data]
        return data

    if style == "folded":
        plan = loaded[folder / "plan.yaml"]
        wbs_files = [f for f in files if f.parent.name == "wbs"]
        assert "wbs" not in plan
        plan["wbs"] = [loaded[f] for f in wbs_files]
        for f in wbs_files:
            f.unlink()
        files = [f for f in files if f not in wbs_files]
        (folder / "wbs").rmdir()
    for f in files:
        data = loaded[f]
        if style in ("block-sorted", "folded"):
            write_yaml(f, data, sort_keys=True, indent=4, width=200, default_flow_style=False)
        elif style == "flow-quoted":
            text = yaml.dump(
                reverse(data),
                Dumper=_QuotingDumper,
                sort_keys=False,
                default_flow_style=True,
                width=10_000,
                allow_unicode=True,
            )
            f.write_bytes(text.encode("utf-8"))
        else:  # pragma: no cover
            raise AssertionError(style)


# --------------------------------------------------------------------------- git


def git_env(home: Path) -> dict[str, str]:
    """An environment for git that reads nothing from the real user's configuration."""
    env = dict(os.environ)
    env.update(
        HOME=str(home),
        USERPROFILE=str(home),
        XDG_CONFIG_HOME=str(home / "xdg"),
        GIT_CONFIG_GLOBAL=str(home / "gitconfig"),
        GIT_CONFIG_SYSTEM=os.devnull,
        GIT_AUTHOR_NAME="Test Author",
        GIT_AUTHOR_EMAIL="author@example.invalid",
        GIT_COMMITTER_NAME="Test Author",
        GIT_COMMITTER_EMAIL="author@example.invalid",
    )
    return env


def git(cwd: Path, home: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    """Run ``git`` in ``cwd`` with the isolated environment."""
    done = subprocess.run(
        ["git", *args],
        cwd=cwd,
        env=git_env(home),
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
        check=False,
    )
    if check and done.returncode != 0:
        raise AssertionError(f"git {' '.join(args)} failed: {done.stdout}\n{done.stderr}")
    return done


def init_repo(folder: Path, home: Path, branch: str = "main") -> None:
    """Make ``folder`` a Git repository with everything committed on ``branch``."""
    home.mkdir(parents=True, exist_ok=True)
    git(folder, home, "init", "-q", "-b", branch)
    git(folder, home, "config", "core.autocrlf", "false")
    git(folder, home, "add", "-A")
    git(folder, home, "commit", "-q", "-m", "plan")


def build_in_fresh_process(folder: Path, home: Path, cwd: Path) -> dict[str, Any]:
    """Build the snapshot of ``folder`` in a new interpreter: own cwd, own HOME, no caches."""
    home.mkdir(parents=True, exist_ok=True)
    cwd.mkdir(parents=True, exist_ok=True)
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith("PLANNER")}
    env.update(HOME=str(home), USERPROFILE=str(home), PYTHONIOENCODING="utf-8")
    code = (
        "import json, sys\n"
        "sys.path.insert(0, sys.argv[2])\n"
        "from project_planner.snapshot import build_snapshot\n"
        "sys.stdout.write(json.dumps(build_snapshot(sys.argv[1]), ensure_ascii=True))\n"
    )
    done = subprocess.run(
        [sys.executable, "-I", "-c", code, str(folder), str(SRC)],
        cwd=cwd,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=120,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)  # type: ignore[no-any-return]


# --------------------------------------------------------------------------- planner CLI (R12)


def planner(*args: str | Path, timeout: float = 120) -> subprocess.CompletedProcess[str]:
    """Run ``planner ARGS`` (``python -m project_planner``) in a new process; never raises.

    The process reads the toolkit from ``src``, and no ``PLANNER_*`` setting of the caller.
    """
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith("PLANNER")}
    env.update(PYTHONPATH=str(SRC), PYTHONIOENCODING="utf-8")
    return subprocess.run(
        [sys.executable, "-m", "project_planner", *map(str, args)],
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=timeout,
        check=False,
    )


def changed_lines(
    folder: Path, home: Path, rel: str, *, against: str = "HEAD"
) -> tuple[list[str], list[str]]:
    """``(removed, added)`` lines of the Git diff of ``folder/rel`` against ``against``.

    Read from ``git diff -U0``, so a comment or a blank line that moved or changed shows up too.
    """
    done = git(folder, home, "diff", "-U0", "--no-color", "--no-ext-diff", against, "--", rel)
    removed: list[str] = []
    added: list[str] = []
    for line in done.stdout.splitlines():
        if line.startswith(("+++", "---")):
            continue
        if line.startswith("-"):
            removed.append(line[1:])
        elif line.startswith("+"):
            added.append(line[1:])
    return removed, added
