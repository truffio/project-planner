// What the details panel shows in a requirement view (#365). The panel shows the selected row
// when exactly one requirement (or SOW item, or requirement of a standard) is selected; with no row,
// several rows, or a title or note selected, it shows empty: its headings and labels, no values.
import type { AppContext } from '@/app/context'
import type { RegisterOutline } from '@/contract/edit'
import type { RegisterLine } from './model'

/** Show the selection in the details panel (opening it when closed). `line` is the single selected
 *  row, if any; `count` the number of rows selected. */
export function showSelected(app: Pick<AppContext, 'commands'>, outline: RegisterOutline, line: RegisterLine | undefined, count: number): void {
  if (count === 1 && line?.record) app.commands.run('details.open', { id: line.record.id })
  else app.commands.run('details.openEmpty', { outline, several: count > 1 })
}
