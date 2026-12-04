import { flushPromises } from '@vue/test-utils'
import { afterEach, describe, expect, it } from 'vitest'
import { defineComponent, h, ref } from 'vue'
import { mountWithContext, startedContext } from '@/app/testing'
import TimeFooter from './TimeFooter.vue'
import TimeScaleHeader from './TimeScaleHeader.vue'
import { applyWheelZoom } from './useCtrlWheelZoom'
import ZoomControl from './ZoomControl.vue'
import { createTimeAxis, PRESET_PX } from './timeAxis'

const mounted: Array<{ unmount(): void }> = []
afterEach(() => {
  mounted.splice(0).forEach((w) => w.unmount())
  document.body.innerHTML = ''
})

async function control() {
  const t = await startedContext()
  t.ctx.viewport.setVisibleWidth(840)
  const wrapper = mountWithContext(ZoomControl, t.ctx)
  mounted.push(wrapper)
  const scale = () => wrapper.get('[data-testid="zoom-scale"]').text()
  return { ...t, wrapper, scale }
}

describe('zoom control', () => {
  it('names the current scale', async () => {
    const { scale } = await control()
    expect(scale()).toBe('Week')
  })

  it('steps with - and +', async () => {
    const { wrapper, scale } = await control()
    await wrapper.get('[data-testid="zoom-in"]').trigger('click')
    expect(scale()).toBe('Day')
    await wrapper.get('[data-testid="zoom-out"]').trigger('click')
    await wrapper.get('[data-testid="zoom-out"]').trigger('click')
    expect(scale()).toBe('Month')
    await wrapper.get('[data-testid="zoom-out"]').trigger('click')
    expect(scale()).toBe('Quarter')
  })

  it('moves through Day, Week, Month and Quarter with the slider', async () => {
    const { wrapper, scale } = await control()
    const slider = wrapper.get('[data-testid="zoom-slider"]')
    const seen: string[] = []
    for (const v of [1000, 600, 300, 0]) {
      await slider.setValue(v)
      seen.push(scale())
    }
    expect(seen).toEqual(['Day', 'Week', 'Month', 'Quarter'])
    expect(slider.attributes('aria-valuetext')).toBe('Quarter')
  })

  it('follows the zoom made elsewhere (menu, Ctrl+wheel)', async () => {
    const { wrapper, ctx } = await control()
    ctx.viewport.setPxPerDay(PRESET_PX.month)
    await flushPromises()
    expect(wrapper.get('[data-testid="zoom-scale"]').text()).toBe('Month')
    expect((wrapper.get('[data-testid="zoom-slider"]').element as HTMLInputElement).value).toBe(
      String(Math.round(Math.log(PRESET_PX.month / 0.4) / Math.log(72 / 0.4) * 1000)),
    )
  })

  it('fits the whole project', async () => {
    const { wrapper, ctx } = await control()
    await wrapper.get('[data-testid="zoom-fit"]').trigger('click')
    expect(ctx.viewport.pxPerDay.value * 84).toBeCloseTo(840)
  })

  it('disables a step at the end of the range', async () => {
    const { wrapper, ctx } = await control()
    ctx.viewport.setPxPerDay(0.4)
    await flushPromises()
    expect(wrapper.get('[data-testid="zoom-out"]').attributes('disabled')).toBeDefined()
    expect(wrapper.get('[data-testid="zoom-in"]').attributes('disabled')).toBeUndefined()
  })

  it('leaves rows and columns alone: it only changes the time zoom', async () => {
    const { wrapper, ctx } = await control()
    ctx.viewport.setScroll(0, 250)
    ctx.viewport.toggle('g')
    await wrapper.get('[data-testid="zoom-in"]').trigger('click')
    await wrapper.get('[data-testid="zoom-fit"]').trigger('click')
    expect(ctx.viewport.scrollTop.value).toBe(250)
    expect(ctx.viewport.isCollapsed('g')).toBe(true)
  })
})

describe('the same control everywhere', () => {
  it('has identical markup in every time view, in the footer strip below the scale', async () => {
    const { ctx } = await startedContext()
    const host = (name: string) =>
      defineComponent({
        name,
        setup: () => () =>
          h('section', [
            h(TimeScaleHeader, { axis: createTimeAxis('2027-03-01', '2027-05-23', 9), scrollLeft: 0, viewportWidth: 600 }),
            h(TimeFooter, null, { default: () => h('div', 'scrollbar') }),
          ]),
      })
    const [a, b, c] = ['Gantt', 'LoadingPerPerson', 'TeamLoading'].map((n) => {
      const w = mountWithContext(host(n), ctx)
      mounted.push(w)
      return w
    })
    const html = (w: typeof a) => w!.get('[data-testid="zoom-control"]').html()
    expect(html(b)).toBe(html(a))
    expect(html(c)).toBe(html(a))
    for (const w of [a, b, c]) {
      const children = [...w!.element.children].map((e) => e.getAttribute('data-testid'))
      expect(children).toEqual(['time-scale', 'time-footer']) // control is after the scale, not inside it
      expect(w!.get('[data-testid="time-footer"]').element.lastElementChild!.getAttribute('data-testid')).toBe('zoom-control')
      expect(w!.get('[data-testid="time-scale"]').find('[data-testid="zoom-control"]').exists()).toBe(false)
    }
  })
})

describe('Ctrl + wheel', () => {
  function wheel(init: WheelEventInit): WheelEvent {
    return new WheelEvent('wheel', { cancelable: true, bubbles: true, ...init })
  }
  it('zooms in and out around the pointer and blocks the browser page zoom', async () => {
    const { ctx } = await startedContext()
    const area = document.createElement('div')
    document.body.append(area)
    ctx.viewport.setVisibleWidth(800)
    const before = ctx.viewport.pxPerDay.value
    const up = wheel({ ctrlKey: true, deltaY: -100, clientX: 100 })
    expect(applyWheelZoom(up, area, ctx.viewport)).toBe(true)
    expect(up.defaultPrevented).toBe(true)
    expect(ctx.viewport.pxPerDay.value).toBeGreaterThan(before)
    applyWheelZoom(wheel({ ctrlKey: true, deltaY: 100, clientX: 100 }), area, ctx.viewport)
    expect(ctx.viewport.pxPerDay.value).toBeCloseTo(before, 6)
  })
  it('lets a plain wheel scroll', async () => {
    const { ctx } = await startedContext()
    const area = document.createElement('div')
    const e = wheel({ deltaY: -100 })
    expect(applyWheelZoom(e, area, ctx.viewport)).toBe(false)
    expect(e.defaultPrevented).toBe(false)
    expect(ctx.viewport.pxPerDay.value).toBe(PRESET_PX.week)
  })
  it('is attached by the composable (non-passive) to the view area', async () => {
    const { ctx } = await startedContext()
    const { useCtrlWheelZoom } = await import('./useCtrlWheelZoom')
    const Host = defineComponent({
      setup() {
        const el = ref<HTMLElement | null>(null)
        useCtrlWheelZoom(el)
        return () => h('div', { ref: el, 'data-testid': 'area' })
      },
    })
    const w = mountWithContext(Host, ctx)
    mounted.push(w)
    const before = ctx.viewport.pxPerDay.value
    w.get('[data-testid="area"]').element.dispatchEvent(wheel({ ctrlKey: true, deltaY: -120 }))
    expect(ctx.viewport.pxPerDay.value).toBeGreaterThan(before)
  })
})

describe('time scale header', () => {
  it('draws the month and day labels of the axis', async () => {
    const { ctx } = await startedContext()
    const w = mountWithContext(TimeScaleHeader, ctx, { axis: createTimeAxis('2027-03-01', '2027-05-23', 9), scrollLeft: 0, viewportWidth: 800 })
    mounted.push(w)
    const labels = w.findAll('[data-testid="time-scale-label"]').map((l) => l.text())
    expect(labels).toContain('March 2027')
    expect(labels).toContain('April')
    expect(labels).toContain('29')
    expect(w.get('[data-testid="time-scale"]').attributes('data-scale')).toBe('week')
  })
})
