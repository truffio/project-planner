// What the register view shares with the components plugged into its slots (toolbar, editable cells):
// provided by RequirementsView, passed to every slot as the prop `view`, and available with
// `useRegisterView()` in any component below the view.
import type { RegisterOutline } from '@/contract/edit'
import { inject, type ComputedRef, type InjectionKey } from 'vue'
import type { RegisterColumn, Register, Requirements, RequirementsLayout } from '@/contract/snapshot'
import type { EditsStore } from '@/stores/edits'
import type { RegisterLines } from './model'
import type { RegisterSelection } from './selection'

export interface RegisterView {
  /** The rows selected (keys are RegisterLine.key). */
  selection: RegisterSelection
  /** The edit client: send edits with `edits.submit(...)`. */
  edits: EditsStore
  /** Which outline is shown: the requirements register, the statement of work (#359) or the
   *  industry standards (#363). */
  outline: RegisterOutline
  /** The register as shown: the snapshot's, with the edits not yet reflected applied (edits.view). */
  register: ComputedRef<Register>
  requirements: ComputedRef<Requirements>
  columns: ComputedRef<RegisterColumn[]>
  /** Every row; `visible` leaves out the rows inside collapsed titles. */
  lines: ComputedRef<RegisterLines>
  layout: ComputedRef<RequirementsLayout>
  /**
   * The register may be edited: the page has its edit token and the layout is not 'legacy'. Slots are
   * only rendered when true, so a component in a slot never has to check.
   */
  editable: ComputedRef<boolean>
  /** Open or close a title (its collapse key). */
  toggleCollapse(collapseKey: string): void
  isCollapsed(collapseKey: string): boolean
}

export const REGISTER_VIEW: InjectionKey<RegisterView> = Symbol('project-planner.register-view')

export function useRegisterView(): RegisterView {
  const view = inject(REGISTER_VIEW)
  if (!view) throw new Error('useRegisterView() works only below the Requirements view.')
  return view
}
