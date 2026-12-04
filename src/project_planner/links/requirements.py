"""Requirements: read with ReqViewer, link tasks to them, find the coverage gaps.

Requirements are Markdown level files (``requirements/L0.md``, ``L1.md`` ...) in the format
of ``truffio/ReqViewer`` (D36). They are read **with ReqViewer used as a library**
(``reqviewer.graph.build`` and the default ``reqviewer.config.Config``), so the toolkit and
ReqViewer always agree on what a record is and on what is wrong with the files.

Two steps:

* :func:`read_requirements` turns a plan folder into
  :class:`~project_planner.planfiles.model.RequirementRecord` values and the problems
  ReqViewer found (format findings, unknown parents, duplicate IDs).
* :func:`attach_requirements` resolves the ``requirements:`` links written on tasks and
  milestones, reports unknown IDs, and computes the traceability gaps of B08.

Coverage rules (B08, ``contract/snapshot.schema.json``):

* A **requirement is uncovered** when it has no child requirement and no task or milestone
  implements it directly. Assumptions are never uncovered. Uncovered requirements are
  *flagged*, not problems.
* A **task without a requirement** is informational only (a waiting task is fine). Only
  tasks are listed, not groups or milestones.
* The wording of a requirement is never judged.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

from reqviewer import graph as _rv_graph  # type: ignore[import-untyped]
from reqviewer.config import Config as _RvConfig  # type: ignore[import-untyped]

from project_planner.engine.errors import Severity
from project_planner.engine.frozen import ReadOnlyMap
from project_planner.links._report import merge_problems
from project_planner.planfiles.model import (
    REQUIREMENTS_DIR,
    Fallback,
    LoadedPlan,
    Problem,
    ProblemCode,
    Provenance,
    ProvenanceKind,
    RequirementKind,
    RequirementRecord,
    SourceLocation,
    WbsItemKind,
)

__all__ = [
    "REQUIREMENTS_FORMAT",
    "REQUIREMENTS_SELF_PARENT",
    "RequirementLinks",
    "RequirementNode",
    "attach_requirements",
    "read_requirements",
    "reqviewer_findings",
]

REQUIREMENTS_FORMAT = "REQUIREMENTS_FORMAT"
"""Problem code: a requirement file does not follow the ReqViewer format (ReqViewer ``FORMAT``)."""
REQUIREMENTS_SELF_PARENT = "REQUIREMENTS_SELF_PARENT"
"""Problem code: a requirement lists itself as its own parent (warning)."""

_LEVEL_GLOB = f"{REQUIREMENTS_DIR}/L*.md"
_WHERE_RE = re.compile(r"^(?P<file>[^\s:][^:]*?):(?P<line>\d+): (?P<text>.*)$", re.DOTALL)


# =============================================================================
# Reading with ReqViewer
# =============================================================================


def _has_level_files(folder: Path) -> bool:
    return any(p.is_file() for p in folder.glob(_LEVEL_GLOB))


def _build(folder: Path) -> dict[str, Any]:
    """Run ReqViewer's graph builder on a plan folder with its default configuration.

    The default configuration (level files ``requirements/L*.md``, ``req`` and ``asm``
    fences, ``Parent(s)`` links) is the format of the plan folder; a ``reqviewer.toml`` in the
    folder is deliberately not read, so the result never depends on it.
    """
    data: dict[str, Any] = _rv_graph.build(folder, _RvConfig())
    return data


def reqviewer_findings(folder: str | Path) -> dict[str, list[dict[str, str]]]:
    """Every finding ReqViewer reports for a plan folder, as ReqViewer gives them.

    Maps an item ID (``""`` for findings not tied to a record) to its findings, each with
    ``severity`` (``error`` or ``warning``), ``code`` and ``message``. Empty when the
    requirements are well formed or when the folder has no level files.
    """
    root = Path(folder)
    if not _has_level_files(root):
        return {}
    findings: dict[str, list[dict[str, str]]] = _build(root)["findings"]
    return findings


def _provenance(fields: Mapping[str, str]) -> Provenance | None:
    """Confirmed by wins, then a non-empty Source, then Proposed by."""
    source = fields.get("Source", "").strip()
    confirmed = fields.get("Confirmed by", "").strip()
    proposed = fields.get("Proposed by", "").strip()
    if confirmed:
        return Provenance(ProvenanceKind.CONFIRMED, ref=source or None, by=confirmed)
    if source:
        return Provenance(ProvenanceKind.SOURCE, ref=source)
    if proposed:
        return Provenance(ProvenanceKind.PROPOSED, by=proposed)
    return None


def _record(node: Mapping[str, Any], parents: tuple[str, ...]) -> RequirementRecord:
    fields: dict[str, str] = dict(node["fields"])
    return RequirementRecord(
        id=node["id"],
        kind=RequirementKind(node["kind"]),
        level=node["level"],
        location=SourceLocation(node["file"], node["line"] or None),
        statement=node["title"],
        section=node["section"],
        type=(node.get("type") or "").strip() or None,
        parent_ids=parents,
        status=(node["status"] or "").strip() or None,
        provenance=_provenance(fields),
        fields=fields,
    )


def _finding_problem(item: str, finding: Mapping[str, str], known_ids: set[str]) -> Problem:
    message = finding["message"]
    where = _WHERE_RE.match(message)
    file, line, text = ("", None, message)
    if where:
        file, line, text = where["file"], int(where["line"]) or None, where["text"]
    severity = Severity.ERROR if finding["severity"] == "error" else Severity.WARNING
    code = finding["code"]
    field_name: str | None = None
    fallback: Fallback | None = None
    expected: str | None = None
    if code == "DUPLICATE_ID":
        out, field_name, fallback = ProblemCode.DUPLICATE_ID.value, "ID", Fallback.LEFT_OUT
        expected = "an ID used by one record only"
    elif code == "UNKNOWN_PARENT":
        out, field_name = ProblemCode.UNKNOWN_REF.value, "Parent(s)"
        expected = "the ID of a record in requirements/L*.md"
    elif code == "DANGLING_REF":
        out = ProblemCode.UNKNOWN_REF.value
        expected = "the ID of a record in requirements/L*.md"
    elif code == "SELF_PARENT":
        out, field_name = REQUIREMENTS_SELF_PARENT, "Parent(s)"
    else:
        out = REQUIREMENTS_FORMAT
        if "has no ID" in text:
            fallback = Fallback.LEFT_OUT
            expected = "an ID field in every req and asm block"
    if item and item not in known_ids:
        item = ""
    return Problem(
        file=file or REQUIREMENTS_DIR,
        line=line,
        item_id=item or None,
        field=field_name,
        code=out,
        message=text,
        expected=expected,
        fallback=fallback,
        severity=severity,
    )


def read_requirements(
    folder: str | Path,
) -> tuple[tuple[RequirementRecord, ...], tuple[Problem, ...]]:
    """Read ``<folder>/requirements/L*.md`` with ReqViewer.

    Args:
        folder: The plan folder (the folder holding ``plan.yaml``), not the ``requirements``
            sub-folder.

    Returns:
        ``(records, problems)``. Records are requirements (``req``) and assumptions (``asm``)
        in ReqViewer's order: levels in natural order (L0, L1 ... L10), each file in order.
        A record that repeats an earlier ID is left out and reported (``DUPLICATE_ID``).
        Problems carry file and line; ReqViewer's findings keep their severity. A folder
        without level files gives ``((), ())``: requirements are optional.
    """
    root = Path(folder)
    if not _has_level_files(root):
        return (), ()
    data = _build(root)

    parents_of: dict[str, list[str]] = {}
    for edge in data["edges"]:
        if edge["kind"] == "parent":
            parents_of.setdefault(edge["to"], []).append(edge["from"])

    records = tuple(
        _record(node, tuple(parents_of.get(node["id"], ())))
        for node in data["nodes"]
        if node["kind"] in ("req", "asm")
    )
    known = {r.id for r in records}
    problems = tuple(
        _finding_problem(item, finding, known)
        for item, findings in data["findings"].items()
        for finding in findings
    )
    return records, tuple(sorted(problems, key=Problem.sort_key))


# =============================================================================
# Links and coverage
# =============================================================================


@dataclass(frozen=True, slots=True)
class RequirementNode:
    """One requirement record with its place in the tree and its implementing work.

    Attributes:
        record: The record as read.
        depth: 0 for a root (no known parent), 1 below it ...; the tree is shown in
            :attr:`RequirementLinks.nodes` order.
        children: IDs of records naming this one in ``Parent(s)``, in file order.
        tasks: IDs of the tasks and milestones that list this requirement, in WBS order.
        uncovered: True for a requirement with no child requirement and no implementing task.
            Never true for an assumption.
    """

    record: RequirementRecord
    depth: int
    children: tuple[str, ...]
    tasks: tuple[str, ...]
    uncovered: bool

    @property
    def id(self) -> str:
        """The record ID."""
        return self.record.id

    @property
    def source(self) -> str | None:
        """The ``Source`` field as written (``"brief.md §2"``), or ``None``."""
        return self.record.fields.get("Source", "").strip() or None


@dataclass(frozen=True, slots=True)
class RequirementLinks:
    """Result of :func:`attach_requirements`.

    Attributes:
        plan: The plan with ``requirements`` set to the records read and the new problems
            added to ``problems`` (a plan is never changed in place).
        nodes: Every record in tree display order: depth-first from the roots, roots and
            children in file order; each record once.
        task_requirements: Task or milestone ID -> the requirement IDs of its links that
            exist (written order, duplicates removed). Unknown links are left out and
            reported. Items without links are absent.
        tasks_without_requirement: Task IDs (not groups, not milestones) with no usable
            requirement link, in WBS order. Informational only.
        uncovered: IDs of the uncovered requirements, in tree order.
        problems: The problems added by this step (reading and linking).
    """

    plan: LoadedPlan
    nodes: tuple[RequirementNode, ...]
    task_requirements: Mapping[str, tuple[str, ...]] = field(default_factory=ReadOnlyMap)
    tasks_without_requirement: tuple[str, ...] = ()
    uncovered: tuple[str, ...] = ()
    problems: tuple[Problem, ...] = ()

    def node(self, requirement_id: str) -> RequirementNode | None:
        """The node of a requirement ID, or ``None``."""
        for n in self.nodes:
            if n.record.id == requirement_id:
                return n
        return None


def _tree_order(records: Sequence[RequirementRecord]) -> list[tuple[RequirementRecord, int]]:
    by_id = {r.id: r for r in records}
    children: dict[str, list[RequirementRecord]] = {}
    roots: list[RequirementRecord] = []
    for r in records:
        known = [p for p in r.parent_ids if p in by_id and p != r.id]
        if not known:
            roots.append(r)
        for p in known:
            children.setdefault(p, []).append(r)
    out: list[tuple[RequirementRecord, int]] = []
    seen: set[str] = set()

    def visit(root: RequirementRecord, depth: int) -> None:
        stack = [(root, depth)]
        while stack:
            rec, d = stack.pop()
            if rec.id in seen:
                continue
            seen.add(rec.id)
            out.append((rec, d))
            stack.extend((c, d + 1) for c in reversed(children.get(rec.id, ())))

    for root in roots:
        visit(root, 0)
    for r in records:  # records only reachable through a parent loop
        visit(r, 0)
    return out


def attach_requirements(
    plan: LoadedPlan,
    folder: str | Path | None = None,
    *,
    records: Iterable[RequirementRecord] | None = None,
    read_problems: Iterable[Problem] = (),
) -> RequirementLinks:
    """Read the requirements, resolve task links and compute the coverage.

    Args:
        plan: The loaded plan.
        folder: Plan folder to read requirements from; default ``plan.folder``.
        records: Records to use instead of reading files (tests, callers that read already).
        read_problems: Problems that came with ``records``.

    Returns:
        :class:`RequirementLinks`. Problems added: ReqViewer's findings, and for every
        ``requirements:`` link on a task or milestone to an ID that is not a requirement
        record, an ``UNKNOWN_REF`` problem (file and line of the item, item, field
        ``requirements``; the link is left out); a link to an assumption is a
        ``WRONG_REF_KIND`` problem (left out). Nothing is judged about wording.
    """
    if records is None:
        records_t, read_problems_t = read_requirements(plan.folder if folder is None else folder)
    else:
        records_t, read_problems_t = tuple(records), tuple(read_problems)

    by_id = {r.id: r for r in records_t}
    new: list[tuple[Problem, str | None]] = [(p, None) for p in read_problems_t]

    task_requirements: dict[str, tuple[str, ...]] = {}
    implementing: dict[str, list[str]] = {}
    without: list[str] = []
    for node in plan.project.wbs_order():
        info = plan.wbs.get(node.id)
        if info is None or info.kind not in (WbsItemKind.TASK, WbsItemKind.MILESTONE):
            continue
        usable: list[str] = []
        for rid in info.requirement_ids:
            record = by_id.get(rid)
            if record is None:
                new.append(
                    (
                        Problem(
                            file=info.location.file,
                            line=info.location.line,
                            item_id=info.id,
                            field="requirements",
                            code=ProblemCode.UNKNOWN_REF.value,
                            message=f"{info.kind.value} {info.id} lists requirement {rid}, "
                            f"which no record in {_LEVEL_GLOB} defines",
                            expected=f"the ID of a requirement record in {_LEVEL_GLOB}",
                            fallback=Fallback.LEFT_OUT,
                        ),
                        rid,
                    )
                )
            elif record.kind is not RequirementKind.REQ:
                new.append(
                    (
                        Problem(
                            file=info.location.file,
                            line=info.location.line,
                            item_id=info.id,
                            field="requirements",
                            code=ProblemCode.WRONG_REF_KIND.value,
                            message=f"{info.kind.value} {info.id} lists {rid}, which is an "
                            f"assumption, not a requirement",
                            expected="the ID of a requirement (a req block)",
                            fallback=Fallback.LEFT_OUT,
                        ),
                        rid,
                    )
                )
            else:
                usable.append(rid)
                implementing.setdefault(rid, []).append(info.id)
        if usable:
            task_requirements[info.id] = tuple(usable)
        elif info.kind is WbsItemKind.TASK:
            without.append(info.id)

    ordered = _tree_order(records_t)
    child_ids: dict[str, list[str]] = {r.id: [] for r in records_t}
    for r in records_t:
        for p in dict.fromkeys(r.parent_ids):
            if p in child_ids and p != r.id:
                child_ids[p].append(r.id)

    nodes: list[RequirementNode] = []
    for rec, depth in ordered:
        tasks = tuple(implementing.get(rec.id, ()))
        has_req_child = any(by_id[c].kind is RequirementKind.REQ for c in child_ids[rec.id])
        nodes.append(
            RequirementNode(
                record=rec,
                depth=depth,
                children=tuple(child_ids[rec.id]),
                tasks=tasks,
                uncovered=rec.kind is RequirementKind.REQ and not has_req_child and not tasks,
            )
        )

    new_plan, added = merge_problems(replace(plan, requirements=records_t), new)
    return RequirementLinks(
        plan=new_plan,
        nodes=tuple(nodes),
        task_requirements=ReadOnlyMap(task_requirements),
        tasks_without_requirement=tuple(without),
        uncovered=tuple(n.record.id for n in nodes if n.uncovered),
        problems=added,
    )
