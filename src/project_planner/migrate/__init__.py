"""``planner migrate``: convert a plan folder of the old layout (format 0.1) to format 0.2 (D53).

What it does (reference section 10, "Old layout"):

* ``requirements/L*.md`` become ``requirements.yaml``, in canonical block style, from the
  records the loader reads (``Type`` -> ``requirement_type``, the level from the file name,
  ``Source`` / ``Proposed by`` / ``Confirmed by`` -> ``provenance``, ``asm`` blocks ->
  ``kind: assumption``, every other field kept under its lower-case name);
* ``register.yaml`` is created with one unindented ``{req: ID}`` row per record, in reading
  order;
* the level files are removed, and the ``requirements/`` folder when nothing else is left in it;
* ``Parent(s)`` fields and tasks' ``requirements`` lists (and their provenance) are dropped, and
  listed; only those lines of ``wbs/*.yaml`` (and ``plan.yaml``) change;
* ``format`` in ``plan.yaml`` becomes ``"0.2"``; only that value changes.

It is idempotent: a plan already at 0.2 without level files is reported and left alone. It
refuses, changing nothing, when ``requirements.yaml`` or ``register.yaml`` already exists next to
level files, when a level file has a block the loader cannot use (it would be lost), or when a
file to change is not readable YAML.

API::

    migration = plan_migration(folder)      # reads only; never raises for a plan's content
    if migration.status == "migrated":
        run_migration(migration)            # writes atomically; FileLocked after 30 s

The CLI (:mod:`project_planner.cli`) prints :attr:`Migration.report`.
"""

from __future__ import annotations

import contextlib
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

from project_planner.edits._io import (
    LOCK_RETRY_SECONDS,
    FileLocked,
    read_bytes,
    remove_file,
    write_atomically,
)
from project_planner.edits._text import first_line_ending
from project_planner.migrate._render import MigrationError, render_register, render_requirements
from project_planner.migrate._text import Dropped, set_format, strip_links
from project_planner.planfiles import load_folder, plan_file_paths
from project_planner.planfiles.fingerprint import split_lines
from project_planner.planfiles.legacy_requirements import level_file_paths
from project_planner.planfiles.model import (
    FORMAT_VERSION,
    OLDER_FORMAT_VERSIONS,
    PLAN_FILE,
    REGISTER_FILE,
    REQUIREMENTS_DIR,
    REQUIREMENTS_FILE,
    LoadedPlan,
    Problem,
    ProblemCode,
)

__all__ = [
    "FileLocked",
    "Migration",
    "MigrationError",
    "plan_migration",
    "run_migration",
]

# Problems of the level files that are not a loss: the conversion handles them.
_HARMLESS = frozenset(
    {ProblemCode.REQ_LEGACY_LEVEL_FILES, ProblemCode.REQ_TYPE_RENAMED, ProblemCode.LINK_NOT_USED}
)


@dataclass
class Migration:
    """What ``planner migrate`` found and what it will change.

    Attributes:
        folder: The plan folder.
        status: ``"migrated"`` (changes to run), ``"unchanged"`` (nothing to migrate) or
            ``"refused"`` (changing nothing, see ``message``).
        message: The reason, for ``unchanged`` and ``refused``.
        writes: ``(relative name, new bytes)`` of the files to write, in order.
        removes: Files to remove (the level files), relative names.
        remove_dir: The folder to remove when empty after that (``requirements``), or ``None``.
        converted: Lines describing what was converted.
        dropped: Lines describing each link dropped (``Parent(s)`` and task ``requirements``).
        notes: Other remarks.
    """

    folder: Path
    status: Literal["migrated", "unchanged", "refused"]
    message: str = ""
    writes: list[tuple[str, bytes]] = field(default_factory=list)
    removes: list[str] = field(default_factory=list)
    remove_dir: str | None = None
    converted: list[str] = field(default_factory=list)
    dropped: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    @property
    def report(self) -> str:
        """The text ``planner migrate`` prints."""
        if self.status != "migrated":
            return self.message
        lines = [f"Migrated {self.folder} to format {FORMAT_VERSION}."]
        lines += ["", "Converted:"] + [f"  {c}" for c in self.converted]
        lines += ["", f"Dropped ({len(self.dropped)}; the format has no links any more, D48, D49):"]
        lines += [f"  {d}" for d in self.dropped] or ["  nothing"]
        changed = [name for name, _ in self.writes]
        lines += ["", "Written: " + ", ".join(changed)]
        if self.removes:
            lines.append("Removed: " + ", ".join(self.removes))
        lines += [f"Note: {n}" for n in self.notes]
        lines += ["", f"Run: planner check {self.folder}"]
        return "\n".join(lines)


def _refuse(folder: Path, message: str) -> Migration:
    return Migration(folder, "refused", f"planner migrate: {message} Nothing was changed.")


def _decode(rel: str, data: bytes) -> str:
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise MigrationError(f"{rel} is not UTF-8 text; fix it first.") from exc


def _levels_lost(plan: LoadedPlan, levels: list[str]) -> list[Problem]:
    """Problems of the level files that mean a block is not converted."""
    return [
        p
        for p in plan.problems
        if p.file in levels and p.code not in _HARMLESS and (p.is_error or p.fallback is not None)
    ]


def _parent_links(plan: LoadedPlan, folder: Path, levels: list[str]) -> list[str]:
    """One line per ``Parent(s)`` link of the level files that is dropped."""
    lines_of: dict[str, list[str]] = {}
    out: list[str] = []
    for p in plan.problems:
        if p.code != ProblemCode.LINK_NOT_USED or p.file not in levels or p.line is None:
            continue
        if p.file not in lines_of:
            data = read_bytes(folder / p.file)
            lines_of[p.file] = split_lines(data.decode("utf-8-sig")) if data else []
        lines = lines_of[p.file]
        text = lines[p.line - 1].strip() if 0 < p.line <= len(lines) else p.field or "link"
        out.append(f"{p.file}:{p.line}: {p.item_id}: {text}")
    return out


def plan_migration(folder: str | os.PathLike[str]) -> Migration:
    """Work out what migrating ``folder`` changes. Reads files; writes nothing.

    Returns:
        A :class:`Migration`: ``migrated`` with the changes to run, ``unchanged`` when the
        plan has nothing to migrate, or ``refused`` with the reason.
    """
    root = Path(folder)
    try:
        return _plan(root)
    except MigrationError as exc:
        return _refuse(root, f"{exc}")


def _plan(root: Path) -> Migration:
    if not (root / PLAN_FILE).is_file():
        return _refuse(root, f"{root} holds no {PLAN_FILE}.")
    levels = level_file_paths(root)
    plan = load_folder(root)
    version = plan.format_version
    older = version in OLDER_FORMAT_VERSIONS
    if not levels and not older:
        leftover = sum(
            1
            for p in plan.problems
            if p.code == ProblemCode.LINK_NOT_USED and p.field == "requirements"
        )
        text = (
            f"planner migrate: {root} is already at format {version or FORMAT_VERSION} and "
            f"has no {REQUIREMENTS_DIR}/L*.md files: nothing to migrate."
        )
        if leftover:
            text += (
                f" ({leftover} task `requirements` list(s) are still written and ignored; "
                f"remove them by hand.)"
            )
        return Migration(root, "unchanged", text)
    if version is not None and version != FORMAT_VERSION and not older:
        return _refuse(root, f"format {version!r} is not a version this toolkit migrates from.")
    if levels:
        for name in (REQUIREMENTS_FILE, REGISTER_FILE):
            if (root / name).exists():
                return _refuse(
                    root,
                    f"{name} already exists next to {REQUIREMENTS_DIR}/L*.md files; "
                    f"remove one of them first.",
                )
        lost = _levels_lost(plan, levels)
        if lost:
            detail = "".join(f"\n  {p.file}:{p.line}: {p.code}: {p.message}" for p in lost)
            return _refuse(
                root,
                f"{len(lost)} block(s) of the level files cannot be converted and would be "
                f"lost; fix them first:{detail}\n",
            )

    migration = Migration(root, "migrated")
    plan_text = _decode(PLAN_FILE, _read(root, PLAN_FILE))
    newline = first_line_ending(plan_text) or "\n"

    # 1. requirements.yaml and register.yaml
    records = [r for r in plan.requirement_records if r.location.file in levels]
    if levels:
        migration.writes.append(
            (REQUIREMENTS_FILE, render_requirements(records, newline).encode("utf-8"))
        )
        migration.writes.append((REGISTER_FILE, render_register(records, newline).encode("utf-8")))
        for rel in levels:
            ids = [r.id for r in records if r.location.file == rel]
            migration.converted.append(
                f"{rel}: {len(ids)} record(s) -> {REQUIREMENTS_FILE} ({', '.join(ids)})"
            )
        migration.converted.append(
            "fields: Type -> requirement_type; level from the file name; Source / Proposed by / "
            "Confirmed by -> provenance; asm blocks -> kind: assumption; other fields kept"
        )
        migration.converted.append(
            f"{REGISTER_FILE}: {len(records)} row(s), one {{req: ID}} per record, in reading order"
        )
        migration.dropped += _parent_links(plan, root, levels)
        migration.removes = list(levels)
        migration.remove_dir = REQUIREMENTS_DIR

    # 2. the task links (and their provenance) in wbs/*.yaml and plan.yaml
    new_plan_text = plan_text
    task_links = 0
    for rel in plan_file_paths(root):
        if not (rel == PLAN_FILE or (rel.startswith("wbs/") and rel.endswith(".yaml"))):
            continue
        text = plan_text if rel == PLAN_FILE else _decode(rel, _read(root, rel))
        new_text, dropped = strip_links(rel, text, plan_file=rel == PLAN_FILE)
        if not dropped:
            continue
        migration.dropped += [str(d) for d in sorted(dropped, key=_by_line)]
        task_links += len(dropped)
        if rel == PLAN_FILE:
            new_plan_text = new_text
        else:
            migration.writes.append((rel, new_text.encode("utf-8")))
    if task_links:
        migration.converted.append(
            f"task links: {task_links} `requirements` entr(ies) removed from the WBS files"
        )

    # 3. format: "0.2", last (plan.yaml)
    if version != FORMAT_VERSION:
        new_plan_text = set_format(new_plan_text, FORMAT_VERSION)
        migration.converted.append(
            f'{PLAN_FILE}: format "{version or "(none)"}" -> "{FORMAT_VERSION}"'
        )
    if new_plan_text != plan_text:
        migration.writes.append((PLAN_FILE, new_plan_text.encode("utf-8")))
    return migration


def _by_line(d: Dropped) -> int:
    return d.line


def _read(root: Path, rel: str) -> bytes:
    data = read_bytes(root / rel)
    if data is None:
        raise MigrationError(f"{rel} disappeared while it was read.")
    return data


def run_migration(migration: Migration, *, retry_for: float = LOCK_RETRY_SECONDS) -> None:
    """Carry out a ``migrated`` :class:`Migration`.

    The new files are written first (``plan.yaml`` last, so the format version only changes
    when everything else is done), then the level files and the empty ``requirements/`` folder
    are removed. Each file is written atomically (see :mod:`project_planner.edits._io`).

    Raises:
        FileLocked: a file stayed locked for ``retry_for`` seconds.
        OSError: any other failure; files written before it stay written.
    """
    if migration.status != "migrated":
        raise ValueError("only a 'migrated' Migration can be run")
    root = migration.folder
    order = [w for w in migration.writes if w[0] != PLAN_FILE]
    for name, data in order:
        write_atomically(root / name, data, retry_for=retry_for)
    for rel in migration.removes:
        remove_file(root / rel, retry_for=retry_for)
    if migration.remove_dir is not None:
        with contextlib.suppress(OSError):
            (root / migration.remove_dir).rmdir()  # only when empty
    for name, data in migration.writes:
        if name == PLAN_FILE:
            write_atomically(root / name, data, retry_for=retry_for)
