// Organizer view model (experiment, issue #157): group requirements and assumptions by a tree of tags
// the user builds on screen. Pure functions, tested in model.test.ts.
//
// The grouping is a tree of tag groups, nested to any depth, like folders (RFT > Project > Open point).
// A group holds the items carrying its own tag or the tag of any group nested under it, so a tag lands
// where the user placed it whatever other tags its items carry. Inside a group, items go to the
// sub-group of their tag; those carrying only the group's own tag go to "Other". Items carrying no tag
// of the tree go to a top-level "Other". Empty groups are kept (count 0) so every placement is visible.
// An item matching two sibling groups appears under both, marked. A tag appears at most once in the tree.
import type { Requirement } from '@/contract/snapshot'

export interface GroupSpec {
  tag: string
  children: GroupSpec[]
}
export type GroupTree = GroupSpec[]

export interface TagCount {
  tag: string
  count: number
}

export type FilterState = 'include' | 'exclude'

export interface GroupNode {
  kind: 'group'
  key: string
  label: string
  /** The tag of the group, or null for "Other". */
  tag: string | null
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
  /** Sibling groups that also hold this item. */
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

export function buildTree(records: readonly Requirement[], specs: GroupTree): OrganizerNode[] {
  return specs.length ? groups(records, specs, 0, '') : items(records, 0, '', [], null)
}

function items(records: readonly Requirement[], depth: number, path: string, siblings: string[], label: string | null): ItemNode[] {
  return records.map((record) => ({
    kind: 'item',
    key: `${path}#${record.id}`,
    depth,
    record,
    alsoIn: label === null ? [] : siblings.filter((t) => t !== label && (record.tags ?? []).includes(t)),
  }))
}

function subtreeTags(spec: GroupSpec): string[] {
  return [spec.tag, ...spec.children.flatMap(subtreeTags)]
}

function carriesAny(r: Requirement, tags: readonly string[]): boolean {
  return (r.tags ?? []).some((t) => tags.includes(t))
}

function groups(records: readonly Requirement[], specs: GroupTree, depth: number, path: string): GroupNode[] {
  const out: GroupNode[] = []
  const placed = new Set<string>()
  const subtree = new Map(specs.map((s) => [s.tag, subtreeTags(s)]))
  for (const spec of specs) {
    const members = records.filter((r) => carriesAny(r, subtree.get(spec.tag)!))
    members.forEach((r) => placed.add(r.id))
    const key = `${path}/${spec.tag}`
    const children = spec.children.length
      ? groups(members, spec.children, depth + 1, key)
      : members.map((record) => ({
          kind: 'item' as const,
          key: `${key}#${record.id}`,
          depth: depth + 1,
          record,
          alsoIn: specs.filter((o) => o.tag !== spec.tag && carriesAny(record, subtree.get(o.tag)!)).map((o) => o.tag),
        }))
    out.push(node(key, spec.tag, spec.tag, depth, members, children))
  }
  const others = records.filter((r) => !placed.has(r.id))
  if (others.length) {
    const key = `${path}/${OTHER}`
    out.push(node(key, OTHER, null, depth, others, items(others, depth + 1, key, [], null)))
  }
  return out
}

function node(key: string, label: string, tag: string | null, depth: number, members: Requirement[], children: OrganizerNode[]): GroupNode {
  return { kind: 'group', key, label, tag, depth, count: members.length, uncovered: members.filter((m) => m.uncovered).length, children }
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

// --- editing the grouping tree ---------------------------------------------------------------------

function clone(tree: GroupTree): GroupTree {
  return tree.map((s) => ({ tag: s.tag, children: clone(s.children) }))
}

function find(tree: GroupTree, tag: string): GroupSpec | null {
  for (const s of tree) {
    if (s.tag === tag) return s
    const hit = find(s.children, tag)
    if (hit) return hit
  }
  return null
}

function detach(tree: GroupTree, tag: string): GroupSpec | null {
  const i = tree.findIndex((s) => s.tag === tag)
  if (i >= 0) return tree.splice(i, 1)[0]!
  for (const s of tree) {
    const hit = detach(s.children, tag)
    if (hit) return hit
  }
  return null
}

/**
 * Put `tag` (with its sub-groups when it is already in the tree) under `parent` (null: top level),
 * before position `index` (default: last). Refused (tree unchanged) when `parent` is the tag itself or
 * one of its sub-groups.
 */
export function moveTag(tree: GroupTree, tag: string, parent: string | null, index?: number): GroupTree {
  if (parent === tag) return tree
  const existing = find(tree, tag)
  if (existing && parent !== null && find(existing.children, parent)) return tree
  const next = clone(tree)
  const spec = detach(next, tag) ?? { tag, children: [] }
  const list = parent === null ? next : find(next, parent)?.children
  if (!list) return tree
  list.splice(index === undefined ? list.length : Math.min(index, list.length), 0, spec)
  return next
}

/** Remove `tag` and its sub-groups. */
export function removeTag(tree: GroupTree, tag: string): GroupTree {
  const next = clone(tree)
  detach(next, tag)
  return next
}

/** The tree as rows for the grouping editor: tag, depth, parent. */
export function specRows(tree: GroupTree, depth = 0, parent: string | null = null): { tag: string; depth: number; parent: string | null }[] {
  return tree.flatMap((s) => [{ tag: s.tag, depth, parent }, ...specRows(s.children, depth + 1, s.tag)])
}

/** A stored value read back safely (anything else: empty tree; tags repeated: first kept). */
export function sanitize(value: unknown): GroupTree {
  const seen = new Set<string>()
  const walk = (v: unknown): GroupTree =>
    Array.isArray(v)
      ? v.flatMap((s) => {
          if (!s || typeof s !== 'object' || typeof (s as GroupSpec).tag !== 'string') return []
          const tag = (s as GroupSpec).tag
          if (seen.has(tag)) return []
          seen.add(tag)
          return [{ tag, children: walk((s as GroupSpec).children) }]
        })
      : []
  return walk(value)
}
