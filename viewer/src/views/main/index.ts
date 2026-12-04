// T11: the main screen (WBS + Gantt, WBS only, Gantt only). One component serves the three layouts, so
// switching between them keeps scroll, zoom and the expand state without remounting.
import { defineContribution } from '@/app/registry'
import MainView from './MainView.vue'

export default defineContribution({
  views: { 'wbs-gantt': MainView, 'wbs-only': MainView, 'gantt-only': MainView },
})
