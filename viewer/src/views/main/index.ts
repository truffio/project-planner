// T11: the main screen (Gantt: the WBS beside the Gantt; WBS only). One component serves both layouts, so
// switching between them keeps scroll, zoom and the expand state without remounting.
import { defineContribution } from '@/app/registry'
import MainView from './MainView.vue'

export default defineContribution({
  views: { 'wbs-gantt': MainView, 'wbs-only': MainView },
})
