import { defineContribution } from '@/app/registry'
import SprintBoard from './SprintBoard.vue'

export default defineContribution({
  views: { 'sprint-board': SprintBoard },
})
