import { flushPromises } from '@vue/test-utils'
import { describe, expect, it } from 'vitest'
import { example, startedContext } from '@/app/testing'
import { cleanupOverlays, mountOverlay, textOf } from '../shared/testkit'
import ProjectInfo from './ProjectInfo.vue'

cleanupOverlays()

async function setup(name: 'renovation' | 'bad-entries' | 'empty' = 'renovation') {
  const t = await startedContext(example(name))
  const wrapper = mountOverlay(ProjectInfo, t.ctx)
  const open = async (anchor?: HTMLElement) => {
    t.ctx.commands.run('projectInfo.open', anchor ? { anchor } : undefined)
    await flushPromises()
  }
  return { ...t, wrapper, open, text: (id: string) => textOf(wrapper, id) }
}

const isDefault = (w: ReturnType<typeof mountOverlay>, id: string) => w.get(`[data-testid="info-${id}"]`).attributes('data-default') === 'true'

describe('Project info', () => {
  it('is closed until projectInfo.open', async () => {
    const { wrapper } = await setup()
    expect(wrapper.find('[data-testid="project-info"]').exists()).toBe(false)
  })

  it('shows every setting, the format version, folder and branch', async () => {
    const { open, text } = await setup()
    await open()
    expect(text('info-start')).toContain('Mon 1 Mar 2027')
    expect(text('info-working_weekdays')).toContain('Mon–Fri')
    expect(text('info-workday_start')).toContain('09:00')
    expect(text('info-hours_per_day')).toContain('8 h per day')
    expect(text('info-working_days_per_year')).toContain('220')
    expect(text('info-holidays')).toContain('Fri 26 Mar 2027 · Good Friday')
    expect(text('info-holidays')).toContain('Mon 31 May 2027 · Spring bank holiday')
    expect(text('info-exceptions')).toContain('Sat 8 May 2027 — working day')
    expect(text('info-currency')).toContain('USD')
    expect(text('info-cost_report_unit')).toContain('person-days')
    expect(text('info-max_assignment_percent')).toContain('100%')
    expect(text('info-plan_format')).toBe('v0.2')
    expect(text('info-folder')).toBe(example('renovation').meta.folder)
    expect(text('info-branch')).toBe('agent/estimates-v2')
  })

  it('marks the settings that took their default, and only those', async () => {
    const { wrapper, open } = await setup()
    await open()
    expect(isDefault(wrapper, 'start')).toBe(false)
    expect(isDefault(wrapper, 'hours_per_day')).toBe(false)
    expect(isDefault(wrapper, 'holidays')).toBe(false)
    for (const id of ['working_weekdays', 'workday_start', 'working_days_per_year', 'currency', 'cost_report_unit', 'max_assignment_percent']) {
      expect(isDefault(wrapper, id)).toBe(true)
      expect(wrapper.get(`[data-testid="info-${id}"] .mark`).text()).toBe('default')
    }
    expect(wrapper.find('[data-testid="info-hours_per_day"] .mark').exists()).toBe(false)
  })

  it('marks an invalid value that fell back to the default', async () => {
    const { wrapper, open } = await setup('bad-entries')
    await open()
    expect(isDefault(wrapper, 'hours_per_day')).toBe(true)
  })

  it('names the file to edit and offers nothing to edit', async () => {
    const { wrapper, open, text } = await setup()
    await open()
    expect(text('info-edit-note')).toBe('Read-only — edit plan.yaml to change.')
    expect(wrapper.find('input, textarea, select, [contenteditable]').exists()).toBe(false)
  })

  it('does not present incomplete totals as complete', async () => {
    const { wrapper, open, text } = await setup()
    await open()
    expect(wrapper.get('[data-testid="info-finish"]').attributes('data-incomplete')).toBe('true')
    expect(text('info-cost')).toMatch(/\*/)
    expect(text('info-cost')).toContain('incomplete')
  })

  it('closes with ✕, Esc and a click outside; the project name toggles it', async () => {
    const { wrapper, open } = await setup()
    const name = document.createElement('button')
    document.body.append(name)
    await open(name)
    await wrapper.get('[data-testid="project-info-close"]').trigger('click')
    expect(wrapper.find('[data-testid="project-info"]').exists()).toBe(false)

    await open(name)
    window.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' }))
    await flushPromises()
    expect(wrapper.find('[data-testid="project-info"]').exists()).toBe(false)

    await open(name)
    document.body.dispatchEvent(new MouseEvent('mousedown', { bubbles: true }))
    await flushPromises()
    expect(wrapper.find('[data-testid="project-info"]').exists()).toBe(false)

    await open(name)
    await open(name) // clicking the name again
    expect(wrapper.find('[data-testid="project-info"]').exists()).toBe(false)
  })

  it('says so when there is no project yet', async () => {
    const { wrapper, open } = await setup('empty')
    await open()
    expect(wrapper.find('[data-testid="project-info-none"]').exists()).toBe(true)
  })
})
