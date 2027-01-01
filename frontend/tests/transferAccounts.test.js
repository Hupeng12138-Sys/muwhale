import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { nextTick } from 'vue'
import DownloadModal from '../src/components/DownloadModal.vue'
import SubscribeModal from '../src/components/SubscribeModal.vue'
import TransferFolderPicker from '../src/components/TransferFolderPicker.vue'
import SubscriptionTargetEditor from '../src/components/SubscriptionTargetEditor.vue'
import SubscriptionEpisodeEditor from '../src/components/SubscriptionEpisodeEditor.vue'
import { api } from '../src/api/client'

vi.mock('../src/api/client', () => ({ api: {
  transferAccounts: vi.fn(), suggestDir: vi.fn(), searchQuark: vi.fn(), previewShare: vi.fn(),
  saveManual: vi.fn(), autoBestSave: vi.fn(), listQuarkDirs: vi.fn(), enrichMedia: vi.fn(),
  createSubscription: vi.fn(), updateSubscription: vi.fn(),
} }))
const accounts = [
  { account_id: 'cineflow', name: '主账号', available: true, account_token: 'primary-revision' },
  { account_id: 'ck_second', name: '剧集账号', available: true, account_token: 'secondary-revision' },
]
const item = { title: 'Test', category: 'tv', media_type: 'tv', year: '2026' }
let wrappers = []
const button = (w, label) => w.findAll('button').find(b => b.text().includes(label))
const settle = async () => { await flushPromises(); await nextTick(); await flushPromises() }
async function open(Component, currentItem = item) {
  const w = mount(Component, { props: { show: false, item: currentItem }, attachTo: document.body }); wrappers.push(w)
  await w.setProps({ show: true }); await settle(); return w
}
beforeEach(() => {
  vi.clearAllMocks(); vi.spyOn(window, 'confirm').mockReturnValue(true)
  api.transferAccounts.mockResolvedValue({ items: structuredClone(accounts) })
  api.suggestDir.mockResolvedValue({ save_dir: '/Series/Test/Season 1' })
  api.searchQuark.mockResolvedValue({ items: [{ title: 'Test', url: 'https://pan.quark.cn/s/test', tags: [] }] })
  api.previewShare.mockResolvedValue({ pdir_fid: '0', files: [{ fid: 'f-primary', file_name: 'E01.mp4', share_fid_token: 'primary-file-token' }] })
  api.saveManual.mockResolvedValue({ message: 'Saved' }); api.autoBestSave.mockResolvedValue({ message: 'Saved' })
  api.listQuarkDirs.mockResolvedValue({ items: [{ fid: 'folder', file_name: 'Movies' }], more: false })
  api.enrichMedia.mockResolvedValue({}); api.createSubscription.mockResolvedValue({ ok: true }); api.updateSubscription.mockResolvedValue({ ok: true })
})
afterEach(() => { wrappers.forEach(w => w.unmount()); wrappers = []; document.body.innerHTML = '' })

describe('selecting a transfer target', () => {
  it.each(['tv', 'anime', 'variety'])('uses episode settings after changing a movie to %s', async category => {
    const w = await open(SubscribeModal, { ...item, category: 'movie', media_type: 'movie' })
    expect(w.find('[aria-label="新订阅起始集数"]').exists()).toBe(false)
    await w.get('[aria-label="目标夸克账号"]').setValue('ck_second'); await settle()
    await w.get('[aria-label="订阅分类目录"]').setValue(category); await settle()
    expect(w.text()).toContain('从第几集开始保存')
    expect(w.get('[aria-label="新订阅起始集数"]').element.value).toBe('1')
    await w.get('[aria-label="新订阅起始集数"]').setValue(10)
    const seasonInput = w.findAll('input[type="number"]').find(input => input.attributes('min') === '1' && !input.attributes('max'))
    await seasonInput.setValue(2); await settle()
    const totalInput = w.get('input[type="number"][min="0"]')
    await totalInput.setValue(24)
    expect(api.suggestDir).toHaveBeenLastCalledWith('Test', category, '2026', 2, expect.any(Object))
    await button(w, '确认订阅').trigger('click'); await settle()
    expect(api.createSubscription).toHaveBeenCalledExactlyOnceWith(expect.objectContaining({
      category, media_type: 'tv', start_episode: 10, season: 2, total_episodes: 24,
      account_id: 'ck_second', account_token: 'secondary-revision',
    }))
  })

  it('preserves the starting episode across categories and normalizes movie submissions', async () => {
    const w = await open(SubscribeModal)
    await w.get('[aria-label="新订阅起始集数"]').setValue(10)
    for (const category of ['anime', 'variety', 'tv']) {
      await w.get('[aria-label="订阅分类目录"]').setValue(category); await settle()
      expect(w.get('[aria-label="新订阅起始集数"]').element.value).toBe('10')
    }
    await w.get('[aria-label="订阅分类目录"]').setValue('movie'); await settle()
    expect(w.find('[aria-label="新订阅起始集数"]').exists()).toBe(false)
    await w.get('[aria-label="订阅分类目录"]').setValue('tv'); await settle()
    expect(w.get('[aria-label="新订阅起始集数"]').element.value).toBe('10')
    await w.get('[aria-label="订阅分类目录"]').setValue('movie'); await settle()
    await button(w, '确认订阅').trigger('click'); await settle()
    expect(api.createSubscription).toHaveBeenCalledExactlyOnceWith(expect.objectContaining({
      category: 'movie', media_type: 'movie', start_episode: 1, season: 1, total_episodes: 0,
    }))
  })

  it.each(['tv', 'anime', 'variety'])('validates starting episodes after changing a movie to %s', async category => {
    const w = await open(SubscribeModal, { ...item, category: 'movie', media_type: 'movie' })
    await w.get('[aria-label="订阅分类目录"]').setValue(category); await settle()
    for (const invalid of [0, 1.5, 10000]) {
      await w.get('[aria-label="新订阅起始集数"]').setValue(invalid)
      expect(button(w, '确认订阅').element.disabled).toBe(true)
    }
    expect(api.createSubscription).not.toHaveBeenCalled()
    await w.get('[aria-label="新订阅起始集数"]').setValue(9999)
    expect(button(w, '确认订阅').element.disabled).toBe(false)
  })

  it('includes the requested starting episode in a new subscription', async () => {
    window.confirm.mockReturnValue(false)
    const w = await open(SubscribeModal)
    await w.get('[aria-label="新订阅起始集数"]').setValue(10)
    await button(w, '确认订阅').trigger('click'); await settle()
    expect(api.createSubscription).toHaveBeenCalledWith(expect.objectContaining({ start_episode: 10 }))
    expect(window.confirm).not.toHaveBeenCalled()
  })

  it('edits an existing subscription start without resetting its account or history', async () => {
    const w = mount(SubscriptionEpisodeEditor, { props: { subscription: { id: 7, start_episode: 10, saved_episodes: [1, 2] } } }); wrappers.push(w)
    const input = w.get('[aria-label="追剧起始集数"]')
    expect(input.element.value).toBe('10')
    await input.setValue(0)
    expect(button(w, '保存起始集数').element.disabled).toBe(true)
    await input.setValue(12)
    api.updateSubscription.mockRejectedValueOnce(new Error('订阅正在检查或转存'))
    await w.get('form').trigger('submit'); await settle()
    expect(w.get('[role="alert"]').text()).toContain('正在检查')
    expect(w.emitted('saved')).toBeUndefined()
    await w.get('form').trigger('submit'); await settle()
    expect(api.updateSubscription).toHaveBeenLastCalledWith(7, { start_episode: 12 })
    expect(w.emitted('saved')).toHaveLength(1)
  })

  it('sends selected account and revision for manual and best-source saves', async () => {
    window.confirm.mockReturnValue(false)
    const w = await open(DownloadModal)
    await w.get('[aria-label="目标夸克账号"]').setValue('ck_second'); await settle()
    expect(w.text()).toContain('本次保存：剧集账号')
    await button(w, '整包转存').trigger('click'); await settle()
    expect(api.saveManual).toHaveBeenCalledWith(expect.objectContaining({ account_id: 'ck_second', account_token: 'secondary-revision', save_dir: '/Series/Test/Season 1' }))
    const w2 = await open(DownloadModal)
    await w2.get('[aria-label="目标夸克账号"]').setValue('ck_second'); await settle()
    await button(w2, '自动选最优').trigger('click'); await settle()
    expect(api.autoBestSave).toHaveBeenCalledWith(expect.objectContaining({ account_id: 'ck_second' }))
    const selected = await open(DownloadModal)
    await selected.get('[aria-label="目标夸克账号"]').setValue('ck_second'); await settle()
    await button(selected, '预览').trigger('click'); await settle()
    await button(selected, '仅转存选中项').trigger('click'); await settle()
    expect(api.saveManual).toHaveBeenLastCalledWith(expect.objectContaining({ account_id: 'ck_second', account_token: 'secondary-revision', fid_list: ['f-primary'], fid_token_list: ['primary-file-token'], pdir_fid: '0' }))
    expect(api.saveManual).toHaveBeenCalledTimes(2)
    expect(api.autoBestSave).toHaveBeenCalledTimes(1)
    expect(window.confirm).not.toHaveBeenCalled()
  })

  it('clears preview/file selection on account changes and discards stale responses', async () => {
    const w = await open(DownloadModal)
    let finishPreview
    api.previewShare.mockImplementationOnce(() => new Promise(resolve => { finishPreview = resolve }))
    await button(w, '预览').trigger('click'); await nextTick()
    expect(api.previewShare.mock.calls[0][0].account_id).toBe('cineflow')
    await w.get('[aria-label="目标夸克账号"]').setValue('ck_second'); await settle()
    finishPreview({ files: [{ fid: 'old', file_name: 'OldAccountVideo.mp4', share_fid_token: 'old-token' }] }); await settle()
    expect(w.text()).not.toContain('OldAccountVideo')
    expect(w.vm.previewData).toBe(null); expect(w.vm.selectedFids).toEqual([])
    await button(w, '预览').trigger('click'); await settle()
    expect(api.previewShare.mock.calls.at(-1)[0].account_id).toBe('ck_second')
  })

  it('also clears selection after an unavailable account is replaced by another', async () => {
    const w = await open(DownloadModal)
    await button(w, '预览').trigger('click'); await settle()
    api.transferAccounts.mockResolvedValue({ items: [{ ...accounts[0], available: false }, accounts[1]] })
    await button(w, '刷新账号').trigger('click'); await settle()
    await w.get('[aria-label="目标夸克账号"]').setValue('ck_second'); await settle()
    expect(w.vm.previewData).toBe(null); expect(w.vm.selectedFids).toEqual([])
  })

  it('blocks all saves when no account is available', async () => {
    api.transferAccounts.mockResolvedValueOnce({ items: accounts.map(a => ({ ...a, available: false })) })
    const w = await open(DownloadModal)
    expect(button(w, '整包转存').element.disabled).toBe(true)
    expect(button(w, '自动选最优').element.disabled).toBe(true)
    await button(w, '整包转存').trigger('click'); await settle()
    await button(w, '自动选最优').trigger('click'); await settle()
    expect(api.saveManual).not.toHaveBeenCalled()
    expect(api.autoBestSave).not.toHaveBeenCalled()
  })

  it('retains the chosen account across a failed refresh instead of reverting to primary', async () => {
    const w = await open(DownloadModal)
    await w.get('[aria-label="目标夸克账号"]').setValue('ck_second'); await settle()
    api.transferAccounts.mockRejectedValueOnce(new Error('temporary network failure'))
    await button(w, '刷新账号').trigger('click'); await settle()
    expect(button(w, '整包转存').element.disabled).toBe(true)
    await button(w, '刷新账号').trigger('click'); await settle()
    expect(w.get('[aria-label="目标夸克账号"]').element.value).toBe('ck_second')
    expect(w.text()).toContain('本次保存：剧集账号')
  })

  it('locks account switching and close while a write is in flight', async () => {
    let finishSave
    api.saveManual.mockImplementationOnce(() => new Promise(resolve => { finishSave = resolve }))
    const w = await open(DownloadModal)
    await button(w, '整包转存').trigger('click'); await nextTick()
    expect(w.get('[aria-label="目标夸克账号"]').element.disabled).toBe(true)
    await w.get('[aria-label="关闭下载弹窗"]').trigger('click')
    expect(w.emitted('close')).toBeUndefined()
    finishSave({ message: 'Saved' }); await settle()
    expect(w.emitted('close')).toHaveLength(1)
  })

  it('binds automatic subscriptions to the selected account', async () => {
    const w = await open(SubscribeModal)
    await w.get('[aria-label="目标夸克账号"]').setValue('ck_second'); await settle()
    await button(w, '确认订阅').trigger('click'); await settle()
    expect(api.createSubscription).toHaveBeenCalledWith(expect.objectContaining({ account_id: 'ck_second', account_token: 'secondary-revision' }))
    expect(window.confirm).not.toHaveBeenCalled()
  })

  it('browses only the selected account and clears folder state when switching', async () => {
    const w = mount(TransferFolderPicker, { props: { account: accounts[1] } }); wrappers.push(w)
    await button(w, '浏览所选').trigger('click'); await settle()
    expect(api.listQuarkDirs).toHaveBeenCalledWith('0', expect.objectContaining({ account_id: 'ck_second', account_token: 'secondary-revision' }))
    await button(w, 'Movies').trigger('click'); await settle()
    await button(w, '使用当前目录').trigger('click')
    expect(w.emitted('select')[0]).toEqual(['/Movies'])
    await w.setProps({ account: accounts[0] }); await settle()
    await button(w, '浏览所选').trigger('click'); await settle()
    expect(api.listQuarkDirs).toHaveBeenLastCalledWith('0', expect.objectContaining({ account_id: 'cineflow' }))
  })

  it('can explicitly rebind an existing subscription', async () => {
    const w = mount(SubscriptionTargetEditor, { props: { subscription: { id: 7, account_id: 'cineflow', save_dir: '/Old' } } }); wrappers.push(w); await settle()
    await w.get('[aria-label="目标夸克账号"]').setValue('ck_second'); await settle()
    await w.get('[aria-label="追剧新的保存目录"]').setValue('/New')
    await button(w, '确认新的保存目标').trigger('click'); await settle()
    expect(api.updateSubscription).toHaveBeenCalledWith(7, { account_id: 'ck_second', account_token: 'secondary-revision', save_dir: '/New' })
  })
})
