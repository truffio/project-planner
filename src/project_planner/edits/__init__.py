"""The edit layer: exact rewrites of ``requirements.yaml`` and ``register.yaml`` (D44, D52).

Pure functions that turn *(the texts of the two files, one edit request)* into
*(the new texts, the answer)*, for every operation of ``contract/edit.schema.json``.
There is no I/O here: the service (``POST /api/edit``) and ``planner edit`` read the
files, call :func:`apply`, and write :attr:`EditResult.writes` (atomically, under
their lock, in the order given).

API
---
::

    from project_planner.edits import PlanTexts, apply, decode, encode

    files = PlanTexts(
        requirements=decode(req_bytes) if req_exists else None,
        register=decode(reg_bytes) if reg_exists else None,
        legacy=has_level_files,              # requirements/L*.md present: LEGACY_LAYOUT
        other_ids=frozenset(plan_item_ids),  # optional: IDs of the rest of the folder
    )
    result = apply(files, request)           # request: one EditRequest (token optional)
    # result.status: 200, 400 or 409; result.answer: the contract's answer body
    for name, text in result.writes:         # "requirements.yaml" / "register.yaml"
        write_atomically(folder / name, encode(text))

* :class:`PlanTexts` - the inputs; ``None`` for a file that does not exist (it is
  created when an edit needs it).
* :func:`apply` - validates the request (``INVALID_REQUEST``; ``token`` is not
  checked here), refuses edits of the old layout (``LEGACY_LAYOUT``) and of files
  that cannot be read (``FILE_NOT_READABLE``), locates the items, and returns an
  :class:`EditResult`. It never raises for a bad request or file; an exception is a
  bug and nothing should be written.
* :class:`EditResult` - ``status``, ``answer`` (``EditOk``, ``EditProblemAnswer`` or
  ``EditConflictAnswer``), ``texts`` (the new :class:`PlanTexts`) and ``writes``
  (the changed files in write order; empty when nothing changes, e.g. deleting a
  requirement or column that is already gone).
* :func:`decode` / :func:`encode` - UTF-8 both ways, keeping a BOM as U+FEFF. The
  BOM and every line ending (CRLF or LF, detected per file) are kept as they were.

The answer's fingerprints are computed on the new texts with
:mod:`project_planner.planfiles.fingerprint`, as the loader and the snapshot do,
so the viewer can send its next edit before the next snapshot arrives.

Exact rewrites
--------------
* Only the lines of the record or row concerned change. Every other byte stays as
  it was: comments, blank lines, spacing, line endings (each line keeps its own;
  new lines take the file's first line ending, a new file that of the other file,
  else LF), a final line break or its absence, and a BOM.
* **Rows** are written in canonical style: one flow mapping per line,
  ``- {req: ID, indent: N, tags: {col: value}}`` (the kind key first, ``indent``
  left out when 0, ``tags`` when empty, other keys kept at the end). Values the
  edit does not change keep the quoting they were written with; tags keep their
  written order and a new tag is placed in column order.
* **Records**: a change to one key of a block-style record rewrites only that key's
  lines (``key: value``, a literal block ``|-`` for text with line breaks); the
  record's other lines, comments inside it included, stay. A record written as a
  flow mapping is rewritten whole in block style. A new key is placed after the key
  that precedes it in the order of reference section 10 (``id``, ``kind``,
  ``level``, ``requirement_type``, ``statement``, ``rationale``, ``status``,
  ``provenance``); other keys go at the end of the record.
* **Text values** are plain where PyYAML reads them back as the same text, else
  double-quoted on one line (so ``123``, ``yes``, ``2027-01-01`` or ``a: b`` are
  quoted). Text is never wrapped over several lines.
* A row that only moves keeps its line (and its fingerprint); a row whose shown
  indent changes is rewritten.
* A list written in flow style with entries (``rows: [{req: A}, {req: B}]``) is
  first rewritten one entry per line, since its entries share a line. All its
  entries then have new fingerprints, so the answer lists every one of them.

Locating items
--------------
* A **record** by ``id`` (the first record with that ID, as the loader keeps it);
  its ``fingerprint`` must equal that of its current lines, else ``409``.
* A **row** ``{index, fingerprint}``: the entry at ``index`` of ``rows`` when its
  fingerprint matches, else the one entry with that fingerprint (it moved); none
  or several give ``409``. A row ``{id}`` is a requirement not yet arranged: its
  row if it has one by now, else the unarranged records from the first down to it
  are first written as plain rows (``- {req: ID}``) at the end of ``rows``, so the
  order shown does not change; a record that no longer exists gives ``409``.
* A **column** by ``id``; a column that is gone gives ``409`` (``kind: column``),
  except for ``remove_column``, which answers 200.
* Conflicts carry ``yours`` (the request's text: text, statement, value, tag, name;
  ``null`` for move, indent and delete) and ``theirs`` (for a row: the text of the
  title or note now at the same index, or for ``set_tag`` that row's tag; for
  ``set_field``: the field's current value; ``null`` when the item is gone or there
  is no text, e.g. a requirement row now at that index).

Rules of the operations
-----------------------
* **Indents** follow the loader's rule: at most one more than the row above (0 for
  the first row). ``add_row``/``add_requirement`` refuse an ``indent`` deeper than
  ``after`` + 1 (``INDENT_NOT_ALLOWED``); ``indent_rows`` refuses the whole request
  if any row would go below 0 or too deep. After every operation the outline is
  fitted *by structure*, not by clamping row by row: each row keeps its place
  relative to the row it hangs under, so a moved block keeps its shape (a title
  moved to the top with its children: the title goes to 0 and its children to 1,
  not a staircase), and rows below a shallower added row stay where they were.
  No row is ever made deeper than it was shown; on a valid outline nothing but the
  edited rows changes; an edit never leaves an indent the loader would clamp.
* ``move_rows`` moves the named rows, in display order, below ``after``
  (``null``: the top); naming one of them as ``after`` is ``NOT_ALLOWED``.
* ``delete_rows`` deletes titles and notes only (a requirement row is
  ``NOT_ALLOWED``, nothing deleted); rows nested under a deleted row move up one
  level per deleted row above them. ``delete_requirement`` does the same for the
  record's row, removes the record (with the blank line that separated it from the
  record above), appends its ID to ``retired_ids`` and answers 200 if the record
  is already gone.
* ``set_field``: ``id`` is ``FIELD_LOCKED``; ``type``, ``parents`` and ``Parent(s)``
  are ``INVALID_VALUE`` (not keys of a record). ``statement`` cannot be empty or
  removed; ``kind`` is ``requirement`` or ``assumption``; ``level``,
  ``requirement_type`` and ``status`` cannot be set to empty text (remove them with
  ``null``). ``provenance`` can only be removed (``null``); ``provenance.<key>`` sets
  one key of the provenance record, written as one flow mapping:
  ``kind`` (``source``/``proposed``/``confirmed``, cannot be removed), ``ref``, ``by``
  (not empty), ``quote``, ``note``, ``date`` (``YYYY-MM-DD``; ``on``, the snapshot's
  name for it, is accepted too).
* **Provenance of a record that has none** (the viewer's "Source" field sends
  ``provenance.ref``): setting ``provenance.ref`` or ``provenance.quote`` creates
  ``{kind: source, ref: ...}`` (or ``{kind: source, quote: ...}``): the owner typing
  a source document gives a source reference. Any other ``provenance.<key>``
  (``kind`` included) is ``INVALID_VALUE`` until the record has provenance.
  Setting ``ref`` or ``quote`` never creates or changes ``kind`` on a record that
  has provenance, and never makes it ``confirmed``. Clearing ``provenance.ref``
  (``null``) removes the whole provenance record when ``ref`` was its only key
  besides ``kind``, else only the ``ref`` key.
* ``set_tag`` sets or clears one tag of a row of any kind; the column must exist.
* Column names are compared without case and surrounding spaces
  (``COLUMN_NAME_TAKEN``).

Decisions (left open by R02)
----------------------------
* **Where a new record goes** in ``requirements.yaml``: right after the record of
  the nearest requirement or assumption above it in display order; with none above,
  right before the nearest one below; with no record at all, as the first record.
  It is separated by a blank line where its neighbour is. It is written as
  ``id``, ``kind: assumption`` (assumptions only; ``requirement`` is the default)
  and ``statement``. Nothing else is written: no level, type or provenance is
  invented.
* **New IDs**: :func:`project_planner.planfiles.ids.new_record_id` with the records
  shown above the insertion point (``after`` included) and, as used IDs, every ID
  written in ``requirements.yaml``, every ``retired_ids`` entry, every ID named by a
  row (so a stale row never adopts the new record) and :attr:`PlanTexts.other_ids`.
* **A new column's id**: its name in lower-case ASCII (accents removed), every run
  of other characters turned into ``_``, trimmed (``"Due date"`` -> ``due_date``;
  ``column`` when nothing is left), made unique with ``_2``, ``_3``... among the
  column IDs written and the tag keys used in rows.
* **A new title or note** is the row ``- {title: Text}`` / ``- {note: Text}`` (with
  ``indent`` when not 0), text plain or double-quoted as above; text with line
  breaks is written with escapes on its one line. Text that is only spaces is
  ``INVALID_VALUE``.
* **New keys of register.yaml** are written in the order ``columns``, ``rows``,
  ``retired_ids``: before the comment lines directly above the next of them (or
  directly before it when those comments start the file), else at the end. A list
  that loses its last entry is written ``key: []``.
* **New files**: ``requirements.yaml`` holds just ``requirements:`` and the record;
  ``register.yaml`` just the keys an edit needs.

Every operation, and batches (M07)
----------------------------------
::

    from project_planner.edits import PlanFiles, apply_change

    files = PlanFiles({name: decode(data) for name, data in every_plan_file}, legacy=...)
    result = apply_change(files, request)    # one operation of any kind, or {op: batch, ops}
    for name, text in result.writes:         # each changed file once, in a safe order
        if text is None:
            remove_file(folder / name)
        else:
            write_atomically(folder / name, encode(text))

* :class:`PlanFiles` - the texts of every plan file (``planfiles.loader.plan_file_paths``).
* :func:`apply_change` - dispatches through the operation registry of
  :mod:`project_planner.edits.batch` (requirements, register, calendar and people operations
  here; other modules plug in, see there). A ``batch`` is all or nothing: the first refusal or
  conflict is the answer, with the ``index`` of its operation; ``"@label"`` names what an
  earlier operation created. Two-step deletion (D65) is in
  :mod:`project_planner.edits.dependents`: a delete others depend on, without ``confirmed``,
  is ``400 NEEDS_CONFIRMATION``; confirmed, the references go too and the deleted plan item
  IDs go to ``retired_ids`` in ``plan.yaml``.
* :class:`ChangeResult` - ``status``, ``answer`` (with ``created`` and ``items``), ``files``
  and ``writes``.
"""

from __future__ import annotations

from project_planner.edits.api import (
    ChangeResult,
    EditResult,
    PlanFiles,
    PlanTexts,
    apply,
    apply_change,
    decode,
    encode,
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
