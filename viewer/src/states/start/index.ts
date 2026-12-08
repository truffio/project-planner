import { defineContribution } from '@/app/registry'
import StartScreen from './StartScreen.vue'

export default defineContribution({ states: { start: StartScreen } })
