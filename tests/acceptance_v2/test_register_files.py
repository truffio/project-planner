"""The arrangement lives in the plan files (R12, #220): TO #182.

The restart of the viewer itself is Playwright's (``register-arrange.spec.ts``); here the
arrangement is made through ``planner edit``, read back in a fresh interpreter (nothing carried
over, as after a restart), and read in a second clone of the repository.
"""

from __future__ import annotations

import re
from pathlib import Path

from .helpers import (
    build,
    build_in_fresh_process,
    changed_lines,
    check,
    copy_fixture,
    git,
    init_repo,
    planner,
)


def _indents(snap: dict) -> list[tuple[str, int]]:
    return [(r.get("id") or r["text"], r["indent"]) for r in snap["register"]["rows"]]


def test_the_arrangement_is_kept_in_the_plan_files(tmp_path: Path) -> None:
    """TO #182: two rows indented stay indented after a restart and in a second clone, and
    `git diff register.yaml` shows exactly the two changed lines."""
    home = tmp_path / "home"
    folder = copy_fixture("register", tmp_path)
    init_repo(folder, home)
    start = build(folder)
    assert dict(_indents(start))["TEC-014"] == dict(_indents(start))["TEC-015"] == 1

    # Step 1: indent two rows (the viewer's Indent button is `indent-rows`).
    done = planner("edit", folder, "indent-rows", "--rows", "TEC-014,TEC-015", "--delta", "1")
    assert done.returncode == 0, done.stdout + done.stderr
    arranged = build(folder)
    assert dict(_indents(arranged))["TEC-014"] == dict(_indents(arranged))["TEC-015"] == 2
    changed = {x[0] for x, y in zip(_indents(start), _indents(arranged), strict=True) if x != y}
    assert changed == {"TEC-014", "TEC-015"}  # nothing else moved

    # `git diff register.yaml`: exactly the two changed lines, and requirements.yaml untouched.
    removed, added = changed_lines(folder, home, "register.yaml")
    assert removed == [
        "  - {req: TEC-014, indent: 1, tags: {origin: RFT, category: Technical}}",
        "  - {req: TEC-015, indent: 1, tags: {origin: RFT, category: Technical}}",
    ]
    assert added == [line.replace("indent: 1", "indent: 2") for line in removed]
    assert changed_lines(folder, home, "requirements.yaml") == ([], [])
    stat = git(folder, home, "diff", "--numstat", "register.yaml").stdout.split()
    assert stat[:2] == ["2", "2"]
    assert check(folder) == []

    # Step 2: stop and restart: a new interpreter with its own home and working folder.
    restarted = build_in_fresh_process(folder, home, tmp_path / "cwd")
    assert restarted["register"] == arranged["register"]  # same arrangement, same fingerprints

    # Step 3: clone the repository to a second folder (after a commit) and build its snapshot.
    git(folder, home, "add", "-A")
    git(folder, home, "commit", "-q", "-m", "indent two rows")
    clone = tmp_path / "second"
    git(tmp_path, home, "clone", "-q", str(folder), str(clone))
    cloned = build(clone)
    assert _indents(cloned) == _indents(arranged)
    assert cloned["register"] == arranged["register"]
    assert cloned["requirements"]["records"] == arranged["requirements"]["records"]
    assert planner("check", clone).stdout.strip() == "No problems found."
    assert re.search(
        r"\{req: TEC-014, indent: 2,", (clone / "register.yaml").read_text(encoding="utf-8")
    )
