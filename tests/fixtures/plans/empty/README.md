# empty — a folder with no plan

Used by TO #88. The folder holds only `.gitkeep` and this README (neither is a plan file).
Expected: no `plan.yaml`, no plan: the viewer shows "No plan found" with a link to the format
guide; `planner check` reports `PLAN_FILE_MISSING` (file `""`).
