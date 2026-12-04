# four-problems — each problem located and explained

Used by TO #51. All in `plan.yaml`. Exactly **four** problems (line numbers are those of the
offending key in this file):

| # | Line | Item | Field | Code | What is wrong | Expected | Fallback |
|---|---|---|---|---|---|---|---|
| 1 | 15 | `T-ROOF` (second) | `id` | `DUPLICATE_ID` | `T-ROOF` is already used (line 11) | an ID used once in the folder | left out (the second item) |
| 2 | 22 | `T-DOOR` | `after` | `UNKNOWN_REF` | no item `T-HINGES` | an existing task or milestone ID | left out (the dependency) |
| 3 | 25 | `T-FLOOR` | `duration` | `NEGATIVE_VALUE` | `-2d` is negative | a duration ≥ 0 such as `2d` | left out (task unsized) |
| 4 | 28 | `T-PAINT` | `duration` | `BAD_UNIT` | unit `m` is not accepted | hours (`h`) or days (`d`) | left out (task unsized) |

Fixing one problem removes exactly that problem from the next check. (After fixes 3 and 4 the two
tasks have no people on duration tasks: valid, no new problem.)
