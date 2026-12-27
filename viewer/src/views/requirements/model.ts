// The register as lines on screen: pure functions (no Vue), so the structure is easy to test.
//
// A line is one row of `register.rows` with what the view needs: its record (for requirements and
// assumptions), the outline level, and for a title whether it can be collapsed and how many rows it
// hides. Indentation is layout only (D45): a title "contains" the rows after it that are indented
// deeper, up to the next row at its own level or higher.
import type { RegisterOutline } from '@/contract/edit'
import type { Register, RegisterRow, Requirement, Requirements } from '@/contract/snapshot'

export type LineKind = 'requirement' | 'assumption' | 'title' | 'note'

export interface RegisterLine {
  /**
   * Identifies the row for selection: the requirement ID for a requirement or assumption, 'r<index>'
   * for a title or note (its position in register.yaml). A title or note that moves gets a new key:
   * after an edit, take the key from the next snapshot.
   */
  key: string
  /**
   * Identifies the row on screen (v-for key): as `key` for a requirement or assumption, the text and which
   * of that text it is for a title or note. A row added, moved or deleted above a title changes its `key`
   * but not this, so its edit box stays open with what the owner is typing (#392).
   */
  domKey: string
  row: RegisterRow
  kind: LineKind
  /** The record of a requirement or assumption; null for titles, notes and unknown IDs. */
  record: Requirement | null
  /** Outline level, 0 at the left (`row.indent`). aria-level is indent + 1. */
  indent: number
  /** Position among every line (collapsed or not), 0-based. */
  position: number
  /** A title with rows inside: can be collapsed. */
  collapsible: boolean
  collapsed: boolean
  /** Rows inside a title (all levels), also when it is open; the number shown beside a collapsed title. */
  contained: number
  /** Stable key of a title for the collapse state: its text and which of that text it is. */
  collapseKey: string | null
}

export function rowKey(row: RegisterRow): string {
  return row.kind === 'req' && row.id ? row.id : `r${row.index ?? 'x'}`
}

export function lineKind(row: RegisterRow, record: Requirement | null): LineKind {
  if (row.kind === 'title') return 'title'
  if (row.kind === 'note') return 'note'
  return record?.kind === 'assumption' ? 'assumption' : 'requirement'
}

export interface RegisterLines {
  /** Every row, in order. */
  all: RegisterLine[]
  /** The rows on screen: those inside a collapsed title left out. */
  visible: RegisterLine[]
  byKey: Map<string, RegisterLine>
}

/** The lines of the register; `collapsed` holds the collapse keys of the titles that are closed. */
export function buildLines(register: Pick<Register, 'rows'>, requirements: Pick<Requirements, 'records'>, collapsed: ReadonlySet<string>): RegisterLines {
  const records = new Map(requirements.records.map((r) => [r.id, r]))
  const seen = new Map<string, number>()
  const all: RegisterLine[] = register.rows.map((row, position) => {
    const record = row.kind === 'req' && row.id ? (records.get(row.id) ?? null) : null
    const key = rowKey(row)
    let domKey = key
    let collapseKey: string | null = null
    if (row.kind !== 'req') {
      const text = row.text ?? ''
      const n = (seen.get(`${row.kind}:${text}`) ?? 0) + 1
      seen.set(`${row.kind}:${text}`, n)
      domKey = `${row.kind}:${text}#${n}`
      if (row.kind === 'title') collapseKey = `${text}#${n}`
    }
    return {
      key,
      domKey,
      row,
      kind: lineKind(row, record),
      record,
      indent: row.indent,
      position,
      collapsible: false,
      collapsed: false,
      contained: 0,
      collapseKey,
    }
  })

  for (const line of all) {
    if (line.kind !== 'title') continue
    let n = 0
    for (let i = line.position + 1; i < all.length && all[i]!.indent > line.indent; i++) n++
    line.contained = n
    line.collapsible = n > 0
    line.collapsed = n > 0 && collapsed.has(line.collapseKey!)
  }

  const visible: RegisterLine[] = []
  let hideBelow: number | null = null
  for (const line of all) {
    if (hideBelow !== null) {
      if (line.indent > hideBelow) continue
      hideBelow = null
    }
    visible.push(line)
    if (line.collapsed) hideBelow = line.indent
  }
  return { all, visible, byKey: new Map(all.map((l) => [l.key, l])) }
}

/** Collapse keys of every title that has rows inside (collapse all). */
export function collapsibleKeys(lines: RegisterLines): string[] {
  return lines.all.filter((l) => l.collapsible).map((l) => l.collapseKey!)
}

export interface RegisterCounts {
  requirements: number
  assumptions: number
  titles: number
  notes: number
}

/** The figures of the status bar, from the rows shown (so an edit on screen counts at once). */
export function countLines(lines: RegisterLines): RegisterCounts {
  const counts: RegisterCounts = { requirements: 0, assumptions: 0, titles: 0, notes: 0 }
  for (const l of lines.all) {
    if (l.kind === 'requirement') counts.requirements++
    else if (l.kind === 'assumption') counts.assumptions++
    else if (l.kind === 'title') counts.titles++
    else counts.notes++
  }
  return counts
}

const plural = (n: number, one: string, many: string): string => `${n} ${n === 1 ? one : many}`

/** "41 requirements · 2 assumptions · 6 titles · 1 note": nothing about tasks or coverage (D48). The
 *  statement of work (#359) holds only SOW items: "12 SOW items · 3 titles · 0 notes"; the industry
 *  standards (#363) only requirements of standards: "30 requirements · 4 titles · 0 notes". */
export function summaryText(c: RegisterCounts, outline: RegisterOutline = 'requirements'): string {
  if (outline === 'sow') {
    return [plural(c.requirements, 'SOW item', 'SOW items'), plural(c.titles, 'title', 'titles'), plural(c.notes, 'note', 'notes')].join(' · ')
  }
  if (outline === 'standards') {
    return [plural(c.requirements, 'requirement', 'requirements'), plural(c.titles, 'title', 'titles'), plural(c.notes, 'note', 'notes')].join(' · ')
  }
  return [
    plural(c.requirements, 'requirement', 'requirements'),
    plural(c.assumptions, 'assumption', 'assumptions'),
    plural(c.titles, 'title', 'titles'),
    plural(c.notes, 'note', 'notes'),
  ].join(' · ')
}

/** The rows from `from` to `to` (either order) among the visible lines, for a Shift-click range. */
export function rangeKeys(visible: readonly RegisterLine[], from: string, to: string): string[] {
  const a = visible.findIndex((l) => l.key === from)
  const b = visible.findIndex((l) => l.key === to)
  if (a < 0 || b < 0) return [to]
  const [lo, hi] = a <= b ? [a, b] : [b, a]
  return visible.slice(lo, hi + 1).map((l) => l.key)
}
