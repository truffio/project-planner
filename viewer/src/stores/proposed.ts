// The proposed values (#261, S10): the snapshot's `proposed` list as lines for the status-bar chip and its
// list, and what clicking one does (select the item everywhere, open its details). Pure model plus a
// per-app store; it only follows the snapshot, so a confirmation or a change shows at once.
import { computed } from 'vue'
import { useAppContext, type AppContext } from '@/app/context'
import type { ProposedItemKind, ProposedValue, Snapshot } from '@/contract/snapshot'

export interface ProposedEntry {
  /** Unique within the list: item and field. */
  key: string
  item: string
  itemKind: ProposedItemKind
  /** What identifies the item on screen: the WBS number of a row, else its ID. */
  label: string
  /** The item's name; for a requirement or assumption its ID (the statement is in `value`). */
  name: string
  /** The field in words: "effort", "rate", "depends on T-DEMO"... */
  field: string
  /** The value in plain text, as the snapshot gives it. */
  value: string
  note: string | null
  by: string | null
  on: string | null
}

const FIELD_LABELS: Record<string, string> = {
  effort: 'effort',
  duration: 'duration',
  hourly_rate: 'rate',
  estimate: 'estimate',
  sprint_length: 'sprint length',
  focus_factor: 'focus factor',
  name: 'name',
  item: 'item',
  people: 'people',
  needs: 'staffing needs',
  after: 'dependencies',
  members: 'team',
}
const ENTRY_LABELS: Record<string, string> = {
  after: 'depends on',
  people: 'person',
  needs: 'need',
  members: 'team member',
}

/** A proposed value's field in words: `effort` -> "effort", `after:T-DEMO` -> "depends on T-DEMO". */
export function fieldLabel(field: string, itemKind: ProposedItemKind): string {
  const colon = field.indexOf(':')
  if (colon > 0) {
    const list = field.slice(0, colon)
    return `${ENTRY_LABELS[list] ?? list} ${field.slice(colon + 1)}`
  }
  if (field === 'item' && (itemKind === 'requirement' || itemKind === 'backlog_item')) return itemKind === 'requirement' ? 'text' : 'item'
  return FIELD_LABELS[field] ?? field
}

/** The lines of the "n proposed" list, in the snapshot's order (WBS first, then people, deliverables, backlog, records). */
export function proposedEntries(snapshot: Snapshot | null): ProposedEntry[] {
  const list: readonly ProposedValue[] = snapshot?.proposed ?? []
  if (list.length === 0) return []
  const wbs = new Map<string, string>()
  for (const row of snapshot?.rows ?? []) wbs.set(row.id, row.wbs)
  return list.map((p) => ({
    key: `${p.item}\u0000${p.field}`,
    item: p.item,
    itemKind: p.item_kind,
    label: (p.item_kind === 'row' ? wbs.get(p.item) : undefined) ?? p.item,
    name: p.name,
    field: fieldLabel(p.field, p.item_kind),
    value: p.value,
    note: p.note,
    by: p.by,
    on: p.on,
  }))
}

/** True for the kinds the details panel can open (WBS rows, backlog items, requirements and assumptions). */
function hasDetails(kind: ProposedItemKind): boolean {
  return kind === 'row' || kind === 'backlog_item' || kind === 'requirement'
}

export function createProposedStore(ctx: AppContext) {
  const entries = computed(() => proposedEntries(ctx.snapshot.snapshot.value))
  const count = computed(() => entries.value.length)

  /** Select the item in every view (scrolled into sight) and open its details when it has some. */
  function select(entry: Pick<ProposedEntry, 'item' | 'itemKind'>): void {
    ctx.selection.select(entry.item, { reveal: true })
    if (hasDetails(entry.itemKind)) ctx.commands.run('details.open', { id: entry.item })
    else ctx.commands.run('details.close')
  }

  return { entries, count, select }
}

export type ProposedStore = ReturnType<typeof createProposedStore>

const stores = new WeakMap<AppContext, ProposedStore>()

/** The proposed-values store of an app context (one per context, created on first use). */
export function proposedFor(ctx: AppContext): ProposedStore {
  let store = stores.get(ctx)
  if (!store) stores.set(ctx, (store = createProposedStore(ctx)))
  return store
}

/** In a component: the proposed values of the running app. */
export function useProposed(): ProposedStore {
  return proposedFor(useAppContext())
}
