// Per-folder UI preferences, kept in the browser (localStorage) and never in the plan files: the viewer
// is read-only (D30). Keyed by `meta.folder`, so each plan folder remembers its own choices.
//
// Keys in use (add yours here so they do not collide):
//   view             ViewId of the view last shown            (shell)
//   dependencyLines  boolean                                  (shell)
//   columns          string[] of visible WBS column ids, in order (T12, Columns dialog)
//   loadingPerson    person id shown in Loading per person, or null (T13)
//   teamMeasure      'fte' | 'percent': Team loading measure (T13)
//   teamIncludeNamed boolean: Team loading counts named people (T13)
//   teamIncludeNeeds boolean: Team loading counts unnamed staffing needs (T13)
//   registerWidths   {column key: px} of the Requirements register's columns (#356)
//   sowRegisterWidths {column key: px} of the Statement of work's columns (#356)
import { computed, reactive, ref, type Ref } from 'vue'

export const PREFS_STORAGE_KEY = 'project-planner.viewer.prefs.v1'

type FolderPrefs = Record<string, unknown>

export interface PrefsOptions {
  storage?: Pick<Storage, 'getItem' | 'setItem'> | null
}

function defaultStorage(): PrefsOptions['storage'] {
  try {
    return typeof localStorage === 'undefined' ? null : localStorage
  } catch {
    return null // storage blocked
  }
}

export function createPrefsStore(options: PrefsOptions = {}) {
  const storage = options.storage === undefined ? defaultStorage() : options.storage
  const data = reactive<Record<string, FolderPrefs>>({})
  /** The plan folder the preferences apply to (meta.folder); null until the first snapshot. */
  const folder: Ref<string | null> = ref(null)

  try {
    const raw = storage?.getItem(PREFS_STORAGE_KEY)
    if (raw) {
      const parsed: unknown = JSON.parse(raw)
      if (parsed && typeof parsed === 'object') Object.assign(data, parsed)
    }
  } catch {
    // unreadable stored value: start empty
  }

  function persist(): void {
    try {
      storage?.setItem(PREFS_STORAGE_KEY, JSON.stringify(data))
    } catch {
      // quota or blocked: preferences just last for this session
    }
  }

  function setFolder(value: string | null): void {
    folder.value = value
  }

  /** The stored value for the current folder, or `fallback` (also while the folder is unknown). */
  function get<T>(key: string, fallback: T): T {
    const f = folder.value
    if (f === null) return fallback
    const value = data[f]?.[key]
    return value === undefined ? fallback : (value as T)
  }

  /** Store a value for the current folder. Ignored while the folder is unknown. */
  function set(key: string, value: unknown): void {
    const f = folder.value
    if (f === null) return
    const prefs = data[f] ?? (data[f] = {})
    prefs[key] = value
    persist()
  }

  /** Forget one key (or, without a key, everything) for the current folder. */
  function reset(key?: string): void {
    const f = folder.value
    if (f === null || !data[f]) return
    if (key === undefined) delete data[f]
    else delete data[f]![key]
    persist()
  }

  /** A reactive, writable view of one key: `const columns = prefs.ref('columns', DEFAULTS)`. */
  function refFor<T>(key: string, fallback: T) {
    return computed<T>({
      get: () => get(key, fallback),
      set: (value) => set(key, value),
    })
  }

  return { folder, setFolder, get, set, reset, ref: refFor }
}

export type PrefsStore = ReturnType<typeof createPrefsStore>
