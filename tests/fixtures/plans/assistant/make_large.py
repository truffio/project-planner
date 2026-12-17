"""Write the 10,000-task variant of the ``assistant`` fixture (implementation plan §3.4, M01).

Usage::

    python tests/fixtures/plans/assistant/make_large.py <new folder> [--tasks 10000] [--seed 0]

The variant is this fixture, unchanged, plus generated work: ``wbs/50-bulk-NNN.yaml`` files
(one phase each: ten work packages of ten tasks) and one person per 25 generated tasks,
appended to the people of ``plan.yaml``. The plan then has exactly ``--tasks`` tasks
(milestones are not counted). Every work package starts after M-PERMIT and chains its tasks;
one task in seven also starts with a task of an earlier work package (SS), so the graph stays
acyclic. About a third of the generated tasks carry a proposed estimate. The output is
deterministic for a seed. Standard library only, so it runs without the toolkit installed.
"""

from __future__ import annotations

import argparse
import random
import shutil
import sys
from pathlib import Path

__all__ = ["FIXTURE", "FIXTURE_TASKS", "PLAN_FILES", "make_large"]

FIXTURE = Path(__file__).resolve().parent
#: Tasks of the fixture itself (milestones not counted); the generated tasks make up the rest.
FIXTURE_TASKS = 15
#: The fixture's files copied into the variant (the plan files and the documents they cite).
PLAN_FILES = (
    "plan.yaml",
    "sprints.yaml",
    "backlog.yaml",
    "requirements.yaml",
    "register.yaml",
    "brief.md",
    "rfp.md",
)
_PER_PACKAGE = 10
_PACKAGES_PER_PHASE = 10
_TASKS_PER_PERSON = 25
_ROLES = ("Electrician", "Plumber", "Carpenter", "Painter", "Plasterer", "Tiler")


def make_large(dest: Path | str, tasks: int = 10_000, seed: int = 0) -> Path:
    """Write the variant with ``tasks`` tasks into ``dest`` (new or empty); return the folder."""
    dest = Path(dest)
    extra = tasks - FIXTURE_TASKS
    if extra < 0:
        raise ValueError(f"the fixture alone has {FIXTURE_TASKS} tasks")
    if dest.exists() and any(dest.iterdir()):
        raise ValueError(f"{dest} is not empty")
    (dest / "wbs").mkdir(parents=True, exist_ok=True)
    for name in PLAN_FILES:
        shutil.copyfile(FIXTURE / name, dest / name)
    for path in sorted((FIXTURE / "wbs").glob("*.yaml")):
        shutil.copyfile(path, dest / "wbs" / path.name)
    rng = random.Random(seed)
    people = -(-extra // _TASKS_PER_PERSON)
    _add_people(dest / "plan.yaml", people, rng)
    for phase, text in enumerate(_phases(extra, rng), start=1):
        (dest / "wbs" / f"50-bulk-{phase:03d}.yaml").write_text(text, encoding="utf-8")
    return dest


def _add_people(plan: Path, count: int, rng: random.Random) -> None:
    lines = []
    for n in range(1, count + 1):
        role = _ROLES[n % len(_ROLES)]
        rate = rng.randrange(40, 71)
        lines.append(
            f"  - {{id: P-B{n:04d}, name: Worker {n}, role: {role}, hourly_rate: {rate}}}\n"
        )
    text = plan.read_text(encoding="utf-8")
    head, sep, tail = text.partition("\nstructures:\n")
    if not sep:
        raise ValueError("plan.yaml has no structures section after its people")
    plan.write_text(head + "".join(lines) + sep + tail, encoding="utf-8", newline="\n")


def _phases(extra: int, rng: random.Random) -> list[str]:
    """The text of each bulk phase file, holding ``extra`` tasks in all."""
    texts = []
    done = 0
    package_ends: list[str] = []  # last task of each package written so far
    phase = 0
    while done < extra:
        phase += 1
        lines = [
            f"id: G-B{phase:03d}\n",
            f"name: Bulk phase {phase}\n",
            "items:\n",
        ]
        for wp in range(1, _PACKAGES_PER_PHASE + 1):
            if done >= extra:
                break
            lines.append(f"  - id: G-B{phase:03d}-{wp:02d}\n")
            lines.append(f"    name: Work package {phase}.{wp}\n")
            lines.append("    items:\n")
            previous = None
            for _ in range(min(_PER_PACKAGE, extra - done)):
                done += 1
                lines.append(_task(done, previous, package_ends, rng))
                previous = f"T-B{done:05d}"
            if previous is not None:
                package_ends.append(previous)
        texts.append("".join(lines))
    return texts


def _task(n: int, previous: str | None, package_ends: list[str], rng: random.Random) -> str:
    after = [previous] if previous else ["M-PERMIT"]
    if package_ends and n % 7 == 0:
        other = rng.choice(package_ends)
        after.append(f"{{item: {other}, type: SS, lag: {rng.choice(('0d', '1d', '-1d', '4h'))}}}")
    parts = [f"id: T-B{n:05d}", f"name: Bulk task {n}"]
    if rng.random() < 0.7:
        key = "effort"
        size = rng.choice(("4h", "1d", "2d", "3d", "16h", "5d"))
        person = f"P-B{(n - 1) // _TASKS_PER_PERSON + 1:04d}"
        parts += [f"effort: {size}", f"people: [{person}]"]
    else:
        key = "duration"
        size = rng.choice(("1d", "2d", "4h", "3d"))
        parts.append(f"duration: {size}")
    parts.append(f"after: [{', '.join(after)}]")
    if n % 3 == 0:
        parts.append(
            f"provenance: {{{key}: {{kind: proposed, by: assistant, date: 2026-12-02, "
            f'note: "generated estimate"}}}}'
        )
    return "      - {" + ", ".join(parts) + "}\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("dest", type=Path, help="new or empty folder for the variant")
    parser.add_argument("--tasks", type=int, default=10_000, help="tasks in the plan (10000)")
    parser.add_argument("--seed", type=int, default=0, help="random seed (0)")
    args = parser.parse_args(argv)
    try:
        folder = make_large(args.dest, args.tasks, args.seed)
    except ValueError as exc:
        print(f"make_large: {exc}", file=sys.stderr)
        return 2
    print(f"Wrote {folder} with {args.tasks} tasks.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
