"""Plan files: the YAML plan-folder format (v0.1) and what a loaded plan becomes.

The format is described in ``docs/format/reference.md``; the loaded-plan types are in
:mod:`project_planner.planfiles.model`; the JSON Schema is in
:mod:`project_planner.planfiles.schema`. The tolerant loader and checker are in
:mod:`project_planner.planfiles.loader`: :func:`load_folder` and :func:`check_folder`.
"""

from project_planner.planfiles.loader import (
    Loader,
    check_folder,
    load_folder,
    plan_file_paths,
    plan_found,
)

__all__ = ["Loader", "check_folder", "load_folder", "plan_file_paths", "plan_found"]
