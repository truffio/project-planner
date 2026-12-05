// Organizer view model (experiment, issue #157): group requirements and assumptions by tags the user
// arranges on screen. Pure functions, tested in model.test.ts.
//
// A grouping is a list of levels; each level is an ordered list of tags. At a level, every tag is a
// group (in the order given) holding the items that carry it; items carrying none of the level's
// tags go into "Other". An item carrying two tags of one level appears in both groups, marked.
// Levels nest in order. No levels: a flat list.
import type { Requirement } from '@/contract/snapshot'

export type Grouping = string[][]

export interface TagCount {
  tag: string
  count: number
}

export type FilterState = 'include' | 'exclude'

export interface GroupNode {
  kind: 'group'
  key: string
  label: string
  depth: number
  count: number
  uncovered: number
  children: OrganizerNode[]
}

export interface ItemNode {
  kind: 'item'
  key: string
  depth: number
  record: Requirement
  /** Other groups of the same level that also hold this item. */
  alsoIn: string[]
}

export type OrganizerNode = GroupNode | ItemNode

export const OTHER = 'Other'

/** Every tag used by the records, in first-seen order, with how many records carry it. */
export function tagPalette(records: readonly Requirement[]): TagCount[] {
  const counts = new Map<string, number>()
  for (const r of records) for (const t of r.tags ?? []) counts.set(t, (counts.get(t) ?? 0) + 1)
  return [...counts].map(([tag, count]) => ({ tag, count }))
}

/** Records passing the tag filter: every included tag present, no excluded tag present. */
export function applyFilter(records: readonly Requirement[], filter: ReadonlyMap<string, FilterState>): Requirement[] {
  const inc = [...filter].filter(([, s]) => s === 'include').map(([t]) => t)
  const exc = [...filter].filter(([, s]) => s === 'exclude').map(([t]) => t)
  return records.filter((r) => {
    const tags = r.tags ?? []
    return inc.every((t) => tags.includes(t)) && !exc.some((t) => tags.includes(t))
  })
}

/** The grouping with empty levels and tags repeated across levels removed (first place wins). */
export function normalise(grouping: Grouping): Grouping {
  const seen = new Set<string>()
  const out: Grouping = []
  for (const level of grouping) {
    const kept = level.filter((t) => !seen.has(t) && (seen.add(t), true))
    if (kept.length) out.push(kept)
  }
  return out
}

export function buildTree(records: readonly Requirement[], grouping: Grouping): OrganizerNode[] {
  return build(records, normalise(grouping), 0, '')
}

function build(records: readonly Requirement[], levels: Grouping, depth: number, path: string): OrganizerNode[] {
  if (!levels.length) return records.map((record) => ({ kind: 'item', key: `${path}#${record.id}`, depth, record, alsoIn: [] }))
  const [level, ...rest] = levels as [string[], ...string[][]]
  const out: OrganizerNode[] = []
  const placed = new Set<string>()
  for (const tag of level) {
    const members = records.filter((r) => (r.tags ?? []).includes(tag))
    if (!members.length) continue
    members.forEach((r) => placed.add(r.id))
    out.push(group(tag, members, rest, depth, `${path}/${tag}`, level))
  }
  const others = records.filter((r) => !placed.has(r.id))
  if (others.length) out.push(group(OTHER, others, rest, depth, `${path}/${OTHER}`, level))
  return out
}

function group(label: string, members: Requirement[], rest: Grouping, depth: number, key: string, level: string[]): GroupNode {
  const children = build(members, rest, depth + 1, key)
  if (!rest.length && label !== OTHER) {
    for (const child of children) {
      if (child.kind === 'item') child.alsoIn = level.filter((t) => t !== label && (child.record.tags ?? []).includes(t))
    }
  }
  return {
    kind: 'group',
    key,
    label,
    depth,
    count: members.length,
    uncovered: members.filter((m) => m.uncovered).length,
    children,
  }
}

/** Rows to draw: depth-first, skipping the children of collapsed groups. */
export function visibleRows(nodes: readonly OrganizerNode[], collapsed: ReadonlySet<string>): OrganizerNode[] {
  const out: OrganizerNode[] = []
  const walk = (list: readonly OrganizerNode[]) => {
    for (const n of list) {
      out.push(n)
      if (n.kind === 'group' && !collapsed.has(n.key)) walk(n.children)
    }
  }
  walk(nodes)
  return out
}

/** All group keys (for Collapse all). */
export function groupKeys(nodes: readonly OrganizerNode[]): string[] {
  const out: string[] = []
  const walk = (list: readonly OrganizerNode[]) => {
    for (const n of list) if (n.kind === 'group') out.push(n.key), walk(n.children)
  }
  walk(nodes)
  return out
}

/** Move `tag` to level `level` before position `index` (a new level when `level` = levels count). */
export function placeTag(grouping: Grouping, tag: string, level: number, index?: number): Grouping {
  const next = grouping.map((l) => l.filter((t) => t !== tag))
  if (level >= next.length) next.push([tag])
  else {
    const row = next[level]!
    row.splice(index === undefined ? row.length : Math.min(index, row.length), 0, tag)
  }
  return normalise(next)
}

export function removeTag(grouping: Grouping, tag: string): Grouping {
  return normalise(grouping.map((l) => l.filter((t) => t !== tag)))
}
