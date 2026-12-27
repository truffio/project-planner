import { flushPromises } from '@vue/test-utils'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { example, mountWithContext, startedContext } from '@/app/testing'
import type { Snapshot } from '@/contract/snapshot'
import CalendarView from './CalendarView.vue'

const mounted: Array<{ unmount(): void }> = []
afterEach(() => {
  mounted.splice(0).forEach((w) => w.unmount())
  document.body.innerHTML = ''
})

function reply(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
}

async function open(options: { token?: boolean; answer?: (body: Record<string, unknown>) => Response } = {}, snap: Snapshot = example('renovation')) {
  const sent: Record<string, unknown>[] = []
  const fetchImpl = vi.fn(async (_url: unknown, init?: RequestInit) => {
    const body = JSON.parse(String(init?.body)) as Record<string, unknown>
    sent.push(body)
    return options.answer ? options.answer(body) : reply(200, { ok: true, fingerprint: 'abcdefabcdef' })
  })
  const t = await startedContext(snap, { edits: { token: () => (options.token === false ? null : 'tok'), fetchImpl: fetchImpl as unknown as typeof fetch } })
  const wrapper = mountWithContext(CalendarView, t.ctx, { viewId: 'calendar' })
  mounted.push(wrapper)
  await flushPromises()
  return { ...t, wrapper, sent }
}

describe('working calendar view', () => {
  it('shows the settings, the defaults, holidays, exceptions and a year from the project start', async () => {
    const { wrapper } = await open()
    expect(wrapper.find('[data-testid="calendar-year-label"]').text()).toBe('2027')
    const on = wrapper.findAll('[data-testid="calendar-weekdays"] button[aria-pressed="true"]').map((b) => b.text())
    expect(on).toEqual(['Mon', 'Tue', 'Wed', 'Thu', 'Fri'])
    expect(wrapper.findAll('[data-testid="calendar-holiday"]')).toHaveLength(2)
    expect(wrapper.findAll('[data-testid="calendar-exception"]')).toHaveLength(1)
    // hours_per_day is written; workday_start takes its default
    expect(wrapper.find('[data-testid="calendar-field-hours_per_day"] [data-testid="calendar-default"]').exists()).toBe(false)
    expect(wrapper.find('[data-testid="calendar-field-workday_start"] [data-testid="calendar-default"]').exists()).toBe(true)
    expect(wrapper.find('[data-date="2027-03-26"]').attributes('data-kind')).toBe('holiday')
    expect(wrapper.find('[data-date="2027-05-08"]').attributes('data-kind')).toBe('extra')
    expect(wrapper.find('[data-date="2027-03-06"]').attributes('data-kind')).toBe('weekend')
  })

  it('sends one set_calendar edit per change, with the calendar fingerprint', async () => {
    const { wrapper, sent } = await open()
    const input = wrapper.find('#cal-hours_per_day')
    await input.setValue('7.5')
    await input.trigger('blur')
    await flushPromises()
    expect(sent).toEqual([
      { token: 'tok', op: 'set_calendar', key: 'hours_per_day', value: '7.5', fingerprint: example('renovation').project!.calendar_fingerprint },
    ])
  })

  it('toggles a weekday at once and sends the whole week', async () => {
    const { wrapper, sent } = await open()
    await wrapper.find('[data-day="Sat"]').trigger('click')
    await flushPromises()
    expect(wrapper.find('[data-day="Sat"]').attributes('aria-pressed')).toBe('true')
    expect(sent[0]).toMatchObject({ op: 'set_calendar', key: 'working_weekdays', value: 'Mon, Tue, Wed, Thu, Fri, Sat' })
    // the next edit carries the fingerprint the answer returned
    await wrapper.find('[data-day="Fri"]').trigger('click')
    await flushPromises()
    expect(sent[1]).toMatchObject({ key: 'working_weekdays', value: 'Mon, Tue, Wed, Thu, Sat', fingerprint: 'abcdefabcdef' })
  })

  it('refuses a bad value without sending it', async () => {
    const { wrapper, sent } = await open()
    const input = wrapper.find('#cal-hours_per_day')
    await input.setValue('30')
    await input.trigger('blur')
    await flushPromises()
    expect(sent).toEqual([])
    expect(wrapper.find('[data-testid="calendar-problem"]').text()).toMatch(/at most 24/)
  })

  it('adds and removes holidays as the whole list', async () => {
    const { wrapper, sent } = await open()
    const form = wrapper.find('[data-testid="calendar-add-holiday"]')
    await form.find('input[type="date"]').setValue('2027-05-03')
    await form.find('input[aria-label="Holiday name"]').setValue('Early May')
    await form.trigger('submit')
    await flushPromises()
    expect(sent[0]).toMatchObject({
      op: 'set_calendar_days',
      key: 'holidays',
      days: [
        { date: '2027-03-26', name: 'Good Friday' },
        { date: '2027-05-31', name: 'Spring bank holiday' },
        { date: '2027-05-03', name: 'Early May' },
      ],
    })
    expect(wrapper.findAll('[data-testid="calendar-holiday"]')).toHaveLength(3)
    await wrapper.find('[aria-label="Remove the holiday on 2027-03-26"]').trigger('click')
    await flushPromises()
    expect((sent[1]!.days as unknown[]).length).toBe(2)
  })

  it('takes a refused edit back and says why', async () => {
    const { wrapper } = await open({ answer: () => reply(400, { problem: { code: 'INVALID_VALUE', message: 'No.' } }) })
    await wrapper.find('[data-day="Sun"]').trigger('click')
    await flushPromises()
    expect(wrapper.find('[data-day="Sun"]').attributes('aria-pressed')).toBe('false')
    expect(wrapper.find('[data-testid="calendar-problem"]').text()).toContain('No.')
  })

  describe('when the plan changes while the owner types (#386)', () => {
    /** The next snapshot of the plan, as after a change by the assistant. */
    async function next(t: Awaited<ReturnType<typeof open>>, n: number, change: (s: Snapshot) => void = () => {}) {
      const snap = structuredClone(example('renovation'))
      snap.meta.snapshot_id = `next-${n}`
      change(snap)
      t.service.serve(snap)
      t.service.emit('ready', { snapshot_id: snap.meta.snapshot_id, state: snap.meta.state } as never)
      await flushPromises()
      expect(t.ctx.snapshot.snapshot.value!.meta.snapshot_id).toBe(snap.meta.snapshot_id)
    }
    const hours = (t: Awaited<ReturnType<typeof open>>) => t.wrapper.find<HTMLInputElement>('#cal-hours_per_day')

    it('keeps what is typed, and saves it with the fingerprint the calendar has now', async () => {
      const t = await open()
      await hours(t).setValue('7')
      await next(t, 1, (s) => {
        s.project!.calendar_fingerprint = 'bbbbbbbbbbbb' // a holiday was added, say
      })
      expect(hours(t).element.value).toBe('7')
      await hours(t).trigger('blur')
      await flushPromises()
      expect(t.sent).toMatchObject([{ key: 'hours_per_day', value: '7', fingerprint: 'bbbbbbbbbbbb' }])
    })

    it('names the state the owner started from when that very setting changed, so it is not overwritten', async () => {
      const t = await open()
      await hours(t).setValue('7')
      await next(t, 1, (s) => {
        s.project!.calendar_fingerprint = 'bbbbbbbbbbbb'
        s.project!.settings.hours_per_day.value = '6'
      })
      await hours(t).trigger('blur')
      await flushPromises()
      expect(t.sent).toMatchObject([{ value: '7', fingerprint: example('renovation').project!.calendar_fingerprint }])
    })

    it('shows the plan again once the value was sent, or after Escape', async () => {
      const t = await open()
      await hours(t).setValue('7.50')
      await hours(t).trigger('blur')
      await flushPromises()
      await next(t, 1, (s) => {
        s.project!.settings.hours_per_day.value = '7.5'
      })
      expect(hours(t).element.value).toBe('7.5')
      await hours(t).setValue('9')
      await hours(t).trigger('keydown', { key: 'Escape' })
      expect(hours(t).element.value).toBe('7.5')
      expect(t.sent).toHaveLength(1)
    })

    it('drops what is typed when another plan opens', async () => {
      const t = await open()
      await hours(t).setValue('7')
      await next(t, 1, (s) => {
        s.meta.folder = 'C:/plans/other'
      })
      expect(hours(t).element.value).toBe(example('renovation').project!.settings.hours_per_day.value)
    })
  })

  it('is read-only without an edit token', async () => {
    const { wrapper } = await open({ token: false })
    expect(wrapper.find('[data-testid="calendar-readonly"]').exists()).toBe(true)
    expect(wrapper.find('[data-testid="calendar-add-holiday"]').exists()).toBe(false)
    expect(wrapper.find('[data-day="Mon"]').attributes('disabled')).toBeDefined()
  })

  it('moves between years', async () => {
    const { wrapper } = await open()
    await wrapper.find('[data-testid="calendar-next"]').trigger('click')
    expect(wrapper.find('[data-testid="calendar-year-label"]').text()).toBe('2028')
    expect(wrapper.find('[data-date="2028-02-29"]').exists()).toBe(true)
  })
})
