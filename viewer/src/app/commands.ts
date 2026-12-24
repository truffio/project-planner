// Commands: the one way the shell (menus, shortcuts, header, status bar) asks other parts of the
// viewer to do something. A command has an id and an optional payload. Any number of handlers can
// listen (`on`); `run` tells the caller whether anybody did, so a menu entry nobody handles yet is a
// visible placeholder rather than a silent no-op.
//
// The shell itself handles view.show, zoom.*, tree.* and deps.toggle (see wiring.ts). Later tasks
// handle the rest: columns.open, projectInfo.open, notShown.open, details.open / details.close,
// find.focus, help.formatGuide.
import type { RegisterOutline } from '@/contract/edit'
import type { ViewId } from './views'

export interface CommandMap {
  /** Switch the view. */
  'view.show': { view: ViewId }
  /** Open the Columns dialog (T12). */
  'columns.open': void
  /** Time zoom: one step finer / coarser, or fit the whole project. The shared viewport store changes. */
  'zoom.in': void
  'zoom.out': void
  'zoom.fit': void
  /** Expand / collapse every WBS group. The shared viewport store changes. */
  'tree.expandAll': void
  'tree.collapseAll': void
  /** Show or hide dependency lines. The view store changes. */
  'deps.toggle': void
  /** Open Project info (T12). `anchor` is the element to position the popover next to, if any. */
  'projectInfo.open': { anchor?: HTMLElement | null } | void
  /** Open the "items not shown" list (T12). */
  'notShown.open': { anchor?: HTMLElement | null } | void
  /** Focus the Find box (T11). Unhandled: the browser's own find keeps working. */
  'find.focus': void
  /** Open the plan-format guide (T12). */
  'help.formatGuide': void
  /** File > Open project…: the dialog to open another plan folder. */
  'project.openDialog': void
  /** File > New project…: the dialog to create a plan folder from scratch. */
  'project.newDialog': void
  /** View > Industry standards > Import standard…: choose a standard file and add it (#363). */
  'standards.import': void
  /** View > Industry standards > Save standard…: choose a standard and save it to a file (#363). */
  'standards.save': void
  /** The "Work with AI" page: how to change the plan with an AI assistant. */
  'ai.guide': void
  /**
   * Open the details panel (T12) of a WBS row or a sprint backlog item (double-click in a view);
   * `id` is the row or item id.
   */
  'details.open': { id: string }
  /** Close the details panel. */
  'details.close': void
  /**
   * Open the details panel of a requirement view empty (#365): its headings and labels with no
   * values, when no row or several rows are selected (`several`). `outline` gives the tag columns.
   */
  'details.openEmpty': { outline: RegisterOutline; several: boolean }
}

export type CommandId = keyof CommandMap
type Payload<K extends CommandId> = CommandMap[K]
type Handler<K extends CommandId> = (payload: Payload<K>) => void

export interface CommandBus {
  /** Listen to a command. Returns the function that stops listening. */
  on<K extends CommandId>(id: K, handler: Handler<K>): () => void
  /** Run a command. Returns true when at least one handler took it. */
  run<K extends CommandId>(id: K, ...payload: Payload<K> extends void ? [] : [Payload<K>?]): boolean
  /** True when somebody listens to the command. */
  has(id: CommandId): boolean
}

export function createCommandBus(): CommandBus {
  const handlers = new Map<CommandId, Set<Handler<CommandId>>>()
  return {
    on(id, handler) {
      let set = handlers.get(id)
      if (!set) handlers.set(id, (set = new Set()))
      set.add(handler as Handler<CommandId>)
      return () => {
        set.delete(handler as Handler<CommandId>)
      }
    },
    run(id, ...payload) {
      const set = handlers.get(id)
      if (!set || set.size === 0) return false
      for (const handler of [...set]) handler(payload[0] as never)
      return true
    },
    has(id) {
      return (handlers.get(id)?.size ?? 0) > 0
    },
  }
}
