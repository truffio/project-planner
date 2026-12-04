# structure-only — a plan before any estimate

Used by TO #59.

WBS (hierarchy and order as written; WBS numbers):

```
1     G-DESIGN    Design
1.1   T-BRIEF     Write the brief          (objective + description)
1.2   T-DRAWINGS  Drawings                 (objective)
1.3   M-DESIGN-OK Design approved          (milestone)
2     G-BUILD     Build
2.1   G-SHELL     Shell
2.1.1 T-BASE      Concrete base            (objective + description)
2.1.2 T-FRAME     Timber frame and roof
2.2   G-FITOUT    Fit-out
2.2.1 T-POWER     Power and lighting
2.2.2 T-INSULATE  Insulation and lining
3     M-READY     Office ready             (milestone)
```

Expected: **no problems** (nothing is an error). Each of the 6 tasks is flagged as missing sizing
(a gap, engine code `TASK_UNSIZED`); milestones are not flagged; the plan result is incomplete.
