// View > Industry standards > Import standard… and Save standard… (#363).
import { ref } from 'vue'
import type { AppContext } from '@/app/context'
import { standardName } from '@/stores/standards'

/** The Save standard dialog is open. */
export const saveDialogOpen = ref(false)

/** The file types a standard file may have (YAML text). */
export const STANDARD_FILE_TYPES = '.yaml,.yml,.txt'

/** Add the standard of a chosen file; its name is the file's name. Says how it went in a notice. */
export async function importFile(ctx: Pick<AppContext, 'standards' | 'toasts' | 'run'>, file: File): Promise<boolean> {
  const name = standardName(file.name)
  let text: string
  try {
    text = await file.text()
  } catch {
    ctx.toasts.push(`The file ${file.name} could not be read.`, { kind: 'warning' })
    return false
  }
  const answer = await ctx.standards.importStandard(name, text)
  if (!answer.ok) {
    ctx.toasts.push(`The standard was not imported: ${answer.message}`, { kind: 'warning', ttl: 10000 })
    return false
  }
  ctx.run('view.show', { view: 'standards' })
  ctx.toasts.push(`Imported the standard “${name}”.`)
  return true
}

interface SaveFilePicker {
  showSaveFilePicker?: (options: {
    suggestedName: string
    types: Array<{ description: string; accept: Record<string, string[]> }>
  }) => Promise<{ createWritable: () => Promise<{ write: (data: string) => Promise<void>; close: () => Promise<void> }> }>
}

/** Save a file where the owner chooses: the browser's save dialog where it has one, else a download.
 *  Returns false when the owner cancelled. */
export async function saveText(fileName: string, text: string, win: Window & SaveFilePicker = window): Promise<boolean> {
  if (typeof win.showSaveFilePicker === 'function') {
    try {
      const handle = await win.showSaveFilePicker({
        suggestedName: fileName,
        types: [{ description: 'Standard file', accept: { 'text/yaml': ['.yaml', '.yml'] } }],
      })
      const writable = await handle.createWritable()
      await writable.write(text)
      await writable.close()
      return true
    } catch (e) {
      if (e instanceof DOMException && e.name === 'AbortError') return false
      // no permission or not allowed here: a download still works
    }
  }
  const url = URL.createObjectURL(new Blob([text], { type: 'text/yaml' }))
  const link = win.document.createElement('a')
  link.href = url
  link.download = fileName
  link.click()
  setTimeout(() => URL.revokeObjectURL(url), 0)
  return true
}
