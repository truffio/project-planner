// A value the owner just changed, shown until the snapshot holds it (calendar and people edits have no
// optimistic display in the edits store: their data is not the register's). `set` shows the new value at
// once; it gives way when the snapshot's value equals it, or when the edit fails (`clear`).
import { computed, shallowRef, watch, type ComputedRef, type ShallowRef } from 'vue'

export interface Pending<T> {
  value: ComputedRef<T>
  /** True while a value set here is not yet in the snapshot. */
  waiting: ComputedRef<boolean>
  set(value: T): void
  clear(): void
}

export function usePending<T>(source: () => T, same: (a: T, b: T) => boolean = (a, b) => JSON.stringify(a) === JSON.stringify(b)): Pending<T> {
  const override: ShallowRef<{ value: T } | null> = shallowRef(null)
  watch(source, (now) => {
    if (override.value && same(override.value.value, now)) override.value = null
  })
  return {
    value: computed(() => (override.value ? override.value.value : source())),
    waiting: computed(() => override.value !== null),
    set(value: T) {
      override.value = same(value, source()) ? null : { value }
    },
    clear() {
      override.value = null
    },
  }
}
