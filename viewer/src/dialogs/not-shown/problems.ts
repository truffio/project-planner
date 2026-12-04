// One snapshot problem as the list shows it. Formatting only; the wording is the builder's.
import type { Problem } from '@/contract/snapshot'

export interface ProblemView {
  code: string
  file: string
  line: number | null
  /** "tasks/construction.yaml:41" */
  where: string
  /** "T-123 Carpentry and shelving", or null when the entry belongs to no item (an unreadable file). */
  item: string | null
  /** The entry as written: "depends_on: T-129", "hours_per_day: 25". */
  entry: string | null
  /** What is wrong, in plain words. */
  message: string
  expected: string | null
  fallback: Problem['fallback']
  /** "Left out", "Default used" or "Used as written" (a warning only). */
  fallbackLabel: string
  /** What was done instead, e.g. "dependency ignored". */
  fallbackText: string
}

export const FALLBACK_LABEL: Record<Problem['fallback'], string> = {
  left_out: 'Left out',
  default_used: 'Default used',
  reported: 'Used as written',
}

export function describeProblem(p: Problem): ProblemView {
  const item = p.item ? (p.item_name && p.item_name.toLowerCase() !== p.item.toLowerCase() ? `${p.item} ${p.item_name}` : (p.item_name ?? p.item)) : null
  const entry = p.field ? (p.value !== null ? `${p.field}: ${p.value}` : p.field) : null
  return {
    code: p.code,
    file: p.file,
    line: p.line,
    where: p.line !== null ? `${p.file}:${p.line}` : p.file,
    item,
    entry,
    message: p.message,
    expected: p.expected,
    fallback: p.fallback,
    fallbackLabel: FALLBACK_LABEL[p.fallback],
    fallbackText: p.fallback_text,
  }
}
