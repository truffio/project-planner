import { defineContribution } from '@/app/registry'
import PersonLoadingView from './PersonLoadingView.vue'
import TeamLoadingView from './TeamLoadingView.vue'

export default defineContribution({
  views: { 'loading-person': PersonLoadingView, 'team-loading': TeamLoadingView },
})
