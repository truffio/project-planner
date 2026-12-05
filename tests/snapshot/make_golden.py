"""Regenerate the golden snapshots of ``tests/snapshot/golden/``.

Run from the repository root::

    python tests/snapshot/make_golden.py

(``--standin`` reads ``requirements.yaml`` and ``register.yaml`` with ``standin.py`` instead of
the loader: only for the time the loader does not read them yet), then
review the diff (``git diff tests/snapshot/golden``) before committing: every change
in a golden file must be explained by a deliberate change of the builder or a fixture.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT))

from tests.snapshot import standin  # noqa: E402
from tests.snapshot.conftest import GOLDEN, build, build_with, normalised  # noqa: E402

GOLDEN_FIXTURES = ("register", "renovation", "sprints")


def golden_text(name: str, *, use_standin: bool = False) -> str:
    """The golden file content for one fixture (builder key order, 1-space indent, LF)."""
    snapshot = build_with(standin.with_register, name) if use_standin else build(name)
    return json.dumps(normalised(snapshot), indent=1, ensure_ascii=False) + "\n"


def main() -> None:
    use_standin = "--standin" in sys.argv[1:]
    GOLDEN.mkdir(exist_ok=True)
    for name in GOLDEN_FIXTURES:
        path = GOLDEN / f"{name}.json"
        path.write_text(golden_text(name, use_standin=use_standin), encoding="utf-8", newline="\n")
        print(f"wrote {path.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
