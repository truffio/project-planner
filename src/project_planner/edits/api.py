"""The edit layer's entry points: :func:`apply_change` (every operation, and batches) and
:func:`apply` (the requirements and register operations on their two files).

``apply_change(files, request)`` takes the texts of every plan file (:class:`~project_planner.
edits.batch.PlanFiles`) and one request of ``contract/edit.schema.json``: any registered
operation, or a ``batch`` of them. It returns a :class:`ChangeResult`: the HTTP status and
answer body of the contract, the new texts, and the files to write in a safe order
(``None``: remove the file). Every operation is dispatched through the registry of
:mod:`project_planner.edits.batch` (see there how a module plugs in); this module registers the
requirements, register, calendar and people operations.

``apply(files, request)`` is the older entry point of the viewer's register edits: the texts of
``requirements.yaml`` and ``register.yaml`` (:class:`PlanTexts`) and one request; unchanged.
Both read and write nothing; see the package docstring for the rules.
"""

from __future__ import annotations

import copy
import datetime as dt
from collections import Counter
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any

import yaml

from project_planner.edits._ops import (
    LISTS_WRITTEN,
    OPERATIONS,
    Conflict,
    Outcome,
    Refused,
    Session,
    set_provenance,
)
from project_planner.edits._provenance import by_for, flow_text, provenance_entry
from project_planner.edits._records import Records, record_block_lines
from project_planner.edits._text import LineEdits
from project_planner.edits._validate import InvalidRequest, validate_request
from project_planner.edits._yaml import (
    Doc,
    NotReadable,
    get,
    inline,
    last_line,
    parse_doc,
    string_value,
)
from project_planner.edits.batch import (
    ID_KEYS,
    ROW_LISTS,
    Context,
    Label,
    LabelError,
    Operation,
    PlanFiles,
    Step,
    check_labels,
    follow_rows,
    merge_items,
    new_row_index,
    operation,
    operation_names,
    plan_edit_operation,
    register_operation,
    resolve_labels,
    row_items,
    safe_order,
    written_items,
)
from project_planner.edits.dependents import (
    DEPENDENTS,
    CannotRemove,
    after_delete,
    needs_confirmation,
)
from project_planner.edits.plan_settings import (
    PLAN_OPS,
    apply_plan_edit,
    calendar_fingerprint,
    person_fingerprints,
)
from project_planner.edits.sprints.schema import SPRINT_OPS  # M05
from project_planner.planfiles.model import (
    PLAN_FILE,
    REGISTER_FILE,
    REQUIREMENTS_FILE,
    REQUIREMENTS_OUTLINE,
    Outline,
    outline_named,
    outline_of_kind,
)

__all__ = [
    "ChangeResult",
    "EditResult",
    "PlanFiles",
    "PlanTexts",
    "apply",
    "apply_change",
    "decode",
    "encode",
]


@dataclass(frozen=True, slots=True)
class PlanTexts:
    """What the edit layer needs from a plan folder.

    Attributes:
        requirements: Text of ``requirements.yaml``, or ``None`` when the folder
            has none. Decode the file with :func:`decode` (UTF-8, BOM kept).
        register: Text of ``register.yaml``, or ``None`` when the folder has none.
        legacy: True when the folder still has ``requirements/L*.md`` level files
            (the old layout): every edit is refused with ``LEGACY_LAYOUT``.
        other_ids: Every other ID of the plan folder (WBS items, people...), so a
            new record never takes one of them (IDs are unique across the folder).
            Optional: records and retired IDs are always counted.
    """

    requirements: str | None = None
    register: str | None = None
    legacy: bool = False
    other_ids: frozenset[str] = field(default_factory=frozenset)


@dataclass(frozen=True, slots=True)
class EditResult:
    """The outcome of one edit.

    Attributes:
        status: HTTP status of the contract: 200 (done, or already done), 400
            (refused), 409 (conflict).
        answer: The answer body: ``EditOk``, ``EditProblemAnswer`` or
            ``EditConflictAnswer`` of ``contract/edit.schema.json``.
        texts: The texts after the edit (the input texts when nothing changes).
        writes: ``(file name, new text)`` of each file to write, in the order to
            write them: for a new requirement ``requirements.yaml`` first, for a
            deleted one ``register.yaml`` first, so a row never names a record
            that is not written yet. Empty when nothing changes.
    """

    status: int
    answer: dict[str, Any]
    texts: PlanTexts
    writes: tuple[tuple[str, str], ...] = ()

    @property
    def ok(self) -> bool:
        """True for a 200 answer."""
        return self.status == 200


def decode(data: bytes) -> str:
    """A plan file's bytes as text for :class:`PlanTexts` (UTF-8; a BOM is kept as U+FEFF).

    Raises:
        UnicodeDecodeError: if the file is not UTF-8.
    """
    return data.decode("utf-8")


def encode(text: str) -> bytes:
    """A text of :attr:`EditResult.writes` as the bytes to write (UTF-8, BOM kept)."""
    return text.encode("utf-8")


def _problem(files: PlanTexts, code: str, message: str) -> EditResult:
    return EditResult(400, {"problem": {"code": code, "message": message}}, files)


def apply(
    files: PlanTexts,
    request: Mapping[str, Any],
    *,
    author: str = "owner-viewer",
    today: dt.date | None = None,
) -> EditResult:
    """Apply one edit request to the texts of a plan's requirements and register.

    Args:
        files: The current texts (read just before, under the service's lock).
        request: One request of ``contract/edit.schema.json`` (``token`` is not
            checked here and may be left out).
        author: Who sends it; gives the ``by`` of an ``origin`` written (M16).
        today: The date written with an origin (default: today).

    Returns:
        The status, the answer and the new texts. Never raises for a bad request
        or an unreadable file (those are 400 answers); an exception means a bug.
    """
    try:
        op = validate_request(request)
    except InvalidRequest as exc:
        return _problem(files, "INVALID_REQUEST", str(exc))
    if op in PLAN_OPS:
        return _problem(
            files,
            "INVALID_REQUEST",
            f"{op} edits the calendar or the people: apply it with "
            "project_planner.edits.plan_settings.apply_plan_edit",
        )
    if op in SPRINT_OPS:  # M05
        return _problem(
            files,
            "INVALID_REQUEST",
            f"{op} edits sprints or the backlog: apply it with "
            "project_planner.edits.sprints.apply_sprint_edit",
        )
    if files.legacy:
        return _problem(
            files,
            "LEGACY_LAYOUT",
            "The requirements are still in requirements/L*.md files: run planner migrate "
            "before editing them.",
        )
    try:
        session = Session(files.requirements, files.register, files.other_ids)
        outline = _outline(session, request, op)
        if outline != session.outline:
            session = Session(files.requirements, files.register, files.other_ids, outline)
        session, request = _normalised(session, request, op)
    except NotReadable as exc:
        return _problem(files, "FILE_NOT_READABLE", f"{exc}. Fix the file first.")
    origin = request.get("origin")
    if isinstance(origin, Mapping):
        by = by_for(str(origin["kind"]), author)
        entry = provenance_entry(origin, by=by, on=today or dt.date.today())
        session.provenance = flow_text(entry)
    try:
        extra = OPERATIONS[op](session, request)
    except Refused as exc:
        return _problem(files, exc.code, exc.message)
    except Conflict as exc:
        body = {"item": exc.item, "yours": exc.yours, "theirs": exc.theirs}
        return EditResult(409, {"conflict": body}, files)
    if extra is None:
        return EditResult(200, {"ok": True}, files)
    outcome: Outcome = session.finish(extra)
    texts = PlanTexts(outcome.requirements, outcome.register, files.legacy, files.other_ids)
    result = EditResult(200, outcome.answer, texts, outcome.writes)
    if op == "set_field" and session.provenance is not None:
        result = _then_provenance(result, str(request["id"]), session.provenance)
    return result


def _outline(session: Session, request: Mapping[str, Any], op: str) -> str:
    """The outline an operation changes (#359, #363): a record's follows its kind (``sow`` items
    are in the statement of work, ``standard`` records in the industry standards); a row or column
    operation names it (``register``, default the requirements register)."""
    if op == "add_requirement":
        return outline_of_kind(str(request.get("kind"))).name
    if op == "change_kind":
        # a record named by its ID is in the outline of its kind; a title or note in the one named
        row = request.get("row")
        if isinstance(row, Mapping) and isinstance(row.get("id"), str):
            named = session.record(row["id"])
            if named is not None:
                return outline_of_kind(named.kind).name
    if op in ("set_field", "delete_requirement"):
        record = session.record(str(request.get("id")))
        return REQUIREMENTS_OUTLINE.name if record is None else outline_of_kind(record.kind).name
    return _outline_of_request(request).name


def _outline_of_request(request: Mapping[str, Any]) -> Outline:
    """The outline a row or column operation names (``register``; default the requirements)."""
    return outline_named(str(request.get("register", ""))) or REQUIREMENTS_OUTLINE


def _then_provenance(result: EditResult, record_id: str, provenance: str) -> EditResult:
    """``set_field`` with an origin: the record's provenance record becomes it, written
    after the field on the texts the field left (D59: the origin covers the whole record)."""
    texts = result.texts
    session = Session(texts.requirements, texts.register, texts.other_ids)
    session.provenance = provenance
    extra = set_provenance(session, record_id)
    if extra is None:
        return result
    outcome = session.finish(extra)
    if not outcome.writes:
        return result
    writes = dict(result.writes)
    order = [name for name, _ in result.writes]
    for name, text in outcome.writes:
        writes[name] = text
        if name not in order:
            order.append(name)
    answer = dict(result.answer)
    if "requirements" in outcome.answer:
        answer["requirements"] = outcome.answer["requirements"]
    new = PlanTexts(outcome.requirements, outcome.register, texts.legacy, texts.other_ids)
    return EditResult(200, answer, new, tuple((n, writes[n]) for n in order))


# ----------------------------------------------------------------------------
# Lists written in flow style
# ----------------------------------------------------------------------------


def _normalised(
    session: Session, request: Mapping[str, Any], op: str
) -> tuple[Session, Mapping[str, Any]]:
    """Rewrite non-empty flow-style lists the operation writes into block style.

    Items of a list written as ``rows: [{req: A}, {req: B}]`` share one line, so
    they cannot be changed one line at a time. Such a list (``rows``, ``columns``
    or ``requirements``) is first written one entry per line, every entry in
    canonical style; the request's fingerprints are then carried over to the new
    lines (rows by position, records by ID) when they matched before.
    """
    wanted = LISTS_WRITTEN[op]
    keys = {"rows": session.register.rows_key, "columns": session.register.columns_key}
    req_text = _block_lists(session.req, [k for k in wanted if k == "requirements"])
    reg_text = _block_lists(session.reg, [keys[k] for k in wanted if k in keys])
    if req_text is None and reg_text is None:
        return session, request
    new = Session(
        req_text if req_text is not None else session.requirements_text,
        reg_text if reg_text is not None else session.register_text,
        session.other_ids,
        session.outline,
    )
    # the texts to compare with are still the original ones
    new.requirements_text = session.requirements_text
    new.register_text = session.register_text
    new.rewrote_records = req_text is not None
    new.rewrote_rows = reg_text is not None and _was_flow(session.reg, session.register.rows_key)
    return new, _carry_fingerprints(session, new, request)


def _was_flow(doc: Doc, key: str) -> bool:
    part = doc.list_part(key)
    return part.is_flow and bool(part.entries)


def _block_lists(doc: Doc, keys: list[str]) -> str | None:
    edits = LineEdits(doc.tf)
    for key in keys:
        part = doc.list_part(key)
        if not (part.is_flow and part.entries):
            continue
        assert part.key_node is not None and part.value is not None
        key_column = int(part.key_node.start_mark.column)
        dash = key_column + 2
        lines = [" " * key_column + doc.slice(part.key_node) + ":"]
        for entry in part.entries:
            if key == "requirements" and isinstance(entry.node, yaml.MappingNode):
                lines += record_block_lines(doc, entry.node, dash, {})
            else:
                lines.append(" " * dash + "- " + inline(doc, entry.node))
        edits.replace(part.key_line, last_line(part.value), lines)
    if edits.empty:
        return None
    return edits.apply()[0].text


def _carry_fingerprints(old: Session, new: Session, request: Mapping[str, Any]) -> dict[str, Any]:
    out = copy.deepcopy(dict(request))

    def carry(ref: Any) -> Any:
        if not isinstance(ref, dict) or "index" not in ref:
            return ref
        row = old.register.at(ref["index"], ref["fingerprint"])
        if row is None:
            return ref
        position = old.register.original.index(row)
        entry = new.register.original[position].entry
        assert entry is not None
        return {"index": position, "fingerprint": entry.fingerprint}

    for key in ("row", "after"):
        if key in out:
            out[key] = carry(out[key])
    if isinstance(out.get("rows"), list):
        out["rows"] = [carry(ref) for ref in out["rows"]]
    if (
        "id" in out
        and "fingerprint" in out
        and out.get("op") in ("set_field", "delete_requirement")
    ) or (
        out.get("op") == "change_kind"
        and isinstance(out.get("row"), dict)
        and "id" in out["row"]
        and "fingerprint" in out
    ):
        record_id = out["id"] if "id" in out else out["row"]["id"]
        before = old.records.by_id.get(record_id)
        after = new.records.by_id.get(record_id)
        if (
            before is not None
            and after is not None
            and before.entry.fingerprint == out["fingerprint"]
        ):
            out["fingerprint"] = after.entry.fingerprint
    return out


REQUIREMENTS = REQUIREMENTS_FILE
REGISTER = REGISTER_FILE


# ============================================================================================
# apply_change: every operation, and batches
# ============================================================================================


@dataclass(frozen=True, slots=True)
class ChangeResult:
    """The outcome of :func:`apply_change`.

    Attributes:
        status: 200 (done, or already done), 400 (refused) or 409 (conflict).
        answer: ``EditOk``, ``EditProblemAnswer`` or ``EditConflictAnswer``.
        files: The texts after the change (the input when nothing changes).
        writes: ``(file, new text)`` of each changed file, each once, in the order to write
            them (:func:`project_planner.edits.batch.safe_order`); a text of ``None`` means
            remove the file. Empty unless 200 and something changed.
    """

    status: int
    answer: dict[str, Any]
    files: PlanFiles
    writes: tuple[tuple[str, str | None], ...] = ()

    @property
    def ok(self) -> bool:
        """True for a 200 answer."""
        return self.status == 200


def _refusal(files: PlanFiles, code: str, message: str, **extra: Any) -> ChangeResult:
    return ChangeResult(400, {"problem": {"code": code, "message": message, **extra}}, files)


def _id_keys(op: Any) -> frozenset[str]:
    name = op.get("op") if isinstance(op, Mapping) else None
    found = operation(name) if isinstance(name, str) else None
    return ID_KEYS | (found.id_keys if found is not None else frozenset())


def apply_change(
    files: PlanFiles,
    request: Mapping[str, Any],
    *,
    author: str = "owner-viewer",
    today: dt.date | None = None,
) -> ChangeResult:
    """Apply one request of ``contract/edit.schema.json`` (an operation or a ``batch``).

    A batch applies its operations in order, each on the texts the previous one left; the
    first refusal or conflict is the answer, with ``index`` (0-based) of its operation, and
    nothing is written. ``"@label"`` resolves to what an earlier operation labelled ``label``
    created. A delete or removal that others depend on, without ``confirmed: true``, is
    ``400 NEEDS_CONFIRMATION`` with ``dependents`` and ``item``.

    Args:
        files: Every plan file's text (read just before, under the service's lock).
        request: The request (``token`` is not checked here and may be left out).
        author: Who sends it: ``assistant`` (``/mcp``), ``owner-chat`` or ``owner-viewer``
            (``/api/edit``); gives the ``by`` of the origins written.
        today: The date written with an origin (default: today).

    Returns:
        The status, the answer, the new texts and the writes. Never raises for a bad request
        or file (those are 400 answers); an exception means a bug and nothing is written.
    """
    context = Context(author, today)
    if not isinstance(request, Mapping):
        return _refusal(files, "INVALID_REQUEST", "the request must be a JSON object")
    if request.get("op") != "batch":
        return _Run(files, [request], context, batch=False).run()
    unknown = [k for k in request if k not in ("op", "ops", "token")]
    if unknown:
        return _refusal(files, "INVALID_REQUEST", f"request: unknown key {unknown[0]!r}")
    token = request.get("token")
    if token is not None and (not isinstance(token, str) or not token):
        return _refusal(files, "INVALID_REQUEST", "request.token: expected non-empty text")
    ops = request.get("ops")
    if not isinstance(ops, list) or not ops:
        return _refusal(files, "INVALID_REQUEST", "request.ops: expected a non-empty list")
    try:
        check_labels(ops, _id_keys)
    except LabelError as exc:
        return _refusal(files, "INVALID_REQUEST", str(exc), index=getattr(exc, "index", 0))
    return _Run(files, ops, context, batch=True).run()


class _Run:
    """One call of :func:`apply_change`: the operations applied in turn on the texts."""

    def __init__(self, files: PlanFiles, ops: list[Any], context: Context, *, batch: bool) -> None:
        self.start = files
        self.context = context
        self.ops = ops
        self.batch = batch
        self.labels: dict[str, Label] = {}
        self.created: list[dict[str, Any]] = []
        self.items: list[list[dict[str, Any]]] = []
        self.orders: list[str] = []
        self.answers: list[dict[str, Any]] = []
        self.start_rows = _row_prints(files.text(REGISTER_FILE))
        self.row_map: list[int | None] = list(range(len(self.start_rows)))

    # ------------------------------------------------------------------ the loop

    def run(self) -> ChangeResult:
        state = self.start
        for index, raw in enumerate(self.ops):
            if not isinstance(raw, Mapping):
                return self._refused(
                    index, raw, Step.refused("INVALID_REQUEST", f"ops[{index}]: expected an object")
                )
            if raw.get("op") == "batch":
                return self._refused(
                    index,
                    raw,
                    Step.refused("INVALID_REQUEST", "A batch cannot hold another batch."),
                )
            name = raw.get("op")
            found = operation(name) if isinstance(name, str) else None
            if found is None:
                names = ", ".join([*operation_names(), "batch"])
                return self._refused(
                    index, raw, Step.refused("INVALID_REQUEST", f"op: expected one of {names}")
                )
            try:
                request, by_label = resolve_labels(raw, self.labels, state, _id_keys(raw))
            except LabelError as exc:
                return self._refused(index, raw, Step.refused("INVALID_REQUEST", str(exc)))
            request = self._fingerprints(found, state, request, by_label)
            step = _apply_one(found, state, request, self.context)
            if not step.ok:
                return self._refused(index, raw, step)
            after = state.changed(step.changes)
            self._note(index, found, raw, request, step, state, after)
            state = after
        return self._finish(state)

    def _note(
        self,
        index: int,
        found: Operation,
        raw: Mapping[str, Any],
        request: Mapping[str, Any],
        step: Step,
        before: PlanFiles,
        after: PlanFiles,
    ) -> None:
        changed = [n for n in step.changes if before.text(n) != after.text(n)]
        self.orders.extend(n for n in step.order if n in changed)
        self.answers.append(step.answer)
        reg_before, reg_after = before.text(REGISTER_FILE), after.text(REGISTER_FILE)
        if reg_before != reg_after:
            for key in ROW_LISTS:
                moves = follow_rows(reg_before, reg_after, key)
                if key == "rows":
                    self.row_map = [None if i is None else moves[i] for i in self.row_map]
                for label in self.labels.values():
                    if label.kind == "row" and label.key == key and label.index is not None:
                        label.index = moves[label.index] if label.index < len(moves) else None
        made = self._made(found, request, step, before, after)
        name = raw.get("label")
        if made is not None:
            entry: dict[str, Any] = {"index": index, "id": made.value or made.fingerprint}
            if isinstance(name, str):
                entry["label"] = name
                self.labels[name] = made
            self.created.append(entry)
        module_items = [dict(i) for i in step.answer.get("items", ())]
        found_items = written_items(before, after, changed) if changed else []
        known = {(i["kind"], i["id"]) for i in module_items}
        # register rows are named by fingerprint: they are listed once for the whole run
        self.items.append(
            [i for i in module_items if i["kind"] != "register_row"]
            + [
                i
                for i in found_items
                if (i["kind"], i["id"]) not in known and i["kind"] != "register_row"
            ]
        )

    @staticmethod
    def _made(
        found: Operation,
        request: Mapping[str, Any],
        step: Step,
        before: PlanFiles,
        after: PlanFiles,
    ) -> Label | None:
        if found.name == "add_row":
            reg = after.text(REGISTER_FILE)
            key = _outline_of_request(request).rows_key
            at = new_row_index(
                before.text(REGISTER_FILE), reg, str(request["kind"]), str(request["text"]), key
            )
            if at is None:
                return None
            return Label("row", index=at, fingerprint=_row_prints(reg, key)[at], key=key)
        made = step.answer.get("created_id")
        if made is None and step.answer.get("created"):
            made = step.answer["created"][0].get("id")
        return Label("id", str(made)) if made is not None else None

    def _fingerprints(
        self, found: Operation, state: PlanFiles, request: dict[str, Any], by_label: bool
    ) -> dict[str, Any]:
        """Fingerprints read before the batch still match an item the batch changed already."""
        if state is self.start:
            return request
        out = dict(request)
        if found.fingerprint_of is not None:
            given = out.get("fingerprint")
            if given is None and by_label:
                current = found.fingerprint_of(state, out)
                if current is not None:
                    out["fingerprint"] = current
            elif isinstance(given, str):
                current = found.fingerprint_of(state, out)
                if (
                    current is not None
                    and current != given
                    and found.fingerprint_of(self.start, out) == given
                ):
                    out["fingerprint"] = current
        if state.text(REGISTER_FILE) != self.start.text(REGISTER_FILE):
            now = _row_prints(state.text(REGISTER_FILE))
            out = self._rows_now(out, now)
        return out

    def _rows_now(self, value: Any, now: list[str]) -> Any:
        if isinstance(value, Mapping):
            if set(value) == {"index", "fingerprint"} and isinstance(value["index"], int):
                index, given = value["index"], value["fingerprint"]
                if 0 <= index < len(now) and now[index] == given:
                    return value
                if (
                    0 <= index < len(self.start_rows)
                    and self.start_rows[index] == given
                    and self.row_map[index] is not None
                ):
                    moved = self.row_map[index]
                    assert moved is not None
                    return {"index": moved, "fingerprint": now[moved]}
                return value
            return {
                k: (v if k in ("origin", "fields") else self._rows_now(v, now))
                for k, v in value.items()
            }
        if isinstance(value, list):
            return [self._rows_now(v, now) for v in value]
        return value

    # ------------------------------------------------------------------ answers

    def _refused(self, index: int, raw: Any, step: Step) -> ChangeResult:
        answer = copy.deepcopy(step.answer)
        if self.batch:
            body = answer.get("problem") or answer.get("conflict")
            if body is not None:
                body["index"] = index
            problem = answer.get("problem")
            if problem is not None:
                op = raw.get("op") if isinstance(raw, Mapping) else None
                message = str(problem.get("message", ""))
                if "Nothing was saved" not in message and "nothing was written" not in message:
                    message = message.rstrip()
                    if message and message[-1] not in ".!?":
                        message += "."
                    message = f"{message} Nothing was saved."
                problem["message"] = f"Change {index + 1} of {len(self.ops)} ({op}): {message}"
        return ChangeResult(step.status, answer, self.start)

    def _finish(self, state: PlanFiles) -> ChangeResult:
        names = [
            n
            for n in dict.fromkeys([*self.start.texts, *state.texts])
            if self.start.text(n) != state.text(n)
        ]
        order = safe_order(self.start, state, names, self.orders)
        writes = tuple((n, state.text(n)) for n in order)
        items = merge_items(self.items)
        reg_before, reg_after = self.start.text(REGISTER_FILE), state.text(REGISTER_FILE)
        if reg_before != reg_after:
            items += row_items(reg_before, reg_after)[0]
        if not self.batch:
            answer = dict(self.answers[0])
            if self.created and "created" not in answer:
                answer["created"] = self.created
            if items:
                answer["items"] = items
            elif not writes:
                answer.pop("items", None)
            return ChangeResult(200, answer, state if writes else self.start, writes)
        answer = {"ok": True}
        if self.created:
            answer["created"] = self.created
        if items:
            answer["items"] = items
        rows = _rows_written(self.start.text(REGISTER_FILE), state.text(REGISTER_FILE))
        if rows:
            answer["rows"] = rows
        records = _records_written(
            self.start.text(REQUIREMENTS_FILE), state.text(REQUIREMENTS_FILE)
        )
        if records:
            answer["requirements"] = records
        return ChangeResult(200, answer, state if writes else self.start, writes)


def _apply_one(
    found: Operation, state: PlanFiles, request: Mapping[str, Any], context: Context
) -> Step:
    """One operation: checked, asked about when others depend on it, applied, completed."""
    validate = found.validate or validate_request
    try:
        validate(request)
    except InvalidRequest as exc:
        return Step.refused("INVALID_REQUEST", str(exc))
    if found.is_delete and request.get("confirmed") is not True:
        lookup = found.dependents or DEPENDENTS.get(found.name)
        if lookup is not None:
            dependents = lookup(state, request)
            if dependents is not None and dependents.dependents:
                return needs_confirmation(dependents)
    step = found.apply(state, request, context)
    if not step.ok or not found.is_delete or not step.changes:
        return step
    try:
        extra = after_delete(state, state.changed(step.changes))
    except CannotRemove as exc:
        return Step.refused("NOT_ALLOWED", f"{exc}. Nothing was saved.")
    if not extra:
        return step
    return Step(step.status, step.answer, {**step.changes, **extra}, step.order)


def _row_prints(text: str | None, key: str = "rows") -> list[str]:
    if not text:
        return []
    try:
        return [e.fingerprint for e in parse_doc(REGISTER_FILE, text).list_part(key).entries]
    except NotReadable:
        return []


def _rows_written(before: str | None, after: str | None) -> list[dict[str, Any]]:
    """Rows of the final register.yaml whose line was not in the first one."""
    if before == after or not after:
        return []
    try:
        old_doc = parse_doc(REGISTER_FILE, before or "")
        new_doc = parse_doc(REGISTER_FILE, after)
        old_part, new_part = old_doc.list_part("rows"), new_doc.list_part("rows")
    except NotReadable:
        return []
    old = Counter("\n".join(old_doc.tf.lines[e.first - 1 : e.last]) for e in old_part.entries)
    out: list[dict[str, Any]] = []
    for entry in new_part.entries:
        line = "\n".join(new_doc.tf.lines[entry.first - 1 : entry.last])
        if old[line] > 0:
            old[line] -= 1
            continue
        row: dict[str, Any] = {"index": entry.index, "fingerprint": entry.fingerprint}
        record_id = (
            string_value(get(entry.node, "req"))
            if isinstance(entry.node, yaml.MappingNode)
            else None
        )
        if record_id is not None:
            row["id"] = record_id
        out.append(row)
    return out


def _records_written(before: str | None, after: str | None) -> list[dict[str, Any]]:
    """Records of the final requirements.yaml that are new or changed."""
    if before == after or not after:
        return []
    try:
        old = Records(parse_doc(REQUIREMENTS_FILE, before or ""))
        new = Records(parse_doc(REQUIREMENTS_FILE, after))
    except NotReadable:
        return []
    out: list[dict[str, Any]] = []
    for record in new.records:
        was = old.by_id.get(record.id)
        changed = was is None or was.entry.fingerprint != record.entry.fingerprint
        if changed and all(r["id"] != record.id for r in out):
            out.append({"id": record.id, "fingerprint": record.entry.fingerprint})
    return out


# ----------------------------------------------------------------------------- built-in operations


def _register_step(files: PlanFiles, request: Mapping[str, Any], context: Context) -> Step:
    """A requirements or register operation, through :func:`apply` on its two files."""
    other = files.other_ids() if request.get("op") == "add_requirement" else frozenset()
    texts = PlanTexts(files.text(REQUIREMENTS_FILE), files.text(REGISTER_FILE), files.legacy, other)
    body = {k: v for k, v in request.items() if k not in ("label", "confirmed")}
    result = apply(texts, body, author=context.author, today=context.today)
    return Step(
        result.status, result.answer, dict(result.writes), tuple(n for n, _ in result.writes)
    )


def _plan_step(files: PlanFiles, request: Mapping[str, Any], context: Context) -> Step:
    """A calendar or people operation, through ``apply_plan_edit`` on ``plan.yaml``.

    ``delete_person`` gets here after the two-step check: the person's assignments and track
    memberships are removed afterwards with every other reference (``after_delete``).
    """
    op = request.get("op")
    used = files.used_ids() if op == "add_person" else frozenset()
    body = {k: v for k, v in request.items() if k not in ("label", "confirmed")}
    result = apply_plan_edit(
        {PLAN_FILE: files.text(PLAN_FILE)},
        body,
        used_ids=used,
        references={},
        author=context.author,
        today=context.today,
    )
    return Step(
        result.status, result.answer, dict(result.writes), tuple(n for n, _ in result.writes)
    )


def _record_print(files: PlanFiles, request: Mapping[str, Any]) -> str | None:
    text = files.text(REQUIREMENTS_FILE)
    if not text:
        return None
    try:
        record = Records(parse_doc(REQUIREMENTS_FILE, text)).by_id.get(str(request.get("id")))
    except NotReadable:
        return None
    return None if record is None else record.entry.fingerprint


def _person_print(files: PlanFiles, request: Mapping[str, Any]) -> str | None:
    text = files.text(PLAN_FILE)
    return person_fingerprints(text).get(str(request.get("id"))) if text else None


def _calendar_print(files: PlanFiles, request: Mapping[str, Any]) -> str | None:
    text = files.text(PLAN_FILE)
    return calendar_fingerprint(text) if text else None


def _item_print(files: PlanFiles, request: Mapping[str, Any]) -> str | None:
    """The fingerprint of the plan item a change names (``id``, else ``task``), as the
    snapshot sends it (``edits.confirm.PlanFiles``)."""
    from project_planner.edits.confirm import PlanFiles as ItemFiles

    ref = request.get("id", request.get("task"))
    if not isinstance(ref, str):
        return None
    if "items" not in files._cache:
        files._cache["items"] = ItemFiles(dict(files.texts)).items
    found = files._cache["items"].get(ref)
    return None if found is None else str(found.fingerprint)


def _register_builtins() -> None:
    from project_planner.edits.confirm import CONFIRM_OPERATIONS
    from project_planner.edits.settings import SETTING_OPERATIONS
    from project_planner.edits.staffing import STAFFING_OPERATIONS

    prints = {
        "set_field": _record_print,
        "delete_requirement": _record_print,
        "set_person": _person_print,
        "delete_person": _person_print,
        "set_calendar": _calendar_print,
        "set_calendar_days": _calendar_print,
    }
    for name in OPERATIONS:
        register_operation(
            Operation(
                name,
                _register_step,
                fingerprint_of=prints.get(name),
                # a column added earlier in the batch, as "@label"
                id_keys=frozenset({"column"}) if name == "set_tag" else frozenset(),
            ),
            replace=True,
        )
    for name in sorted(PLAN_OPS):
        register_operation(
            Operation(name, _plan_step, fingerprint_of=prints.get(name)), replace=True
        )
    # M04: staffing (the task's fingerprint), plan settings and confirm_values
    for name, staffing in STAFFING_OPERATIONS.items():
        register_operation(
            plan_edit_operation(name, staffing, fingerprint_of=_item_print), replace=True
        )
    others: dict[str, Callable[..., Any]] = {**SETTING_OPERATIONS, **CONFIRM_OPERATIONS}
    for name, function in others.items():
        register_operation(plan_edit_operation(name, function), replace=True)


_register_builtins()

# Operation modules register themselves when imported (edits.batch, "Plug-in point"); the
# coordinator adds one import line per module here, e.g.:
#     from project_planner.edits import wbs as _wbs  # noqa: F401  (M03)

# M03: WBS items, sizing and dependencies (edits/wbs/) register themselves on import.
# M05: sprint series, tracks, the backlog and placements (edits/sprints/) register on import.
from project_planner.edits import sprints as _sprints  # noqa: E402
from project_planner.edits import wbs as _wbs  # noqa: E402, F401

_sprints.register()
