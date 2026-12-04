import { defineContribution } from '@/app/registry'
import NotShownList from './NotShownList.vue'

export default defineContribution({ overlays: [NotShownList] })
