// What the status chip and the status bar say (UI proposal S1, S4; wireframe states-pc.svg), as pure
// functions of the snapshot store, so they are easy to test.
import type { ErrorEvent, Snapshot } from '@/contract/snapshot'
import { authorWords } from '@/stores/changes'
import type { Connection } from '@/stores/snapshot'

export type ChipKind =
  | 'connecting'
  | 'unreachable'
  | 'recalculating'
  | 'error'
  | 'empty'
  | 'not-shown'
  | 'incomplete'
  | 'ready'

export interface ChipModel {
  kind: ChipKind
  label: string
  /** Tooltip / longer explanation. */
  title: string
  /** True when clicking the chip does something (the not-shown list). */
  clickable: boolean
}

export interface ChipInput {
  snapshot: Snapshot | null
  pending: boolean
  buildError: ErrorEvent | null
  loadError: string | null
  connection: Connection
}

export function plural(n: number, one: string, many = `${one}s`): string {
  return `${n} ${n === 1 ? one : many}`
}

/** HH:MM of a timestamp, as written (plan-local, no time-zone conversion). */
export function clock(timestamp: string): string {
  return timestamp.length >= 16 ? timestamp.slice(11, 16) : timestamp
}

export function chipModel(input: ChipInput): ChipModel {
  const { snapshot, pending, buildError, loadError, connection } = input
  if (!snapshot) {
    return loadError
      ? { kind: 'unreachable', label: 'Service not reachable · retrying…', title: loadError, clickable: false }
      : { kind: 'connecting', label: 'Connecting…', title: 'Waiting for the service', clickable: false }
  }
  if (connection === 'lost' || loadError) {
    return {
      kind: 'unreachable',
      label: 'Connection lost · retrying…',
      title: 'The service is not answering. What you see is the last result received; it reconnects by itself.',
      clickable: false,
    }
  }
  if (pending) {
    return {
      kind: 'recalculating',
      label: '↻ Recalculating…',
      title: 'A file changed; results are being refreshed. Previous results stay visible.',
      clickable: false,
    }
  }
  if (buildError) {
    return {
      kind: 'error',
      label: '⚠ Last change not calculated',
      title: `${buildError.message} The previous results stay visible.`,
      clickable: false,
    }
  }
  const { meta, totals } = snapshot
  if (meta.state === 'empty') {
    return { kind: 'empty', label: 'No plan found', title: 'There is no plan in this folder yet.', clickable: false }
  }
  const gaps = totals.counts.gaps
  const notShown = totals.counts.not_shown
  const gapText = gaps > 0 ? ` · ${plural(gaps, 'gap')}` : ''
  if (notShown > 0) {
    return {
      kind: 'not-shown',
      label: `${plural(notShown, 'item')} not shown${gapText}`,
      title: "Some items can't be used as written; click to see which and why.",
      clickable: true,
    }
  }
  // Warnings about values used as written (problems with fallback `reported`): the chip names them and
  // opens the same list; they never make the plan incomplete.
  const warnings = (snapshot.problems ?? []).filter((p) => p.fallback === 'reported').length
  const warningText = warnings > 0 ? ` · ${plural(warnings, 'warning')}` : ''
  const warningTitle = warnings > 0 ? ' Click to see the warnings about entries used as written.' : ''
  if (meta.state === 'incomplete') {
    return {
      kind: 'incomplete',
      label: `Incomplete${gapText}${warningText}`,
      title: `Some tasks lack inputs; they are flagged in the Status column, never guessed.${warningTitle}`,
      clickable: warnings > 0,
    }
  }
  return {
    kind: 'ready',
    label: `Up to date · ${clock(meta.generated_at)}${warningText}`,
    title: `Results match the files.${warningTitle}`,
    clickable: warnings > 0,
  }
}

/** The status bar: counts, plan format, last change. Segments are shown separated by " | ". */
export function statusBarSegments(snapshot: Snapshot | null, lastChangeText: string | null = null): string[] {
  if (!snapshot) return []
  const { meta, totals } = snapshot
  if (meta.state === 'empty') return ['No plan found in this folder']
  const c = totals.counts
  const segments = [
    [plural(c.nodes, 'node'), plural(c.tasks, 'task'), plural(c.milestones, 'milestone'), plural(c.gaps, 'gap')].join(' · '),
  ]
  if (meta.plan_format) segments.push(`Plan format v${meta.plan_format}`)
  if (lastChangeText) {
    // A change announced by the service while the page was open (S11): the items and who changed them.
    segments.push(`Last change: ${lastChangeText}`)
  } else if (meta.last_change) {
    const { file, time, author, by, summary } = meta.last_change
    // After a restart `by` is not known: the file and the Git author are all there is.
    if (by && summary) segments.push(`Last change: ${summary}, by ${authorWords(by)}, ${clock(time)}`)
    else segments.push(`Last change: ${file} at ${clock(time)}${author ? ` by ${author}` : ''}`)
  }
  return segments
}
