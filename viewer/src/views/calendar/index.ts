import { defineContribution } from '@/app/registry'
import CalendarView from './CalendarView.vue'

export default defineContribution({
  views: { calendar: CalendarView },
})
