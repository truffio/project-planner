// T11: the Find box, at the right end of the menu bar on every screen (Ctrl+F focuses it).
import { defineContribution } from '@/app/registry'
import FindBox from './FindBox.vue'

export default defineContribution({ menubar: [FindBox] })
