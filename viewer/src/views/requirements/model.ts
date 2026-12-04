// Tree building for the requirements view: needs -> requirements by level -> implementing WBS tasks.
// Pure functions (no Vue), so the structure is easy to test.
import type { Requirement, Requirements, Row } from '@/contract/snapshot'

export interface TreeNode {
  /** Unique per occurrence: a record with several parents appears under each, with its own key. */
  key: string
  kind: 'req' | 'task'
  /** Requirement id or row id. */
  id: string
  depth: number
  /** Keys of the ancestors, root first. */
  ancestors: string[]
  children: TreeNode[]
  record?: Requirement
  row?: Row
  /** The requirement has no children and no implementing task (the contract's flag). */
  uncovered: boolean
}

export interface RequirementsTree {
  roots: TreeNode[]
  /** Every node by key. */
  byKey: Map<string, TreeNode>
  /** Every occurrence of an id (record or task), in display order. */
  byId: Map<string, TreeNode[]>
  recordsById: Map<string, Requirement>
  /** Rows of tasks serving no requirement (informational). */
  tasksWithout: Row[]
  counts: { needs: number; requirements: number; uncovered: number; tasksWithout: number }
}

export function buildTree(reqs: Requirements | null | undefined, rowsById: ReadonlyMap<string, Row>): RequirementsTree {
  const records = reqs?.records ?? []
  const recordsById = new Map(records.map((r) => [r.id, r]))
  const byKey = new Map<string, TreeNode>()
  const byId = new Map<string, TreeNode[]>()

  function add(node: TreeNode): void {
    byKey.set(node.key, node)
    const list = byId.get(node.id)
    if (list) list.push(node)
    else byId.set(node.id, [node])
  }

  function make(record: Requirement, parentKey: string | null, depth: number, ancestors: string[]): TreeNode {
    const key = parentKey === null ? record.id : `${parentKey}/${record.id}`
    const node: TreeNode = { key, kind: 'req', id: record.id, depth, ancestors, children: [], record, uncovered: record.uncovered }
    add(node)
    const below = [...ancestors, key]
    const onPath = new Set(ancestors.map((k) => k.split('/').pop()))
    onPath.add(record.id)
    for (const childId of record.children) {
      const child = recordsById.get(childId)
      if (child && !onPath.has(childId)) node.children.push(make(child, key, depth + 1, below))
    }
    for (const taskId of record.tasks) {
      const row = rowsById.get(taskId)
      if (!row) continue
      const tnode: TreeNode = { key: `${key}/${taskId}`, kind: 'task', id: taskId, depth: depth + 1, ancestors: below, children: [], row, uncovered: false }
      add(tnode)
      node.children.push(tnode)
    }
    return node
  }

  // Roots: records without a (known) parent, in the contract's display order.
  const roots = records.filter((r) => !r.parents.some((p) => recordsById.has(p))).map((r) => make(r, null, 0, []))

  const tasksWithout = (reqs?.tasks_without_requirement ?? []).map((id) => rowsById.get(id)).filter((r): r is Row => r !== undefined)
  const needs = records.filter((r) => r.level === 'need').length
  return {
    roots,
    byKey,
    byId,
    recordsById,
    tasksWithout,
    counts: { needs, requirements: records.length - needs, uncovered: records.filter((r) => r.uncovered).length, tasksWithout: tasksWithout.length },
  }
}

export interface VisibleRow {
  node: TreeNode
  /** Expandable: has children. */
  expandable: boolean
  expanded: boolean
  /** Shown only as the path to a match in the coverage filter. */
  context: boolean
}

/** Flatten to the rows on screen: collapsed branches skipped; with `onlyUncovered`, matches and their ancestors only. */
export function visibleRows(tree: RequirementsTree, collapsed: ReadonlySet<string>, onlyUncovered: boolean): VisibleRow[] {
  const out: VisibleRow[] = []
  // With the filter, a node is kept when it or a descendant is uncovered; tasks are never matches.
  const keep = new Map<string, boolean>()
  function matches(node: TreeNode): boolean {
    let any = node.kind === 'req' && node.uncovered
    for (const c of node.children) if (matches(c)) any = true
    keep.set(node.key, any)
    return any
  }
  if (onlyUncovered) for (const r of tree.roots) matches(r)

  function walk(node: TreeNode): void {
    if (onlyUncovered && !keep.get(node.key)) return
    const kids = onlyUncovered ? node.children.filter((c) => keep.get(c.key)) : node.children
    const expandable = kids.length > 0
    const expanded = expandable && !collapsed.has(node.key)
    out.push({ node, expandable, expanded, context: onlyUncovered && !node.uncovered })
    if (expanded) for (const c of kids) walk(c)
  }
  for (const r of tree.roots) walk(r)
  return out
}

/** Keys of every node that has children (for collapse all). */
export function groupKeys(tree: RequirementsTree): string[] {
  return [...tree.byKey.values()].filter((n) => n.children.length > 0).map((n) => n.key)
}
