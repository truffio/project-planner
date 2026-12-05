// Pure helpers of the column editing.

/** An ID for a new column, formed from its name and unique among `taken` (the optimistic display only: the service forms the real one). */
export function slugId(name: string, taken: readonly string[]): string {
  const base =
    name
      .normalize('NFKD')
      .replace(/[̀-ͯ]/g, '')
      .toLowerCase()
      .replace(/[^a-z0-9]+/g, '-')
      .replace(/^-+|-+$/g, '') || 'column'
  let id = base
  for (let n = 2; taken.includes(id); n++) id = `${base}-${n}`
  return id
}

/** The position of a column among the columns, -1 when it is not there. */
export function positionOf(columns: readonly { id: string }[], id: string): number {
  return columns.findIndex((c) => c.id === id)
}
