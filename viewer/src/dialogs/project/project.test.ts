// File > Open project / New project, the start screen, and the "Work with AI" page.
import { flushPromises } from '@vue/test-utils'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { nextTick } from 'vue'
import App from '@/app/App.vue'
import { example, mountWithContext, startedContext } from '@/app/testing'
import MenuBar from '@/components/shell/MenuBar.vue'
import type { NewProjectRequest, ProjectAnswer, WorkspaceApi, WorkspaceInfo } from '@/stores/workspace'
import { folderNameFrom, isValidProjectId, joinPath, nextMonday, projectDialog, proposeProjectId } from './project'

const mounted: Array<{ unmount(): void }> = []
afterEach(() => {
  mounted.splice(0).forEach((w) => w.unmount())
  projectDialog.value = null
  document.body.innerHTML = ''
})

function fakeWorkspace(overrides: Partial<WorkspaceInfo> = {}) {
  const info: WorkspaceInfo = {
    folder: null,
    recent: [{ folder: 'C:\\Plans\\Shed', name: 'Garden shed' }],
    git: true,
    picker: true,
    suggested_parent: 'C:\\Users\\Me\\Documents',
    separator: '\\',
    ...overrides,
  }
  const calls = { open: [] as string[], create: [] as NewProjectRequest[], pick: [] as string[] }
  let nextAnswer: ProjectAnswer = { ok: true, folder: 'C:\\Plans\\Shed' }
  let picked: string | null = null
  const api: WorkspaceApi = {
    info: vi.fn(async () => info),
    open: vi.fn(async (folder: string) => {
      calls.open.push(folder)
      return nextAnswer
    }),
    create: vi.fn(async (request: NewProjectRequest) => {
      calls.create.push(request)
      return nextAnswer
    }),
    pick: vi.fn(async (title: string) => {
      calls.pick.push(title)
      return picked
    }),
  }
  return {
    api,
    calls,
    refuse: (message: string) => {
      nextAnswer = { ok: false, code: 'NO_PLAN', message }
    },
    pickNext: (folder: string | null) => {
      picked = folder
    },
  }
}

async function app(options: { noProject?: boolean; workspace?: ReturnType<typeof fakeWorkspace> } = {}) {
  const ws = options.workspace ?? fakeWorkspace()
  const projectChanged = vi.fn()
  const t = await startedContext(example('renovation'), { noProject: options.noProject, workspace: ws.api, onProjectChanged: projectChanged })
  const wrapper = mountWithContext(App, t.ctx)
  mounted.push(wrapper)
  await flushPromises()
  return { ...t, wrapper, ws, projectChanged }
}

describe('helpers', () => {
  it('proposes the same project IDs as the service', () => {
    expect(proposeProjectId('House renovation')).toBe('HOUSE-RENO')
    expect(proposeProjectId('Shed')).toBe('SHED')
    expect(proposeProjectId('Garden shed')).toBe('GARDEN-SHED')
    expect(proposeProjectId('Extraordinarily')).toBe('EXTRAORDIN')
    expect(proposeProjectId('2027 budget')).toBe('P2027-BUDGET')
    expect(proposeProjectId('   ')).toBe('PLAN')
    expect(proposeProjectId('Café extension')).toBe('CAF-EXTE')
  })

  it('checks project IDs like the service', () => {
    expect(isValidProjectId('RENO')).toBe(true)
    expect(isValidProjectId('HOUSE-RENO2')).toBe(true)
    expect(isValidProjectId('reno')).toBe(false)
    expect(isValidProjectId('1RENO')).toBe(false)
    expect(isValidProjectId('A'.repeat(21))).toBe(false)
  })

  it('makes a folder name Windows accepts', () => {
    expect(folderNameFrom('Rob\'s "big" shed: phase 1/2 ')).toBe("Rob's big shed phase 12")
    expect(folderNameFrom('Plan...')).toBe('Plan')
  })

  it('joins paths with the service computer separator', () => {
    expect(joinPath('C:\\Plans', 'Shed', '\\')).toBe('C:\\Plans\\Shed')
    expect(joinPath('C:\\Plans\\', 'Shed', '\\')).toBe('C:\\Plans\\Shed')
    expect(joinPath('/home/me', 'Shed', '/')).toBe('/home/me/Shed')
  })

  it('starts new projects on the next Monday', () => {
    expect(nextMonday(new Date(2026, 11, 8))).toBe('2026-12-14') // a Tuesday
    expect(nextMonday(new Date(2026, 11, 14))).toBe('2026-12-14') // a Monday
    expect(nextMonday(new Date(2026, 11, 13))).toBe('2026-12-14') // a Sunday
  })
})

describe('without a project', () => {
  it('shows the start screen with the recent projects, and no status chip', async () => {
    const { wrapper } = await app({ noProject: true })
    expect(wrapper.find('[data-testid="app-body"]').attributes('data-body')).toBe('start')
    expect(wrapper.find('[data-testid="start-screen"]').exists()).toBe(true)
    expect(wrapper.find('[data-testid="start-recent"]').text()).toContain('Garden shed')
    expect(wrapper.find('[data-testid="status-chip"]').exists()).toBe(false)
  })

  it('opens a recent project from the start screen', async () => {
    const { wrapper, ws, projectChanged } = await app({ noProject: true })
    await wrapper.get('[data-testid="start-recent"] button').trigger('click')
    await flushPromises()
    expect(ws.calls.open).toEqual(['C:\\Plans\\Shed'])
    expect(projectChanged).toHaveBeenCalledOnce()
  })

  it('keeps only File and Help usable', async () => {
    const t = await startedContext(example('renovation'), { noProject: true, workspace: fakeWorkspace().api })
    const bar = mountWithContext(MenuBar, t.ctx)
    mounted.push(bar)
    await bar.get('[data-testid="menu-view"]').trigger('click')
    expect(bar.get('[data-testid="menu-item-view-wbs-gantt"]').attributes('disabled')).toBeDefined()
    await bar.get('[data-testid="menu-file"]').trigger('click')
    expect(bar.get('[data-testid="menu-item-file-open"]').attributes('disabled')).toBeUndefined()
    expect(bar.get('[data-testid="menu-item-file-new"]').attributes('disabled')).toBeUndefined()
    await bar.get('[data-testid="menu-help"]').trigger('click')
    expect(bar.get('[data-testid="menu-item-ai-guide"]').attributes('disabled')).toBeUndefined()
  })
})

describe('Open project', () => {
  it('opens the folder typed and reloads on it', async () => {
    const { wrapper, ws, projectChanged } = await app()
    await wrapper.get('[data-testid="menu-file"]').trigger('click')
    await wrapper.get('[data-testid="menu-item-file-open"]').trigger('click')
    await flushPromises()
    await wrapper.get('[data-testid="open-project-folder"]').setValue('  C:\\Plans\\Shed  ')
    await wrapper.get('[data-testid="open-project-dialog"]').trigger('submit')
    await flushPromises()
    expect(ws.calls.open).toEqual(['C:\\Plans\\Shed'])
    expect(projectChanged).toHaveBeenCalledOnce()
    expect(wrapper.find('[data-testid="open-project-dialog"]').exists()).toBe(false)
  })

  it('says why a folder cannot be opened and stays open', async () => {
    const ws = fakeWorkspace()
    ws.refuse('C:\\Temp holds no plan (no plan.yaml).')
    const { wrapper, projectChanged } = await app({ workspace: ws })
    projectDialog.value = 'open'
    await flushPromises()
    await wrapper.get('[data-testid="open-project-folder"]').setValue('C:\\Temp')
    await wrapper.get('[data-testid="open-project-dialog"]').trigger('submit')
    await flushPromises()
    expect(wrapper.get('[data-testid="open-project-error"]').text()).toContain('no plan.yaml')
    expect(projectChanged).not.toHaveBeenCalled()
  })

  it('opens the folder chosen with Browse…', async () => {
    const ws = fakeWorkspace()
    ws.pickNext('D:\\Work\\Bridge')
    const { wrapper } = await app({ workspace: ws })
    projectDialog.value = 'open'
    await flushPromises()
    await wrapper.get('[data-testid="open-project-browse"]').trigger('click')
    await flushPromises()
    expect(ws.calls.open).toEqual(['D:\\Work\\Bridge'])
  })

  it('hides Browse… when the system dialog is not available, and Esc closes', async () => {
    const { wrapper } = await app({ workspace: fakeWorkspace({ picker: false }) })
    projectDialog.value = 'open'
    await flushPromises()
    expect(wrapper.find('[data-testid="open-project-browse"]').exists()).toBe(false)
    window.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' }))
    await flushPromises()
    expect(wrapper.find('[data-testid="open-project-dialog"]').exists()).toBe(false)
  })

  it('answers Ctrl+O', async () => {
    const { wrapper } = await app()
    window.dispatchEvent(new KeyboardEvent('keydown', { key: 'o', ctrlKey: true }))
    await flushPromises()
    expect(wrapper.find('[data-testid="open-project-dialog"]').exists()).toBe(true)
  })
})

describe('New project', () => {
  it('fills the folder name and ID from the name and creates the project', async () => {
    const { wrapper, ws, projectChanged } = await app()
    await wrapper.get('[data-testid="menu-file"]').trigger('click')
    await wrapper.get('[data-testid="menu-item-file-new"]').trigger('click')
    await flushPromises()
    expect((wrapper.get('[data-testid="new-project-location"]').element as HTMLInputElement).value).toBe('C:\\Users\\Me\\Documents')
    await wrapper.get('[data-testid="new-project-name"]').setValue('House renovation')
    expect(wrapper.get('[data-testid="new-project-id"]').attributes('placeholder')).toBe('HOUSE-RENO')
    expect(wrapper.get('[data-testid="new-project-target"]').text()).toBe('C:\\Users\\Me\\Documents\\House renovation')
    await wrapper.get('[data-testid="new-project-start"]').setValue('2027-03-01')
    await wrapper.get('[data-testid="new-project-dialog"]').trigger('submit')
    await flushPromises()
    expect(ws.calls.create).toEqual([
      { folder: 'C:\\Users\\Me\\Documents\\House renovation', name: 'House renovation', id: 'HOUSE-RENO', start: '2027-03-01', git: true },
    ])
    expect(projectChanged).toHaveBeenCalledOnce()
  })

  it('keeps a folder name the owner typed, and checks the ID before sending', async () => {
    const { wrapper, ws } = await app()
    projectDialog.value = 'new'
    await flushPromises()
    await wrapper.get('[data-testid="new-project-folder-name"]').setValue('reno-2027')
    await wrapper.get('[data-testid="new-project-name"]').setValue('House renovation')
    expect((wrapper.get('[data-testid="new-project-folder-name"]').element as HTMLInputElement).value).toBe('reno-2027')
    await wrapper.get('[data-testid="new-project-id"]').setValue('9-bad')
    await wrapper.get('[data-testid="new-project-dialog"]').trigger('submit')
    await flushPromises()
    expect(wrapper.get('[data-testid="new-project-error"]').text()).toContain('project ID')
    expect(ws.calls.create).toEqual([])
  })

  it('shows the service refusal (a folder that is not empty)', async () => {
    const ws = fakeWorkspace({ git: false })
    ws.refuse('C:\\Users\\Me\\Documents\\Shed is not empty.')
    const { wrapper } = await app({ workspace: ws })
    projectDialog.value = 'new'
    await flushPromises()
    expect(wrapper.find('[data-testid="new-project-git"]').exists()).toBe(false)
    await wrapper.get('[data-testid="new-project-name"]').setValue('Shed')
    await wrapper.get('[data-testid="new-project-dialog"]').trigger('submit')
    await flushPromises()
    expect(ws.calls.create[0]!.git).toBe(false)
    expect(wrapper.get('[data-testid="new-project-error"]').text()).toContain('is not empty')
  })
})

describe('Work with AI', () => {
  it('stands out in the menu bar and opens the page with the project folder', async () => {
    const { wrapper, ctx } = await app()
    const button = wrapper.get('[data-testid="ai-guide-button"]')
    expect(button.text()).toBe('Work with AI')
    await button.trigger('click')
    await flushPromises()
    const page = wrapper.get('[data-testid="ai-guide"]')
    expect(page.text()).toContain('Work on your plan with an AI assistant')
    expect(wrapper.get('[data-testid="ai-guide-folder"]').text()).toBe(ctx.snapshot.folder.value)
    expect(wrapper.get('[data-testid="ai-guide-command"]').text()).toContain('claude')
    await wrapper.get('[data-testid="ai-guide-close"]').trigger('click')
    expect(wrapper.find('[data-testid="ai-guide"]').exists()).toBe(false)

    // #235: it is a dialog; the Close window button, a click outside it and Escape close it too.
    await button.trigger('click')
    await wrapper.get('[data-testid="ai-guide-close-window"]').trigger('click')
    expect(wrapper.find('[data-testid="ai-guide"]').exists()).toBe(false)
    await button.trigger('click')
    await wrapper.get('[data-testid="ai-guide"]').trigger('mousedown')
    expect(wrapper.find('[data-testid="ai-guide"]').exists()).toBe(true)
    await wrapper.get('[data-testid="ai-guide-backdrop"]').trigger('mousedown')
    expect(wrapper.find('[data-testid="ai-guide"]').exists()).toBe(false)
    await button.trigger('click')
    window.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' }))
    await nextTick()
    expect(wrapper.find('[data-testid="ai-guide"]').exists()).toBe(false)
  })

  it('gives the setup line the service says works on this computer (#402)', async () => {
    const writeText = vi.fn(async () => {})
    vi.stubGlobal('navigator', { ...navigator, clipboard: { writeText } })
    try {
      const mcp_command = '"C:\\My tools\\planner.exe" mcp'
      const { wrapper } = await app({ workspace: fakeWorkspace({ mcp_command }) })
      await wrapper.get('[data-testid="ai-guide-button"]').trigger('click')
      await flushPromises()
      const line = `claude mcp add planner -- ${mcp_command}`
      expect(wrapper.get('[data-testid="ai-guide-command"]').text()).toBe(line)
      await wrapper.get('[data-testid="ai-guide-copy"]').trigger('click')
      expect(writeText).toHaveBeenCalledWith(line)
    } finally {
      vi.unstubAllGlobals()
    }
  })

  it('points to Open project when none is open', async () => {
    const { wrapper } = await app({ noProject: true })
    await wrapper.get('[data-testid="start-ai-guide"]').trigger('click')
    await flushPromises()
    expect(wrapper.find('[data-testid="ai-guide-folder"]').exists()).toBe(false)
    expect(wrapper.get('[data-testid="ai-guide"]').text()).toContain('Open or create a project first')
  })
})

describe('the service opens another project', () => {
  it('starts over on it (the project event)', async () => {
    const { service, projectChanged } = await app()
    service.emit('project', { folder: 'C:\\Plans\\Other' })
    expect(projectChanged).toHaveBeenCalledOnce()
    expect(service.closed).toBe(true)
  })
})
