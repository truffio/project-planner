// The menu bar as data: File, View (UI proposal S1a, wireframe menu-view-pc.svg), Project and Help.
// The same table drives the dropdowns, the keyboard shortcuts and the tests, so they cannot drift
// apart. Without an open project (the start screen) only File and Help work.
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
  /** A project is open (false on the start screen). */
  hasProject: boolean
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
  /** Works without an open project too (File, Help). */
  anyTime?: boolean
  /**
   * A submenu (#363): the entry opens it (hover, click, Enter or the right arrow) instead of
   * running its command; its entries are chosen as any other.
   */
  submenu?: MenuEntry[]
}

/** Whether an entry can be chosen now. */
export function isEntryEnabled(entry: MenuEntry, state: MenuState): boolean {
  if (!entry.anyTime && !state.hasProject) return false
  return !entry.enabled || entry.enabled(state)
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

// The views have no keyboard shortcut (#364): they are chosen from this menu.
const viewEntry = (id: ViewId, separatorBefore = false): MenuEntry => ({
  id: `view-${id}`,
  label: viewInfo(id).label,
  command: 'view.show',
  payload: { view: id },
  checked: (s) => s.view === id,
  separatorBefore,
})

const caps = (cap: keyof ReturnType<typeof viewInfo>['capabilities']) => (s: MenuState) => viewInfo(s.view).capabilities[cap]

export const FIND_SHORTCUT: Shortcut = ctrl('f')

export const MENUS: Menu[] = [
  {
    id: 'file',
    label: 'File',
    entries: [
      { id: 'file-open', label: 'Open project…', command: 'project.openDialog', shortcut: ctrl('o'), anyTime: true },
      { id: 'file-new', label: 'New project…', command: 'project.newDialog', anyTime: true },
    ],
  },
  {
    id: 'view',
    label: 'View',
    entries: [
      // The statement of work first (#359), then the industry standards (#363), each on its own
      // (#370): one entry whose submenu shows the view, imports a standard from a file and saves
      // one to a file.
      viewEntry('sow'),
      {
        id: 'view-standards',
        label: viewInfo('standards').label,
        command: 'view.show',
        payload: { view: 'standards' },
        checked: (s) => s.view === 'standards',
        separatorBefore: true,
        submenu: [
          { id: 'standards-show', label: 'Show', command: 'view.show', payload: { view: 'standards' } },
          { id: 'standards-import', label: 'Import standard…', command: 'standards.import' },
          { id: 'standards-save', label: 'Save standard…', command: 'standards.save' },
        ],
      },
      viewEntry('requirements', true),
      viewEntry('wbs-only', true),
      viewEntry('wbs-gantt'),
      viewEntry('sprint-board', true),
      viewEntry('calendar', true),
      viewEntry('resources'),
      viewEntry('loading-person'),
      viewEntry('team-loading'),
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
    entries: [
      { id: 'ai-guide', label: 'Work with AI…', command: 'ai.guide', anyTime: true },
      { id: 'format-guide', label: 'Plan format guide…', command: 'help.formatGuide', anyTime: true },
    ],
  },
]

/** Every entry that runs a command: those of the menus and of their submenus. */
export const ALL_ENTRIES: MenuEntry[] = MENUS.flatMap((m) => m.entries.flatMap((e) => (e.submenu ? e.submenu : [e])))
