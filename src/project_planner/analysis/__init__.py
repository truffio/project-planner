"""Plan analysis for the viewer snapshot: display numbers, the day axis, loading and FTE.

* :mod:`.numbers`: rounding and formatting of decimals, dates and datetimes (D9, D13).
* :mod:`.axis`: the whole-week day axis shared by every daily series, non-working spans.
* :mod:`.loading`: daily loading per person (average and peak), overload spans, team
  loading in FTE with unnamed staffing needs as a separate part (§7.7, D37, D42).

Used by :func:`project_planner.snapshot.build.build_snapshot`.
"""
