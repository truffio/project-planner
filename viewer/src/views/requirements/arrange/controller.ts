// The state and the actions behind the arranging parts (toolbar, drag handle, titles and notes,
// status): one controller per register view, shared by the slot components through `arrangeFor`.
//
// Every edit goes through `view.edits.submit(spec, {optimistic})`, so the display changes at once
// and is undone when the service refuses it. Keys of titles and notes (`r<index>`) change when rows
// move, so after an edit the selection is set again from the keys of the next snapshot (see
// `expectSelection`).
import type { RegisterOutline } from '@/contract/edit'
import { effectScope, reactive, ref, shallowRef, watch } from 'vue'
import type { AppContext } from '@/app/context'
import type { RowAt, RowRef } from '@/contract/edit'
import type { RegisterRow, Requirement } from '@/contract/snapshot'
import type { EditDraft, EditResult, EditSpec, SubmitOptions } from '@/stores/edits'
import type { RegisterView } from '../context'
import { requestRequirementDelete } from '../deleteRequest'
import { showSelected } from '../details'
import type { RegisterLine } from '../model'
import * as plan from './plan'

export type NewElementType = 'requirement' | 'assumption' | 'sow' | 'standard' | 'title' | 'note'

export const NEW_ELEMENT_TYPES: ReadonlyArray<{ value: NewElementType; label: string }> = [
  { value: 'requirement', label: 'Requirement' },
  { value: 'assumption', label: 'Assumption' },
  { value: 'title', label: 'Title' },
  { value: 'note', label: 'Note' },
]

/** The statement of work (#359) holds SOW items, titles and notes. */
export const NEW_SOW_ELEMENT_TYPES: ReadonlyArray<{ value: NewElementType; label: string }> = [
  { value: 'sow', label: 'SOW item' },
  { value: 'title', label: 'Title' },
  { value: 'note', label: 'Note' },
]

/** The industry standards (#363) hold requirements of a standard, titles and notes. */
export const NEW_STANDARD_ELEMENT_TYPES: ReadonlyArray<{ value: NewElementType; label: string }> = [
  { value: 'standard', label: 'Requirement of a standard' },
  { value: 'title', label: 'Title' },
  { value: 'note', label: 'Note' },
]

/** The types + Element offers in an outline. */
export function elementTypesFor(outline: RegisterOutline): ReadonlyArray<{ value: NewElementType; label: string }> {
  return outline === 'sow' ? NEW_SOW_ELEMENT_TYPES : outline === 'standards' ? NEW_STANDARD_ELEMENT_TYPES : NEW_ELEMENT_TYPES
}

/** The record kinds + Element adds (the other types are rows). */
const RECORD_TYPES: ReadonlySet<NewElementType> = new Set(['requirement', 'assumption', 'sow', 'standard'])

/** The type last chosen for + Element; it stays for as long as the page is open (S8 panel d). One per
 *  outline. */
const lastTypes = {
  requirements: ref<NewElementType>('requirement'),
  sow: ref<NewElementType>('sow'),
  standards: ref<NewElementType>('standard'),
}

/** A row being typed: it exists only on screen until Enter sends it. */
export interface Draft {
  id: number
  type: NewElementType
  text: string
  indent: number
  /** The visible row the draft is drawn below (null: at the end, with no rows). */
  domKey: string | null
  /** The row the new row goes directly below in the register (null: the top). */
  afterKey: string | null
}

export interface LastChange {
  text: string
  /** `edits.lastSavedAt` at the time: the change is shown only while it is still the last save. */
  savedAt: Date | null
}

/** What the next snapshot must hold at a position, to find the key of a row that moved or was added. */
interface Expect {
  position: number
  kind: RegisterRow['kind']
  id?: string
  text?: string
}

/** The drag in progress. */
export interface DragState {
  /** Keys of every row moving (the selected rows and the rows nested under them). */
  keys: ReadonlySet<string>
  /** The gap before `visible[gap]`; null when the pointer is not over the register. */
  gap: number | null
  refused: string | null
  /** Where to draw the drop indicator (viewport pixels), null: none. */
  indicator: { top: number; left: number; width: number } | null
}

/** The drag handle's glyph: 25% larger than the 11 px first proposed, so at least 14 px (TO #204). */
export const HANDLE_GLYPH_PX = 16

const DRAG_DISTANCE = 4

export type Controller = ReturnType<typeof createController>

export function createController(view: RegisterView, app: Pick<AppContext, 'toasts' | 'commands' | 'snapshot' | 'detailsId'>) {
  const { selection, edits } = view
  const lines = view.lines
  const lastType = lastTypes[view.outline ?? 'requirements']
  // The watchers belong to the controller, not to the component that happened to create it.
  const scope = effectScope(true)

  // --- ids of rows that were just added -----------------------------------------------------------
  // A new requirement is shown with a temporary ID and a new title or note with a temporary index
  // until the answer (ID, index and fingerprint) or the next snapshot arrives.
  const realIds = reactive(new Map<string, { id: string; fingerprint?: string }>())
  const created = new Map<string, RowRef>()
  const creating = new Map<string, Promise<unknown>>()
  const tempKeys = new Set<string>()
  let tempCounter = 0

  const settle = async (): Promise<void> => {
    if (creating.size > 0) await Promise.all([...creating.values()])
  }
  const currentLine = (line: RegisterLine): RegisterLine => {
    const key = realIds.get(line.key)?.id ?? line.key
    return lines.value.byKey.get(key) ?? line
  }
  const refOf = (line: RegisterLine): RowRef | null => created.get(line.key) ?? plan.rowRefOf(currentLine(line).row)
  const locOf = (line: RegisterLine): plan.Locator => plan.locatorOf(currentLine(line).row)
  function refsOf(set: readonly RegisterLine[]): RowRef[] | null {
    const refs = set.map(refOf)
    return refs.every((r): r is RowRef => r !== null) ? refs : null
  }

  // --- the selection -----------------------------------------------------------------------------------

  const selected = (): RegisterLine[] => selection.ordered(lines.value.all)
  /** The selected rows and the rows nested under them: what Indent, Outdent and move change. */
  const targets = (): RegisterLine[] => plan.withNested(lines.value.all, selected())

  let internal = false
  let pending: { expect: Expect[]; baseId: string | null; lastId: string | null; tries: number } | null = null
  const snapshotId = (): string | null => app.snapshot.snapshot.value?.meta.snapshot_id ?? null

  /** Only an open panel follows the selection; a closed one stays closed (#358). With no single
   *  requirement selected it shows empty (#365); a row not saved yet counts as none. */
  function syncDetails(): void {
    if (app.detailsId.value === null) return
    const key = selection.single.value
    const line = key === null ? undefined : lines.value.byKey.get(key)
    showSelected(app, view.outline, line && !tempKeys.has(line.key) ? line : undefined, line && tempKeys.has(line.key) ? 0 : selection.count.value)
  }

  /** Select exactly these rows, as the keys of the rows shown now. */
  function setSelection(keys: readonly string[], syncPanel = true): void {
    internal = true
    try {
      selection.set(keys)
      selection.anchor.value = keys[0] ?? null
      selection.focused.value = keys[keys.length - 1] ?? null
    } finally {
      internal = false
    }
    if (syncPanel) syncDetails()
  }

  // The owner clicking or moving in the register ends a wait for the next snapshot's keys, also a
  // Ctrl-click that only deselects the row just added (focus stays on it): else the new row would be
  // selected again when its snapshot comes in, and + Element would go below it (TO #201).
  scope.run(() =>
    watch(
      () => selection.touched.value,
      () => {
        if (!internal) pending = null
      },
      { flush: 'sync' },
    ),
  )

  function expectSelection(expect: Expect[]): object | null {
    const id = snapshotId()
    pending = expect.length === 0 ? null : { expect, baseId: id, lastId: id, tries: 0 }
    return pending
  }

  function resolvePending(): void {
    const p = pending
    if (!p) return
    const id = snapshotId()
    if (id === p.baseId) return
    const all = lines.value.all
    const found = p.expect.map((e) => {
      const line = all[e.position]
      if (!line || line.row.kind !== e.kind) return null
      if (e.kind === 'req' ? line.row.id !== e.id : line.row.text !== e.text) return null
      return line.key
    })
    if (found.every((k): k is string => k !== null)) {
      pending = null
      setSelection(found, false)
      return
    }
    if (id !== p.lastId) {
      p.lastId = id
      if (++p.tries >= 3) pending = null
    }
  }
  scope.run(() => watch([lines, snapshotId], resolvePending))

  const expectOf = (line: RegisterLine, position: number): Expect => {
    const row = line.row
    return row.kind === 'req' ? { position, kind: 'req', id: row.id ?? '' } : { position, kind: row.kind, text: row.text ?? '' }
  }

  // --- sending ----------------------------------------------------------------------------------------

  const lastChange = ref<LastChange | null>(null)

  async function run(
    spec: EditSpec,
    optimistic: (draft: EditDraft) => void,
    change: string,
    mine?: object | null,
    reflected?: SubmitOptions['reflected'],
  ): Promise<EditResult> {
    const result = await edits.submit(spec, reflected ? { optimistic, reflected } : { optimistic })
    if (result.status === 'ok') lastChange.value = { text: change, savedAt: edits.lastSavedAt.value }
    else if (mine && pending === mine) pending = null
    return result
  }

  const describe = (set: readonly RegisterLine[]): string => {
    if (set.length !== 1) return `${set.length} rows`
    const line = set[0]!
    return line.record ? line.record.id : `“${line.row.text ?? ''}”`
  }

  // --- indent and move ----------------------------------------------------------------------------

  async function indent(delta: 1 | -1): Promise<void> {
    const set = targets()
    if (set.length === 0) return
    const label = describe(selected())
    await settle()
    const rows = refsOf(set)
    if (!rows) return notSent(delta > 0 ? 'Not indented' : 'Not outdented')
    // The indents as they will be, from the rows shown now (set, not added: see edits.ts).
    const indents = plan.indentTargets(lines.value.all, set.map(currentLine), delta)
    const verb = delta > 0 ? 'Indented' : 'Outdented'
    // The keys of the selected rows stay: an indent changes lines in place.
    await run({ op: 'indent_rows', rows, delta }, (d) => void (indents && plan.applyIndentTargets(d.register.rows, indents)), `${verb} ${label}`)
  }

  /** A command on rows that cannot be named yet (a row just added whose answer failed): say so, never drop it silently. */
  function notSent(what: string): void {
    app.toasts.push(`${what}: a row is not saved yet. Try again in a moment.`, { kind: 'warning' })
  }

  const moveVerb = (direction: 'up' | 'down'): string => (direction === 'up' ? 'Moved up' : 'Moved down')

  function movePlanFor(direction: 'up' | 'down'): plan.MovePlan | null {
    return plan.planMoveBy(lines.value.all, lines.value.visible, targets(), direction)
  }

  async function sendMove(mp: plan.MovePlan, set: readonly RegisterLine[], chosen: readonly RegisterLine[], change: string): Promise<void> {
    await settle()
    const rows = refsOf(set)
    const after = mp.after === null ? null : refOf(mp.after)
    if (!rows || (mp.after !== null && after === null)) return notSent('Not moved')
    const locs = set.map(locOf)
    const afterLoc = mp.after === null ? null : locOf(mp.after)
    // The answer to a move names no row when no line changed: a snapshot shows it by the order.
    const moved = set.map((l) => plan.identityOf(currentLine(l).row))
    const below = mp.after === null ? null : plan.identityOf(currentLine(mp.after).row)
    const mine = expectSelection(chosen.map((l) => expectOf(l, mp.order.indexOf(l.position))))
    await run({ op: 'move_rows', rows, after }, (d) => void plan.applyMove(d.register.rows, locs, afterLoc), change, mine, (data) =>
      plan.showsMove(data.register.rows, moved, below),
    )
  }

  async function move(direction: 'up' | 'down'): Promise<void> {
    const mp = movePlanFor(direction)
    if (!mp) return
    const chosen = selected()
    await sendMove(mp, targets(), chosen, `${moveVerb(direction)} ${describe(chosen)}`)
  }

  const canMove = (direction: 'up' | 'down'): boolean => movePlanFor(direction) !== null

  // --- delete -------------------------------------------------------------------------------------------

  async function deleteSelected(): Promise<void> {
    const chosen = selected()
    if (chosen.length === 0) return
    const requirementLines = chosen.filter((l) => l.kind === 'requirement' || l.kind === 'assumption')
    const plain = chosen.filter((l) => l.kind === 'title' || l.kind === 'note')
    if (requirementLines.length > 0) {
      requestRequirementDelete(
        requirementLines.map((l) => l.row.id ?? ''),
        view,
      )
    }
    if (plain.length === 0) return
    await settle()
    const refs = plain.map(refOf)
    if (!refs.every((r): r is RowAt => r !== null && 'index' in r)) return notSent('Not deleted')
    const locs = plain.map(locOf)
    setSelection(requirementLines.map((l) => l.key))
    await run({ op: 'delete_rows', rows: refs }, (d) => plan.applyDelete(d.register.rows, locs), `Deleted ${describe(plain)}`)
  }

  // --- adding -----------------------------------------------------------------------------------------

  const draft = ref<Draft | null>(null)
  let draftCounter = 0

  /** + Element: a row to type in, directly below the selection at its indent (the end when nothing is selected). */
  function openDraft(): void {
    if (draft.value) commitDraft()
    const { all, visible } = lines.value
    const chosen = selection.ordered(visible)
    const anchor = chosen[chosen.length - 1] ?? visible[visible.length - 1] ?? null
    let after: RegisterLine | null
    if (chosen.length > 0 && anchor) after = plan.endOfBlock(all, anchor)
    else after = all[all.length - 1] ?? null
    draft.value = {
      id: ++draftCounter,
      type: lastType.value,
      text: '',
      indent: anchor?.indent ?? 0,
      domKey: anchor?.key ?? null,
      afterKey: after?.key ?? null,
    }
  }

  function cancelDraft(): void {
    draft.value = null
  }

  /** Enter or leaving the field: a row with text is sent, an empty one is dropped without a request. */
  function commitDraft(): void {
    const d = draft.value
    if (!d) return
    draft.value = null
    const text = d.text.trim()
    if (text !== '') void addElement(d, text)
  }

  async function addElement(d: Draft, text: string): Promise<void> {
    const afterLine = d.afterKey === null ? null : (lines.value.byKey.get(realIds.get(d.afterKey)?.id ?? d.afterKey) ?? lines.value.all[lines.value.all.length - 1] ?? null)
    const n = ++tempCounter
    const isRequirement = RECORD_TYPES.has(d.type)
    const tempKey = isRequirement ? `new-${n}` : `r${-n}`
    tempKeys.add(tempKey)

    const done = (async (): Promise<void> => {
      await settle()
      const after = afterLine === null ? null : refOf(afterLine)
      if (afterLine !== null && after === null) return
      const afterLoc = afterLine === null ? null : locOf(afterLine)
      const position = afterLine === null ? 0 : afterLine.position + 1
      let spec: EditSpec
      let optimistic: (draft: EditDraft) => void
      if (isRequirement) {
        const kind = d.type as 'requirement' | 'assumption' | 'sow' | 'standard'
        spec = { op: 'add_requirement', kind, after, indent: d.indent, statement: text }
        optimistic = (draft) => {
          const real = realIds.get(tempKey)
          const id = real?.id ?? tempKey
          plan.applyInsert(draft.register.rows, afterLoc, { index: null, kind: 'req', id, indent: d.indent, tags: {}, fingerprint: null, arranged: false })
          draft.requirements.records.push(newRecord(id, kind, text, real?.fingerprint ?? ''))
        }
      } else {
        const kind = d.type as 'title' | 'note'
        spec = { op: 'add_row', kind, after, indent: d.indent, text }
        optimistic = (draft) => plan.applyInsert(draft.register.rows, afterLoc, { index: -n, kind, text, indent: d.indent, tags: {}, fingerprint: null, arranged: true })
      }
      const mine = isRequirement ? null : expectSelection([{ position, kind: d.type as 'title' | 'note', text }])
      const what = d.type === 'sow' ? 'SOW item' : d.type === 'standard' ? 'requirement of a standard' : d.type
      const submitted = run(spec, optimistic, `Added ${isRequirement ? what : `${what} “${text}”`}`, mine)
      setSelection([tempKey], false)
      const result = await submitted
      if (result.status === 'ok') {
        if (isRequirement) {
          const id = result.created_id ?? result.answer.created_id
          if (id) {
            const fingerprint = result.answer.requirements?.find((r) => r.id === id)?.fingerprint
            realIds.set(tempKey, fingerprint === undefined ? { id } : { id, fingerprint })
            if (selection.single.value === tempKey) setSelection([id])
          }
        } else {
          const written = result.answer.rows?.[0]
          if (written) created.set(tempKey, { index: written.index, fingerprint: written.fingerprint })
        }
      } else if ((result.status === 'rejected' || result.status === 'failed') && !draft.value) {
        // keep what was typed: the row is offered again where it was
        draft.value = { ...d, id: ++draftCounter, text }
      }
    })()
    creating.set(tempKey, done)
    try {
      await done
    } finally {
      creating.delete(tempKey)
    }
  }

  // --- titles and notes: text in place ----------------------------------------------------------------

  /** `line` is the row as it was when the owner started typing, `now` the same row as it is shown now: its
   *  position, and so its key, can have changed meanwhile (#392). */
  async function setRowText(line: RegisterLine, text: string, now: RegisterLine = line): Promise<void> {
    const value = text.trim()
    if (value === '' || value === (currentLine(now).row.text ?? '')) return
    await settle()
    // The row as it was when the owner started typing (not as it is now): an agent's change made
    // meanwhile then gives a conflict instead of being overwritten (TO #193).
    const row = created.get(line.key) ?? plan.rowRefOf(line.row)
    if (!row || !('index' in row)) return
    const loc = locOf(now)
    await run(
      { op: 'set_row_text', row, text: value },
      (d) => {
        const at = plan.locate(d.register.rows, loc)
        if (at >= 0) d.register.rows[at]!.text = value
      },
      `Renamed ${line.kind} “${value}”`,
    )
  }

  // --- dragging --------------------------------------------------------------------------------------

  const drag = shallowRef<DragState | null>(null)
  let stopDrag: (() => void) | null = null

  const gridEl = ref<HTMLElement | null>(null)
  const rowEls = (): HTMLElement[] => [...(gridEl.value?.querySelectorAll<HTMLElement>('[data-testid="register-row"]') ?? [])]

  /** The gap (index into the visible rows) nearest to the pointer, and where its line is drawn. */
  function gapAt(clientY: number): { gap: number; top: number; left: number; width: number } | null {
    const grid = gridEl.value
    if (!grid) return null
    const els = rowEls()
    const box = grid.getBoundingClientRect()
    if (els.length === 0) return { gap: 0, top: box.top, left: box.left, width: box.width }
    let gap = els.length
    for (let i = 0; i < els.length; i++) {
      const r = els[i]!.getBoundingClientRect()
      if (clientY < r.top + r.height / 2) {
        gap = i
        break
      }
    }
    const top = gap < els.length ? els[gap]!.getBoundingClientRect().top : els[els.length - 1]!.getBoundingClientRect().bottom
    return { gap, top, left: box.left, width: box.width }
  }

  /** Pointer pressed on a row's handle: a drag starts when the pointer moves. */
  function startDrag(line: RegisterLine, event: PointerEvent): void {
    if (event.button !== 0 || stopDrag) return
    const startX = event.clientX
    const startY = event.clientY
    let active = false
    let set: RegisterLine[] = []
    let chosen: RegisterLine[] = []

    const update = (e: PointerEvent): void => {
      const at = gapAt(e.clientY)
      const keys = new Set(set.map((l) => l.key))
      if (!at) {
        drag.value = { keys, gap: null, refused: null, indicator: null }
        return
      }
      const result = plan.planDrop(lines.value.all, lines.value.visible, set, at.gap)
      drag.value = {
        keys,
        gap: at.gap,
        refused: result.kind === 'refused' ? result.reason : null,
        indicator: result.kind === 'none' ? null : { top: at.top, left: at.left, width: at.width },
      }
    }
    const onMove = (e: PointerEvent): void => {
      if (!active) {
        if (Math.hypot(e.clientX - startX, e.clientY - startY) < DRAG_DISTANCE) return
        active = true
        // dragging a row that is not selected selects it alone; a selected row drags the selection
        if (!selection.has(line.key)) {
          selection.select(line.key)
          syncDetails()
        }
        chosen = selected()
        set = plan.withNested(lines.value.all, chosen)
        document.addEventListener('selectstart', noSelect)
      }
      update(e)
    }
    const noSelect = (e: Event): void => e.preventDefault()
    const finish = (e: PointerEvent | null): void => {
      cleanup()
      if (!active) return
      // the click that follows a drag must not select the row it ends on
      const swallow = (ev: Event): void => ev.stopPropagation()
      window.addEventListener('click', swallow, { capture: true, once: true })
      setTimeout(() => window.removeEventListener('click', swallow, { capture: true }), 0)
      drag.value = null
      const at = e ? gapAt(e.clientY) : null
      if (!at) return
      const result = plan.planDrop(lines.value.all, lines.value.visible, set, at.gap)
      if (result.kind === 'refused') {
        app.toasts.push(`Not moved: ${result.reason}`, { kind: 'warning' })
      } else if (result.kind === 'move') {
        void sendMove(result.plan, set, chosen, `Moved ${describe(chosen)}`)
      }
    }
    const onUp = (e: PointerEvent): void => finish(e)
    const onKey = (e: KeyboardEvent): void => {
      if (e.key === 'Escape') {
        e.preventDefault()
        finish(null)
      }
    }
    const cleanup = (): void => {
      window.removeEventListener('pointermove', onMove)
      window.removeEventListener('pointerup', onUp)
      window.removeEventListener('pointercancel', onCancel)
      window.removeEventListener('keydown', onKey, true)
      document.removeEventListener('selectstart', noSelect)
      stopDrag = null
    }
    const onCancel = (): void => finish(null)
    window.addEventListener('pointermove', onMove)
    window.addEventListener('pointerup', onUp)
    window.addEventListener('pointercancel', onCancel)
    window.addEventListener('keydown', onKey, true)
    stopDrag = () => {
      cleanup()
      drag.value = null
    }
  }

  // --- keyboard ---------------------------------------------------------------------------------------

  /**
   * Tab and Shift+Tab indent and outdent, Alt+Up and Alt+Down move; each key does what its button does.
   * Returns whether the key was used. Not while a cell is being edited (the caller checks the target).
   */
  function onKey(event: KeyboardEvent): boolean {
    if (event.ctrlKey || event.metaKey || selection.count.value === 0) return false
    if (event.key === 'Tab' && !event.altKey) {
      void indent(event.shiftKey ? -1 : 1)
      return true
    }
    if (event.altKey && !event.shiftKey && (event.key === 'ArrowUp' || event.key === 'ArrowDown')) {
      void move(event.key === 'ArrowUp' ? 'up' : 'down')
      return true
    }
    return false
  }

  function dispose(): void {
    stopDrag?.()
    draft.value = null
    scope.stop()
  }

  return {
    view,
    lastType,
    draft,
    drag,
    gridEl,
    lastChange,
    selected,
    targets,
    canMove,
    indent,
    move,
    deleteSelected,
    openDraft,
    cancelDraft,
    commitDraft,
    setRowText,
    startDrag,
    onKey,
    dispose,
  }
}

function newRecord(id: string, kind: Requirement['kind'], statement: string, fingerprint: string): Requirement {
  return { id, kind, level: null, requirement_type: null, statement, fields: {}, file: 'requirements.yaml', line: 0, fingerprint }
}

// One controller per register view (the toolbar, the handles and the cells share it).
let controllers = new WeakMap<RegisterView, Controller>()

export function arrangeFor(view: RegisterView, app: Pick<AppContext, 'toasts' | 'commands' | 'snapshot' | 'detailsId'>): Controller {
  let controller = controllers.get(view)
  if (!controller) {
    controller = createController(view, app)
    controllers.set(view, controller)
  }
  return controller
}

/** The register view went away: stop its controller. */
export function disposeArrange(view: RegisterView): void {
  controllers.get(view)?.dispose()
  controllers.delete(view)
}

/** For tests: forget the remembered type and every controller. */
export function resetArrangeState(): void {
  lastTypes.requirements.value = 'requirement'
  lastTypes.sow.value = 'sow'
  lastTypes.standards.value = 'standard'
  controllers = new WeakMap()
}

