import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount, shallowMount } from '@vue/test-utils'
import App from '../src/App.vue'
import SettingsHub from '../src/views/SettingsHub.vue'
import SettingsView from '../src/views/SettingsView.vue'
import UsersView from '../src/views/UsersView.vue'
import LogsView from '../src/views/LogsView.vue'
import PlaybackView from '../src/views/PlaybackView.vue'
import MediaCard from '../src/components/MediaCard.vue'
import DiscoverView from '../src/views/DiscoverView.vue'
import { api } from '../src/api/client'
import { applyIdentity, clearIdentity } from '../src/composables/usePermissions'

vi.mock('../src/api/client', () => ({ setToken: vi.fn(), api: {
  authStatus: vi.fn(), listSubscriptions: vi.fn(), logout: vi.fn(), listUsers: vi.fn(),
  createUser: vi.fn(), updateUser: vi.fn(), deleteUser: vi.fn(), listLogs: vi.fn(),
  clearScheduleLogs: vi.fn(), playbackStatus: vi.fn(), playbackFiles: vi.fn(), clearPlaybackLogs: vi.fn(),
  getBoard: vi.fn(),
} }))
const customer = { id: 'c1', username: 'customer', role: 'user', authenticated: true, enabled: true, permissions: ['discover'] }
const owner = { ...customer, id: 'owner', username: 'admin', role: 'admin', is_owner: true }
let wrappers = []
const render = (component, options = {}, shallow = false) => {
  const w = (shallow ? shallowMount : mount)(component, options); wrappers.push(w); return w
}
const button = (w, text) => w.findAll('button').find(b => b.text().includes(text))
const labels = w => w.get('[aria-label="主导航"]').findAll('button').map(b => b.text())
const sections = w => w.findAll('details.settings-section').map(d => d.get('summary').text())
async function toggleSection(w, title, open = true) {
  const section = w.findAll('details.settings-section').find(d => d.get('summary').text() === title)
  section.element.open = open
  await section.trigger('toggle'); await flushPromises()
}
beforeEach(() => {
  vi.clearAllMocks(); clearIdentity(); location.hash = ''
  vi.spyOn(window, 'confirm').mockReturnValue(true)
  api.authStatus.mockResolvedValue(structuredClone(customer))
  api.listSubscriptions.mockResolvedValue({ items: [] })
  api.listUsers.mockResolvedValue({ items: [owner, customer] })
  api.createUser.mockResolvedValue({ ok: true }); api.updateUser.mockResolvedValue({ ok: true })
  api.listLogs.mockResolvedValue({ items: [{ id: 1, title: 'Test log', action: 'subscribe_check', status: 'success' }] })
  api.clearScheduleLogs.mockResolvedValue({ message: 'Cleared' })
  api.clearPlaybackLogs.mockResolvedValue({ message: 'Cleared' })
  api.playbackStatus.mockResolvedValue({ config: {}, ports: { emby: 8096 }, events: [{ kind: 'redirect', name: 'test' }], count: 0, stats: {}, clients: [] })
  api.playbackFiles.mockResolvedValue({ items: [], more: false })
  api.getBoard.mockResolvedValue({ items: [{ id: 'test', title: 'Test', media_type: 'tv' }] })
})
afterEach(() => { wrappers.forEach(w => w.unmount()); wrappers = []; clearIdentity(); location.hash = '' })

describe('column permissions in the application', () => {
  it('defaults to discovery, rejects a playback hash and never loads subscriptions for a new customer', async () => {
    location.hash = '#playback'
    const w = render(App, {}, true); await flushPromises()
    expect(labels(w)).toEqual(['发现'])
    expect(w.get('[aria-label="移动导航"]').findAll('button')).toHaveLength(1)
    expect(w.findComponent({ name: 'DiscoverView' }).exists()).toBe(true)
    expect(w.findComponent({ name: 'PlaybackView' }).exists()).toBe(false)
    expect(api.listSubscriptions).not.toHaveBeenCalled()
    expect(w.find('[aria-label="修改我的密码"]').exists()).toBe(true)
  })

  it('gives admins all columns and returns to discovery when access is revoked', async () => {
    api.authStatus.mockResolvedValue(owner)
    const w = render(App, {}, true); await flushPromises()
    expect(labels(w)).toEqual(['发现', '追剧', '播放', '设置'])
    await button(w, '设置').trigger('click'); await flushPromises()
    expect(w.findComponent(SettingsHub).exists()).toBe(true)
    api.authStatus.mockResolvedValue(customer)
    window.dispatchEvent(new Event('qp-forbidden')); await flushPromises()
    expect(labels(w)).toEqual(['发现'])
    expect(w.findComponent(SettingsHub).exists()).toBe(false)
    expect(w.findComponent({ name: 'DiscoverView' }).exists()).toBe(true)
  })

  it('shows only granted customer columns and never grants user management via settings', async () => {
    api.authStatus.mockResolvedValue({ ...customer, permissions: ['discover', 'settings', 'logs'] })
    const w = render(App, {}, true); await flushPromises()
    expect(labels(w)).toEqual(['发现', '设置'])
  })

  it('keeps the settings entry available for a logs-only user', async () => {
    api.authStatus.mockResolvedValue({ ...customer, permissions: ['discover', 'logs'] })
    const w = render(App, {}, true); await flushPromises()
    expect(labels(w)).toEqual(['发现', '设置'])
    await button(w, '设置').trigger('click'); await flushPromises()
    expect(w.findComponent(SettingsHub).exists()).toBe(true)
  })

  it('hides card transfer and subscription actions until those actions are granted', async () => {
    applyIdentity(customer)
    const w = render(MediaCard, { props: { item: { title: 'Test', media_type: 'tv' } } })
    expect(button(w, '下载')).toBeUndefined()
    expect(button(w, '订阅')).toBeUndefined()
    expect(w.find('[aria-label="查看《Test》详情"]').exists()).toBe(true)
    applyIdentity({ ...customer, permissions: ['discover', 'transfer', 'subscriptions'] }); await flushPromises()
    expect(button(w, '下载')).toBeDefined()
    expect(button(w, '订阅')).toBeDefined()
  })

  it('keeps discovery hero and grid browseable while hiding transfer and follow actions', async () => {
    applyIdentity(customer)
    const w = render(DiscoverView); await flushPromises()
    expect(w.text()).toContain('Test')
    expect(button(w, '详情')).toBeDefined()
    expect(button(w, '下载')).toBeUndefined()
    expect(w.find('[title="订阅追更"]').exists()).toBe(false)
    applyIdentity(owner); await flushPromises()
    expect(button(w, '下载')).toBeDefined()
    expect(w.find('[title="订阅追更"]').exists()).toBe(true)
  })
})

describe('management inside settings', () => {
  it('shows only logs for a logs-only user without mounting global configuration or users', async () => {
    applyIdentity({ ...customer, permissions: ['discover', 'logs'] })
    const w = render(SettingsHub, { global: { stubs: { SettingsView: true } } }); await flushPromises()
    expect(w.find('[aria-label="设置栏目"]').exists()).toBe(false)
    expect(sections(w)).toEqual(['6. 日志'])
    expect(api.listLogs).not.toHaveBeenCalled()
    expect(w.findComponent(LogsView).exists()).toBe(false)
    expect(w.findComponent(SettingsView).exists()).toBe(false)
    expect(w.findComponent(UsersView).exists()).toBe(false)
    await toggleSection(w, '6. 日志')
    expect(w.findComponent(LogsView).exists()).toBe(true)
    expect(api.listLogs).toHaveBeenCalled()
    expect(api.listUsers).not.toHaveBeenCalled()
  })

  it('keeps user management admin-only and immediately removes it when permissions are revoked', async () => {
    applyIdentity(owner)
    const w = render(SettingsHub, { global: { stubs: { SettingsView: true } } }); await flushPromises()
    expect(w.find('[aria-label="设置栏目"]').exists()).toBe(false)
    expect(sections(w)).toEqual(['6. 日志', '7. 用户管理'])
    expect(w.findComponent(SettingsView).exists()).toBe(true)
    expect(api.listUsers).not.toHaveBeenCalled()
    await toggleSection(w, '7. 用户管理')
    expect(w.findComponent(UsersView).exists()).toBe(true)
    expect(w.findComponent(SettingsView).exists()).toBe(true)
    await w.get('[aria-label="用户名"]').setValue('draft-user')
    await toggleSection(w, '7. 用户管理', false)
    await toggleSection(w, '7. 用户管理')
    expect(w.get('[aria-label="用户名"]').element.value).toBe('draft-user')
    expect(api.listUsers).toHaveBeenCalledTimes(1)
    applyIdentity({ ...customer, permissions: ['discover', 'logs'] }); await flushPromises()
    expect(w.findComponent(UsersView).exists()).toBe(false)
    expect(sections(w)).toEqual(['6. 日志'])
    await toggleSection(w, '6. 日志')
    expect(w.findComponent(LogsView).exists()).toBe(true)
    expect(w.findComponent(SettingsView).exists()).toBe(false)
    applyIdentity({ ...customer, permissions: ['discover', 'settings'] }); await flushPromises()
    expect(sections(w)).toEqual([])
    expect(w.findComponent(LogsView).exists()).toBe(false)
    expect(w.findComponent(SettingsView).exists()).toBe(true)
  })
})

describe('user management', () => {
  it('creates ordinary discovery-only users and omits an empty password when editing grants', async () => {
    applyIdentity(owner)
    const w = render(UsersView); await flushPromises()
    expect(w.get('[aria-label="用户身份"]').element.value).toBe('user')
    expect(w.get('input[value="discover"]').element.checked).toBe(true)
    expect(w.get('input[value="discover"]').element.disabled).toBe(true)
    await w.get('[aria-label="用户名"]').setValue('newuser')
    await w.get('[aria-label="用户密码"]').setValue('Initial-password-123')
    await w.get('form').trigger('submit'); await flushPromises()
    expect(api.createUser).toHaveBeenCalledWith(expect.objectContaining({ role: 'user', permissions: ['discover'] }))
    expect(w.get('[aria-label="用户密码"]').element.value).toBe('')
    await button(w, '编辑权限').trigger('click')
    await w.get('input[value="playback"]').setValue(true)
    await w.get('form').trigger('submit'); await flushPromises()
    expect(api.updateUser).toHaveBeenCalledWith('c1', expect.objectContaining({ permissions: ['discover', 'playback'] }))
    expect(api.updateUser.mock.calls[0][1]).not.toHaveProperty('password')
  })

  it('requires confirmation before granting admin or deleting a customer and protects the original admin', async () => {
    applyIdentity(owner)
    const w = render(UsersView); await flushPromises()
    expect(w.findAll('article')[0].text()).toContain('受保护')
    expect(w.findAll('article')[0].findAll('button')).toHaveLength(0)
    await w.get('[aria-label="用户身份"]').setValue('admin')
    window.confirm.mockReturnValue(false)
    await w.get('form').trigger('submit'); await flushPromises()
    expect(api.createUser).not.toHaveBeenCalled()
    await button(w, '删除用户').trigger('click'); await flushPromises()
    expect(api.deleteUser).not.toHaveBeenCalled()
    window.confirm.mockReturnValue(true)
    await button(w, '删除用户').trigger('click'); await flushPromises()
    expect(api.deleteUser).toHaveBeenCalledWith('c1')
  })
})

describe('log deletion controls', () => {
  it('renders before playback status arrives and displays cleanup state after loading', async () => {
    applyIdentity(owner)
    let finish
    api.playbackStatus.mockImplementationOnce(() => new Promise(resolve => { finish = resolve }))
    const w = render(PlaybackView, { global: { stubs: { StrmTaskManager: true, PlaybackAccounts: true } } })
    await flushPromises()
    expect(w.text()).not.toContain('本次运行累计清理')
    finish({ config: {}, ports: { emby: 8096 }, events: [], count: 0, stats: {}, clients: [],
      index_cleanup: { running: false, reason: '', total_removed: 3 } })
    await flushPromises()
    expect(w.text()).toContain('本次运行累计清理 3 条')
  })

  it('requires a separate clear permission and explicit confirmation for scheduling logs', async () => {
    applyIdentity({ ...customer, permissions: ['discover', 'logs'] })
    const w = render(LogsView); await flushPromises()
    expect(button(w, '一键清空日志')).toBeUndefined()
    applyIdentity({ ...customer, permissions: ['discover', 'logs', 'clear_logs'] }); await flushPromises()
    window.confirm.mockReturnValue(false)
    await button(w, '一键清空日志').trigger('click'); await flushPromises()
    expect(api.clearScheduleLogs).not.toHaveBeenCalled()
    window.confirm.mockReturnValue(true); api.listLogs.mockResolvedValue({ items: [] })
    await button(w, '一键清空日志').trigger('click'); await flushPromises()
    expect(api.clearScheduleLogs).toHaveBeenCalledTimes(1)
    expect(w.text()).toContain('暂无执行记录')
    expect(w.text()).not.toContain('Test log')
  })

  it('clears only the selected playback log filter and honors cancellation', async () => {
    applyIdentity(owner)
    const w = render(PlaybackView, { global: { stubs: { StrmTaskManager: true, PlaybackAccounts: true } } })
    await flushPromises(); await button(w, '播放日志').trigger('click'); await flushPromises()
    const clear = button(w, '一键清空日志')
    expect(clear).toBeDefined()
    window.confirm.mockReturnValue(false); await clear.trigger('click'); await flushPromises()
    expect(api.clearPlaybackLogs).not.toHaveBeenCalled()
    await button(w, '302 跳转').trigger('click')
    window.confirm.mockReturnValue(true); await clear.trigger('click'); await flushPromises()
    expect(api.clearPlaybackLogs).toHaveBeenCalledWith('redirect')
  })
})
