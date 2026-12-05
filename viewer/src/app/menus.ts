// The menu bar as data: View (UI proposal S1a, wireframe menu-view-pc.svg), Project and Help. The same
// table drives the dropdowns, the keyboard shortcuts and the tests, so they cannot drift apart.
import type { CommandId, CommandMap } from './commands'
import { viewInfo, type ViewId } from './views'

export interface KeySpec {
  /** KeyboardEvent.key, compared case-insensitively. */
  key: string
  /** Shift must be held (true), not held (false), or does not matter (undefined). */
  shift?: boolean
}

/** Every shortcut is Ctrl (or Cmd on a Mac) plus one of `keys`. */
export interface Shortcut {
  /** Shown at the right of the menu entry. */
  display: string
  keys: KeySpec[]
}

/** What an entry needs to know about the app to show its state. */
export interface MenuState {
  view: ViewId
  showDependencyLines: boolean
}

export interface MenuEntry {
  /** Stable id; becomes data-testid="menu-item-<id>". */
  id: string
  label: string
  command: CommandId
  payload?: CommandMap[CommandId]
  shortcut?: Shortcut
  /** Show a check mark (current view, dependency lines on). */
  checked?: (state: MenuState) => boolean
  /** Greyed out and its shortcut off when false. */
  enabled?: (state: MenuState) => boolean
  /** Draw a separator above. */
  separatorBefore?: boolean
}

export interface Menu {
  id: string
  label: string
  entries: MenuEntry[]
}

const ctrl = (key: string, display = `Ctrl+${key.toUpperCase()}`, extra: KeySpec[] = []): Shortcut => ({
  display,
  keys: [{ key }, ...extra],
})

const viewEntry = (id: ViewId, digit: number, separatorBefore = false): MenuEntry => ({
  id: `view-${id}`,
  label: viewInfo(id).label,
  command: 'view.show',
  payload: { view: id },
  shortcut: ctrl(String(digit)),
  checked: (s) => s.view === id,
  separatorBefore,
})

const caps = (cap: keyof ReturnType<typeof viewInfo>['capabilities']) => (s: MenuState) => viewInfo(s.view).capabilities[cap]

export const FIND_SHORTCUT: Shortcut = ctrl('f')

export const MENUS: Menu[] = [
  {
    id: 'view',
    label: 'View',
    entries: [
      viewEntry('wbs-gantt', 1),
      viewEntry('wbs-only', 2),
      viewEntry('gantt-only', 3),
      viewEntry('loading-person', 4, true),
      viewEntry('team-loading', 5),
      viewEntry('requirements', 6),
      viewEntry('sprint-board', 7),
      viewEntry('organizer', 8),
      { id: 'columns', label: 'Columns…', command: 'columns.open', enabled: caps('columns'), separatorBefore: true },
      {
        id: 'zoom-in',
        label: 'Zoom in (time)',
        command: 'zoom.in',
        shortcut: ctrl('=', 'Ctrl+=', [{ key: '+' }]),
        enabled: caps('timeAxis'),
        separatorBefore: true,
      },
      {
        id: 'zoom-out',
        label: 'Zoom out (time)',
        command: 'zoom.out',
        shortcut: ctrl('-', 'Ctrl+−', [{ key: '_' }]),
        enabled: caps('timeAxis'),
      },
      { id: 'zoom-fit', label: 'Fit whole project', command: 'zoom.fit', shortcut: ctrl('0'), enabled: caps('timeAxis') },
      { id: 'expand-all', label: 'Expand all groups', command: 'tree.expandAll', enabled: caps('tree'), separatorBefore: true },
      { id: 'collapse-all', label: 'Collapse all groups', command: 'tree.collapseAll', enabled: caps('tree') },
      {
        id: 'dependency-lines',
        label: 'Show dependency lines',
        command: 'deps.toggle',
        checked: (s) => s.showDependencyLines,
        enabled: caps('dependencies'),
      },
    ],
  },
  {
    id: 'project',
    label: 'Project',
    entries: [{ id: 'project-info', label: 'Project info…', command: 'projectInfo.open' }],
  },
  {
    id: 'help',
    label: 'Help',
    entries: [{ id: 'format-guide', label: 'Plan format guide…', command: 'help.formatGuide' }],
  },
]

export const ALL_ENTRIES: MenuEntry[] = MENUS.flatMap((m) => m.entries)
