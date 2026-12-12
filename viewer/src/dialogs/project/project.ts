// File > Open project… and New project…: which dialog is open, and the small pure helpers the
// dialogs and the start screen share (tested in project.test.ts).
import { ref } from 'vue'

export type ProjectDialog = 'open' | 'new'

/** The File-menu dialog shown now, if any. */
export const projectDialog = ref<ProjectDialog | null>(null)

/**
 * A short project ID proposed from the name, the same rule as the service's
 * (`project_id_from_name`): "Garden shed" -> "GARDEN-SHED", "House renovation" -> "HOUSE-RENO".
 */
export function proposeProjectId(name: string): string {
  const words = name
    .toUpperCase()
    .split(/[^A-Z0-9]+/)
    .filter(Boolean)
  if (words.length === 0) return 'PLAN'
  let out = words.slice(0, 2).join('-')
  if (out.length > 12) out = words.length === 1 ? words[0]!.slice(0, 10) : `${words[0]!.slice(0, 5)}-${words[1]!.slice(0, 4)}`
  if (!/^[A-Z]/.test(out)) out = `P${out}`
  return out.slice(0, 20)
}

/** A project ID the service accepts: a capital letter, then capitals, digits or hyphens (≤ 20). */
export function isValidProjectId(id: string): boolean {
  return /^[A-Z][A-Z0-9-]{0,19}$/.test(id)
}

/** A folder name made from the project name: characters Windows refuses are dropped. */
export function folderNameFrom(name: string): string {
  return name
    .replace(/[<>:"/\\|?*]/g, '')
    .replace(/[\u0000-\u001f]/g, '')
    .replace(/\s+/g, ' ')
    .trim()
    .replace(/[. ]+$/, '')
}

/** `parent` + `name` with the service computer's separator, without doubling it. */
export function joinPath(parent: string, name: string, separator: string): string {
  if (!parent) return name
  const trimmed = parent.endsWith('/') || parent.endsWith('\\') ? parent.slice(0, -1) : parent
  return `${trimmed}${separator}${name}`
}

/** The next Monday on or after `today` (local date), as YYYY-MM-DD: a sensible default start. */
export function nextMonday(today: Date): string {
  const d = new Date(today.getFullYear(), today.getMonth(), today.getDate())
  const add = (8 - d.getDay()) % 7
  d.setDate(d.getDate() + add)
  const pad = (n: number): string => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`
}
