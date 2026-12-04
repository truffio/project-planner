// What Project info lists, as plain data (the component only draws it): one line per setting with its
// value in words, whether it took the default, and the file to edit. Formatting only.
import type { Project, Snapshot } from '@/contract/snapshot'
import {
  REPORT_UNIT_LABEL,
  formatDate,
  formatDecimal,
  formatMoney,
  formatWeekdays,
} from '../shared/format'

export interface InfoLine {
  id: string
  label: string
  /** One or more lines of text. */
  values: string[]
  /** Settings only: true when the files do not set it (or an invalid value fell back to it). */
  isDefault?: boolean
  /** Results only: the figure is not complete (inputs missing or entries not used). */
  incomplete?: boolean
  /** A short remark under the value. */
  note?: string | null
}

export function settingLines(project: Project): InfoLine[] {
  const s = project.settings
  return [
    { id: 'start', label: 'Project start', values: [formatDate(s.start.value, true)], isDefault: s.start.default, note: project.start_note },
    {
      id: 'working_weekdays',
      label: 'Working days',
      values: [formatWeekdays(s.working_weekdays.value)],
      isDefault: s.working_weekdays.default,
    },
    { id: 'workday_start', label: 'Workday starts', values: [s.workday_start.value], isDefault: s.workday_start.default },
    {
      id: 'hours_per_day',
      label: 'Hours per day',
      values: [`${s.hours_per_day.value} h per day`],
      isDefault: s.hours_per_day.default,
    },
    {
      id: 'working_days_per_year',
      label: 'Working days per year',
      values: [String(s.working_days_per_year.value)],
      isDefault: s.working_days_per_year.default,
    },
    {
      id: 'holidays',
      label: 'Holidays',
      values: s.holidays.value.length
        ? s.holidays.value.map((h) => `${formatDate(h.date, true)}${h.name ? ` · ${h.name}` : ''}`)
        : ['none'],
      isDefault: s.holidays.default,
    },
    {
      id: 'exceptions',
      label: 'Exceptions',
      values: s.exceptions.value.length
        ? s.exceptions.value.map(
            (e) => `${formatDate(e.date, true)} — ${e.kind === 'working' ? 'working day' : 'non-working day'}${e.name ? ` · ${e.name}` : ''}`,
          )
        : ['none'],
      isDefault: s.exceptions.default,
    },
    { id: 'currency', label: 'Currency', values: [s.currency.value], isDefault: s.currency.default },
    {
      id: 'cost_report_unit',
      label: 'Cost report unit',
      values: [REPORT_UNIT_LABEL[s.cost_report_unit.value] ?? s.cost_report_unit.value],
      isDefault: s.cost_report_unit.default,
    },
    {
      id: 'max_assignment_percent',
      label: 'Maximum assignment',
      values: [`${s.max_assignment_percent.value}% of a person's time`],
      isDefault: s.max_assignment_percent.default,
    },
  ]
}

/** Where the plan lives: format version, folder, branch. */
export function locationLines(snap: Snapshot): InfoLine[] {
  const { meta } = snap
  return [
    { id: 'plan_format', label: 'Plan format', values: [meta.plan_format ? `v${meta.plan_format}` : 'not declared'] },
    { id: 'folder', label: 'Folder', values: [meta.folder] },
    { id: 'branch', label: 'Branch', values: [meta.branch ?? 'not on a Git branch'] },
  ]
}

/** The project figures, each marked when it is not complete (never presented as final). */
export function resultLines(snap: Snapshot): InfoLine[] {
  const { totals, project } = snap
  const currency = project?.settings.currency.value ?? ''
  const lines: InfoLine[] = []
  if (totals.finish) {
    lines.push({
      id: 'finish',
      label: 'Finish',
      values: [formatDate(totals.finish, true)],
      incomplete: !totals.finish_complete,
      note: totals.finish_complete ? null : 'Some tasks have no dates yet, so the real finish may be later.',
    })
  }
  if (totals.effort_days !== null) {
    lines.push({
      id: 'effort',
      label: 'Effort',
      values: [`${formatDecimal(totals.effort_days)} person-days`],
      incomplete: !totals.effort_complete,
      note: totals.effort_complete ? null : 'Some tasks have no effort yet.',
    })
  }
  if (totals.cost !== null) {
    lines.push({
      id: 'cost',
      label: 'Cost',
      values: [`${formatMoney(totals.cost, currency)}${totals.cost_complete ? '' : '*'}`],
      incomplete: !totals.cost_complete,
      note: totals.cost_complete ? null : '* Only the costs that are known; some people or rates are missing.',
    })
  }
  return lines
}

/** The files to edit to change a setting, without repeats, project file first. */
export function filesToEdit(project: Project): string[] {
  const files = new Set<string>([project.file])
  for (const setting of Object.values(project.settings)) files.add(setting.file)
  return [...files]
}
