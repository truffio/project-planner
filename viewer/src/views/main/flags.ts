// Which of a row's flags the main view shows (#347, #348).
//
// The main view does not complain about values it cannot work out because their input has not been
// entered yet: a task without sizing or people, a missing rate (severity 'gap'), a group that is
// incomplete because of them, a task that waits for an undated predecessor. If there is nothing to
// show, nothing is shown. Real problems of entered data stay: a dependency loop, an entry that could
// not be used, an overload. The plan's gaps are still counted in the header and listed in Details.

import type { Flag, FlagCode, Row } from '@/contract/snapshot'

/** Flags that only say some input has not been entered yet (or follow from that). */
const QUIET_CODES: ReadonlySet<FlagCode> = new Set<FlagCode>(['incomplete', 'blocked'])

/** True for a flag the main view leaves out. */
export function isQuiet(flag: Flag): boolean {
  return flag.severity === 'gap' || QUIET_CODES.has(flag.code)
}

/** The row's flags the main view shows. */
export function shownFlags(row: Row): Flag[] {
  return (row.flags ?? []).filter((f) => !isQuiet(f))
}

/** True when the row has no dates only because some input has not been entered yet. */
export function waitsForInput(row: Row): boolean {
  return (row.flags ?? []).some(isQuiet)
}
