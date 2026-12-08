"""Run only the tests that a change can affect, and print a short result.

The full suites take minutes; most changes touch a small part of the code. This script looks at
the files changed since ``--base`` (committed, staged, unstaged and untracked), works out which
tests can be affected, runs them, and prints one summary line per suite plus the failures. The
full regression run happens on GitHub (``.github/workflows/tests.yml``) for every pull request.

How tests are selected:

* **Python** (pytest). Every ``.py`` file in ``src/``, ``tests/`` and ``tools/`` is parsed for its
  imports. A test is selected when it imports, directly or through other modules, a changed
  module. A ``conftest.py`` counts as imported by every test below it; a test that runs
  ``python -m project_planner`` counts as importing the CLI; a file that names a changed
  ``.py`` file (``"plan_to_yaml.py"``, loaded by path) counts as importing it.
* **Data files** (YAML, JSON, Markdown...), which are read by path rather than imported:
  - a file inside a Python package marks that package's modules as changed;
  - a fixture or example folder (``tests/fixtures/<name>/``, ``examples/<name>/``) selects the
    Python files that mention ``"<name>"``; any other file selects those that mention its file
    name;
  - :data:`EXTRA` below maps folders to tests by hand, for what the two rules above miss.
* **Viewer** (Vitest). ``vitest related`` selects the tests that import a changed file; any
  ``.ts`` or ``.vue`` change also runs the typecheck.
* **Browser tests** (Playwright, ``e2e/``). Changed spec files are listed, and run with ``--e2e``
  (it needs the viewer built: ``python tools/build_viewer.py``). Other changes leave them to CI.

Tests marked ``slow`` or ``perf`` are left out unless ``--slow`` is given. With ``pytest-xdist``
installed (it is in the ``dev`` extra), the Python tests run in parallel; ``--serial`` turns
that off.

Usage::

    python tools/affected_tests.py                      # changes not committed yet
    python tools/affected_tests.py --base HEAD~1        # the last commit (e.g. after a merge)
    python tools/affected_tests.py --base impl/my-topic # everything since a branch
    python tools/affected_tests.py --list               # show the selection, run nothing

Exit code: 0 when every selected suite passed (or nothing was selected), 1 otherwise.
"""

from __future__ import annotations

import argparse
import ast
import importlib.util
import os
import re
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Iterable
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PY_ROOTS = ("src", "tests", "tools")

EXTRA: dict[str, tuple[str, ...]] = {
    # changed path prefix -> tests to run as well (files or folders under tests/)
    "docs/format/": ("tests/docs", "tests/acceptance_v2/test_register_docs.py"),
    "README.md": ("tests/docs", "tests/acceptance_v2/test_register_docs.py"),
    "AGENTS.md": ("tests/acceptance_v2/test_register_docs.py",),
    "contract/": ("tests/snapshot_contract", "tests/edits/test_contract.py"),
    "examples/": ("tests/snapshot_contract", "tests/acceptance_v2/test_register_docs.py"),
}
EVERYTHING = ("pyproject.toml",)  # changes that can affect any test: left to CI
VIEWER_CONFIG = (
    "viewer/package.json",
    "viewer/package-lock.json",
    "viewer/vite.config.ts",
    "viewer/tsconfig.json",
)
_PROGRESS = re.compile(r"^[.sFExX]+\s*(\[\s*\d+%\])?$")


# ----------------------------------------------------------------------------- changed files


def git(*args: str) -> list[str]:
    out = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, check=True)
    return [line for line in out.stdout.splitlines() if line.strip()]


def changed_files(base: str, head: str | None = None) -> list[str]:
    """Files changed since ``base``: up to ``head``, or in the working folder (untracked too)."""
    if head:
        return sorted(f.replace("\\", "/") for f in git("diff", "--name-only", base, head))
    files = set(git("diff", "--name-only", base))
    files.update(git("ls-files", "--others", "--exclude-standard"))
    return sorted(f.replace("\\", "/") for f in files)


# ----------------------------------------------------------------------------- Python graph


def module_names(rel: str) -> list[str]:
    """The names a Python file can be imported under (``tests/`` is also on ``sys.path``)."""
    parts = rel[:-3].split("/")
    if parts[-1] == "__init__":
        parts = parts[:-1]
    top = parts[0]
    if top == "src":
        return [".".join(parts[1:])]
    if top == "tools":
        return [".".join(parts[1:])]
    names = [".".join(parts)]  # tests.x.y
    if len(parts) > 1:
        names.append(".".join(parts[1:]))  # x.y
    return names


def _with_parents(name: str) -> set[str]:
    bits = name.split(".")
    return {".".join(bits[: i + 1]) for i in range(len(bits))}


def imports_of(rel: str, source: str) -> set[str]:
    """Module names ``rel`` imports, each with its parent packages."""
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return set()
    package = module_names(rel)[0]
    if not rel.endswith("__init__.py"):
        package = package.rpartition(".")[0]
    found: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                found |= _with_parents(alias.name)
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                anchor = package.split(".") if package else []
                anchor = anchor[: len(anchor) - (node.level - 1)] if node.level > 1 else anchor
                base = ".".join([*anchor, node.module] if node.module else anchor)
            else:
                base = node.module or ""
            if not base:
                continue
            found |= _with_parents(base)
            for alias in node.names:
                found.add(f"{base}.{alias.name}")
                if rel.startswith("tests/") and base.startswith("tests."):
                    found.add(f"{base[6:]}.{alias.name}")
            if rel.startswith("tests/") and node.level:
                # also under the name without the leading "tests."
                found |= {n[6:] for n in _with_parents(base) if n.startswith("tests.")}
        elif (
            isinstance(node, ast.Constant)
            and isinstance(node.value, str)
            and re.search(r"(^|-m\s+)project_planner(\s|$)", node.value)
        ):
            found |= {"project_planner", "project_planner.__main__", "project_planner.cli"}
    return found


class PyGraph:
    def __init__(self) -> None:
        self.files: dict[str, str] = {}  # rel -> source
        for top in PY_ROOTS:
            for path in (ROOT / top).rglob("*.py"):
                rel = path.relative_to(ROOT).as_posix()
                if "/node_modules/" in rel or "/__pycache__/" in rel:
                    continue
                self.files[rel] = path.read_text(encoding="utf-8", errors="replace")
        self.imports = {rel: imports_of(rel, src) for rel, src in self.files.items()}
        for rel in self.files:  # a test file implicitly uses every conftest above it
            if rel.startswith("tests/"):
                folder = Path(rel).parent
                while folder.as_posix().startswith("tests"):
                    conftest = f"{folder.as_posix()}/conftest.py"
                    if conftest in self.files and conftest != rel:
                        self.imports[rel] |= set(module_names(conftest))
                    folder = folder.parent

    def tests(self) -> list[str]:
        return [
            r for r in self.files if r.startswith("tests/") and Path(r).name.startswith("test_")
        ]

    def mentioning(self, token: str) -> set[str]:
        pattern = re.compile(r"""["'/\\]""" + re.escape(token) + r"""["'/\\]""")
        return {rel for rel, src in self.files.items() if pattern.search(src)}

    def affected(self, seeds: Iterable[str], deleted_names: Iterable[str]) -> set[str]:
        """Files affected by the ``seeds`` (changed files) and by deleted module names."""
        done = set(seeds)
        names = set(deleted_names)
        for rel in done:
            names.update(module_names(rel))
        grew = True
        while grew:
            grew = False
            for rel, imported in self.imports.items():
                if rel not in done and imported & names:
                    done.add(rel)
                    names.update(module_names(rel))
                    grew = True
        return done


# ----------------------------------------------------------------------------- selection


class Selection:
    def __init__(self) -> None:
        self.pytest: set[str] = set()
        self.vitest: list[str] = []
        self.vitest_all = False
        self.typecheck = False
        self.e2e: list[str] = []
        self.notes: list[str] = []


def select(changed: list[str]) -> Selection:
    sel = Selection()
    graph = PyGraph()
    seeds: set[str] = set()
    deleted: set[str] = set()
    for rel in changed:
        exists = (ROOT / rel).exists()
        if rel in EVERYTHING:
            sel.notes.append(f"{rel} changed: it can affect every test, so the CI run covers it")
            continue
        if rel.endswith(".py") and rel.split("/")[0] in PY_ROOTS:
            if exists:
                seeds.add(rel)
                # loaded by path, e.g. importlib.util.spec_from_file_location(..., "x.py")
                seeds |= graph.mentioning(rel.rsplit("/", 1)[-1])
            else:
                deleted.update(module_names(rel))
            continue
        if rel.startswith("viewer/"):
            if rel in VIEWER_CONFIG:
                sel.vitest_all = True
            elif re.search(r"\.(ts|vue|js|mjs|json|css)$", rel) and exists:
                sel.vitest.append(rel[len("viewer/") :])
            if rel.endswith((".ts", ".vue")) or rel in VIEWER_CONFIG:
                sel.typecheck = True
            continue
        if rel.startswith("e2e/"):
            if rel.startswith("e2e/tests/") and rel.endswith(".spec.ts") and exists:
                sel.e2e.append(rel[len("e2e/") :])
            elif not rel.startswith("e2e/tests/__screenshots__/"):
                sel.notes.append(
                    f"{rel} changed: every browser test can be affected (CI runs them)"
                )
            continue
        # a data file inside a Python package: that package's modules
        folder = (ROOT / rel).parent
        while folder != ROOT and not any(folder.glob("*.py")):
            folder = folder.parent
        if folder != ROOT and folder.relative_to(ROOT).parts[0] in ("src", "tools"):
            seeds.update(p.relative_to(ROOT).as_posix() for p in folder.glob("*.py"))
        # files that read it by name
        parts = rel.split("/")
        if len(parts) > 2 and parts[:2] == ["tests", "fixtures"]:
            seeds |= graph.mentioning(parts[2])
        elif len(parts) > 1 and parts[0] == "examples":
            seeds |= graph.mentioning(parts[1])
        else:
            seeds |= graph.mentioning(parts[-1])
        if rel.startswith("tests/"):  # e.g. a golden file next to its tests
            seeds.update(
                r for r in graph.tests() if r.startswith(f"{Path(rel).parent.as_posix()}/")
            )
        for prefix, extra in EXTRA.items():
            if rel.startswith(prefix):
                for target in extra:
                    if (ROOT / target).is_dir():
                        seeds.update(r for r in graph.tests() if r.startswith(f"{target}/"))
                    elif target in graph.files:
                        seeds.add(target)
    tests = set(graph.tests())
    sel.pytest = graph.affected(seeds, deleted) & tests
    return sel


# ----------------------------------------------------------------------------- running


def run(
    label: str, cmd: list[str], cwd: Path, max_lines: int, env: dict[str, str] | None = None
) -> bool:
    proc = subprocess.run(
        cmd, cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace", env=env
    )
    output = (proc.stdout + proc.stderr).splitlines()
    lines = [ln for ln in output if ln.strip() and not _PROGRESS.match(ln.strip())]
    summary = next(
        (ln for ln in reversed(lines) if re.search(r"passed|failed|error|no tests", ln, re.I)), ""
    )
    ok = proc.returncode == 0 or (label == "pytest" and proc.returncode == 5)
    result = summary.strip(" =") or f"exit code {proc.returncode}"
    print(f"{label}: {'OK' if ok else 'FAILED'} - {result}")
    if not ok:
        log = Path(tempfile.gettempdir()) / f"affected-tests-{label}.log"
        log.write_text("\n".join(output), encoding="utf-8")
        shown = lines[-max_lines:]
        if len(lines) > max_lines:
            print(f"  ... {len(lines) - max_lines} earlier lines in {log}")
        print("\n".join(f"  {ln}" for ln in shown))
    return ok


def tool(name: str) -> str:
    found = shutil.which(name)
    if found is None:
        sys.exit(f"affected_tests: {name} not found on PATH")
    return found


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument(
        "--base", default="HEAD", help="compare with this commit or branch (default HEAD)"
    )
    ap.add_argument(
        "--head",
        help="compare up to this commit instead of the working folder (e.g. to test a merge)",
    )
    ap.add_argument("--list", action="store_true", help="show the selection, run nothing")
    ap.add_argument("--serial", action="store_true", help="one process, even with pytest-xdist")
    ap.add_argument("--slow", action="store_true", help="include tests marked slow")
    ap.add_argument("--e2e", action="store_true", help="also run the changed Playwright specs")
    ap.add_argument(
        "--max-lines", type=int, default=120, help="output lines shown per failing suite"
    )
    args = ap.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):  # test output can hold characters the console lacks
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")

    changed = changed_files(args.base, args.head)
    if not changed:
        print(f"No changes since {args.base}: nothing to test.")
        return 0
    sel = select(changed)
    vitest_what = (
        "all"
        if sel.vitest_all
        else f"related to {len(sel.vitest)} changed file(s)"
        if sel.vitest
        else "none"
    )
    print(f"{len(changed)} changed file(s) since {args.base}.")
    print(
        f"Selected: {len(sel.pytest)} pytest file(s); vitest {vitest_what}; "
        f"typecheck {'yes' if sel.typecheck else 'no'}; {len(sel.e2e)} browser spec(s)."
    )
    for note in sel.notes:
        print(f"Note: {note}")
    if args.list:
        for rel in sorted(sel.pytest):
            print(f"  {rel}")
        for rel in sel.vitest:
            print(f"  vitest related: viewer/{rel}")
        for rel in sel.e2e:
            print(f"  e2e: e2e/{rel}")
        return 0

    ok = True
    if sel.pytest:
        marks = "not perf" if args.slow else "not perf and not slow"
        cmd = [
            sys.executable,
            "-m",
            "pytest",
            "-q",
            "--no-header",
            "-p",
            "no:cacheprovider",
            "--tb=short",
            "-rfE",
            "-m",
            marks,
            *sorted(sel.pytest),
        ]
        if not args.serial and importlib.util.find_spec("xdist") and len(sel.pytest) > 1:
            cmd[3:3] = ["-n", "auto"]  # in parallel (pytest-xdist): several times faster
        ok &= run("pytest", cmd, ROOT, args.max_lines)
    viewer = ROOT / "viewer"
    if sel.vitest_all or sel.vitest:
        npx = tool("npx")
        cmd = (
            [npx, "vitest", "run", "--reporter=dot"]
            if sel.vitest_all
            else [
                npx,
                "vitest",
                "related",
                "--run",
                "--reporter=dot",
                "--passWithNoTests",
                *sel.vitest,
            ]
        )
        ok &= run("vitest", cmd, viewer, args.max_lines)
    if sel.typecheck:
        ok &= run("typecheck", [tool("npx"), "vue-tsc", "--noEmit"], viewer, args.max_lines)
    if sel.e2e and args.e2e:
        env = {**os.environ, "PLANNER_PYTHON": sys.executable}
        ok &= run(
            "e2e",
            [tool("npx"), "playwright", "test", "--reporter=line", *sel.e2e],
            ROOT / "e2e",
            args.max_lines,
            env,
        )
    elif sel.e2e:
        print("e2e: not run (add --e2e; needs `python tools/build_viewer.py` first)")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
