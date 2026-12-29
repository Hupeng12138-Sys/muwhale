import { ref } from 'vue'

export const identity = ref({ username: '', role: 'user', permissions: ['discover'] })
export const permissionLabels = {
  discover: '发现', subscriptions: '追剧（含自动转存）', playback: '播放', logs: '调度日志',
  settings: '基础设置（含全局配置与凭据）', transfer: '发现中的网盘转存', clear_logs: '清空日志（需对应栏目权限）',
}
export function applyIdentity(info) {
  identity.value = { ...info, role: info.role === 'admin' ? 'admin' : 'user', permissions: [...new Set(['discover', ...(info.permissions || [])])] }
}
export function clearIdentity() { identity.value = { username: '', role: 'user', permissions: ['discover'] } }
export function can(permission) { return identity.value.role === 'admin' || identity.value.permissions.includes(permission) }
export function isAdmin() { return identity.value.role === 'admin' }
