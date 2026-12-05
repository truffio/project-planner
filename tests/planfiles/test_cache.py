"""Parse cache: an edit re-parses only the changed file (T03, #132)."""

from __future__ import annotations

import os
import shutil
from pathlib import Path

import pytest

from project_planner.planfiles import loader as loader_module
from project_planner.planfiles.loader import Loader, load_folder

from .conftest import PLANS

pytestmark = pytest.mark.unit

FILES = (
    "plan.yaml",
    "wbs/10-preparation.yaml",
    "wbs/20-works.yaml",
    "wbs/30-finishing.yaml",
    "requirements.yaml",
    "register.yaml",
)


def _age(folder: Path, seconds: int = 3600) -> None:
    """Make every file look old (outside the racy window)."""
    for rel in FILES:
        st = (folder / rel).stat()
        os.utime(folder / rel, ns=(st.st_atime_ns, st.st_mtime_ns - seconds * 10**9))


@pytest.fixture
def plan_copy(tmp_path: Path) -> Path:
    folder = tmp_path / "renovation"
    shutil.copytree(PLANS / "renovation", folder)
    _age(folder)
    return folder


def test_second_load_parses_nothing(plan_copy: Path) -> None:
    loader = Loader()
    first = loader.load(plan_copy)
    assert loader.last_parsed == FILES
    second = loader.load(plan_copy)
    assert loader.last_parsed == ()
    assert first.to_dict() == second.to_dict()


def test_edit_reparses_only_that_file(plan_copy: Path) -> None:
    loader = Loader()
    loader.load(plan_copy)
    path = plan_copy / "wbs" / "20-works.yaml"
    path.write_text(
        path.read_text(encoding="utf-8").replace("duration: 3d", "duration: 4d"), encoding="utf-8"
    )
    plan = loader.load(plan_copy)
    assert loader.last_parsed == ("wbs/20-works.yaml",)
    assert str(plan.project.node("T-DEMO").sizing) == "4d"


def test_same_size_edit_in_the_same_clock_tick_is_seen(plan_copy: Path) -> None:
    loader = Loader()
    loader.load(plan_copy)
    path = plan_copy / "wbs" / "20-works.yaml"
    st = path.stat()
    path.write_text(
        path.read_text(encoding="utf-8").replace("duration: 3d", "duration: 5d"), encoding="utf-8"
    )
    now = loader_module.time.time_ns()
    os.utime(path, ns=(now, now))  # recent mtime: racy window
    plan = loader.load(plan_copy)
    assert path.stat().st_size == st.st_size
    assert str(plan.project.node("T-DEMO").sizing) == "5d"
    assert loader.last_parsed == ("wbs/20-works.yaml",)
    # touched but unchanged: digest matches, nothing parsed
    os.utime(path, ns=(now + 1, now + 1))
    loader.load(plan_copy)
    assert loader.last_parsed == ()


def test_new_and_removed_files(plan_copy: Path) -> None:
    loader = Loader()
    loader.load(plan_copy)
    (plan_copy / "wbs" / "30-finishing.yaml").unlink()
    (plan_copy / "wbs" / "40-extra.yaml").write_text(
        "id: G-X\nname: Extra\ntype: group\n", encoding="utf-8"
    )
    plan = loader.load(plan_copy)
    assert loader.last_parsed == ("wbs/40-extra.yaml",)
    assert plan.project.has_node("G-X") and not plan.project.has_node("G-FINISH")


def test_module_level_functions_share_a_cache(plan_copy: Path) -> None:
    load_folder(plan_copy)
    load_folder(plan_copy)
    assert loader_module._DEFAULT_LOADER.last_parsed == ()
