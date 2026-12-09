import { defineContribution } from '@/app/registry'
import ResourcesView from './ResourcesView.vue'

export default defineContribution({
  views: { resources: ResourcesView },
})
