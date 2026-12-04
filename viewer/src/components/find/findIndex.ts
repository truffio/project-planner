// Find by name or ID (S1 element 5). The search strings are lower-cased once per snapshot; a keystroke
// is then one pass of `indexOf` over them (well under a millisecond per 1,000 rows), and only the
// best matches are sorted.
import type { Row } from '@/contract/snapshot'

export interface FindMatch {
  /** Index in snapshot.rows. */
  index: number
  row: Row
  /** Lower is better: exact ID, ID prefix, name prefix, word in the name, anywhere. */
  rank: number
}

export interface FindResult {
  matches: FindMatch[]
  /** All matches, also those beyond the limit. */
  total: number
}

export interface FindIndex {
  search(query: string, limit?: number): FindResult
}

const cache = new WeakMap<readonly Row[], FindIndex>()

export function findIndex(rows: readonly Row[]): FindIndex {
  let index = cache.get(rows)
  if (!index) {
    index = buildFindIndex(rows)
    cache.set(rows, index)
  }
  return index
}

const isWordStart = (text: string, at: number): boolean => at === 0 || /[\s\-_./·—(]/.test(text.charAt(at - 1))

export function buildFindIndex(rows: readonly Row[]): FindIndex {
  const ids = rows.map((r) => r.id.toLowerCase())
  const names = rows.map((r) => r.name.toLowerCase())

  function rankOf(i: number, q: string): number {
    const id = ids[i]!
    const name = names[i]!
    const inId = id.indexOf(q)
    const inName = name.indexOf(q)
    if (inId < 0 && inName < 0) return -1
    if (id === q) return 0
    if (inId === 0) return 1
    if (inName === 0) return 2
    if (inName > 0 && isWordStart(name, inName)) return 3
    if (inName > 0) {
      // a later occurrence may start a word ("rewir" in "electrical rewiring")
      for (let at = name.indexOf(q, inName + 1); at >= 0; at = name.indexOf(q, at + 1)) if (isWordStart(name, at)) return 3
    }
    return 4
  }

  return {
    search(query, limit = 50) {
      const q = query.trim().toLowerCase()
      if (!q) return { matches: [], total: 0 }
      const found: FindMatch[] = []
      for (let i = 0; i < rows.length; i++) {
        const rank = rankOf(i, q)
        if (rank >= 0) found.push({ index: i, row: rows[i]!, rank })
      }
      // Stable by rank, then in WBS order.
      found.sort((a, b) => a.rank - b.rank || a.index - b.index)
      return { matches: found.slice(0, limit), total: found.length }
    },
  }
}
