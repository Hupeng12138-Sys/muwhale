<script setup>
import { ref, onMounted, onUnmounted } from 'vue'
import { api } from '../api/client'
import { identity, permissionLabels } from '../composables/usePermissions'
const emit = defineEmits(['toast'])
const users = ref([]), busy = ref(false), loading = ref(false), error = ref(''), editing = ref('')
const form = ref({ username: '', password: '', role: 'user', enabled: true, permissions: ['discover'] })
let epoch = 0
async function load() {
  const request = ++epoch; loading.value = true
  try { const data = await api.listUsers(); if (request === epoch) users.value = data.items }
  catch (e) { error.value = e.message }
  finally { if (request === epoch) loading.value = false }
}
function reset() { editing.value = ''; error.value = ''; form.value = { username: '', password: '', role: 'user', enabled: true, permissions: ['discover'] } }
function edit(user) { editing.value = user.id; error.value = ''; form.value = { username: user.username, password: '', role: user.role, enabled: user.enabled, permissions: [...user.permissions] } }
async function save() {
  if (busy.value) return
  if (form.value.role === 'admin' && !window.confirm('该用户将拥有全部管理权限，包括全局凭据与用户管理。确认授予管理员身份？')) return
  busy.value = true; error.value = ''
  const body = { ...form.value, permissions: [...new Set(['discover', ...form.value.permissions])] }
  if (!body.password && editing.value) delete body.password
  try {
    if (editing.value) await api.updateUser(editing.value, body); else await api.createUser(body)
    reset(); await load(); emit('toast', { type: 'success', text: '用户设置已保存，接口权限立即生效' })
  } catch (e) { error.value = e.message }
  finally { busy.value = false; form.value.password = '' }
}
async function remove(user) {
  if (!window.confirm('删除用户「' + user.username + '」？其登录立即失效，保留网盘、追剧任务和 STRM。')) return
  busy.value = true; error.value = ''
  try { await api.deleteUser(user.id); if (editing.value === user.id) reset(); await load() }
  catch (e) { error.value = e.message }
  finally { busy.value = false }
}
onMounted(load)
onUnmounted(() => { epoch++; form.value.password = '' })
</script>
<template>
  <div class="space-y-5">
    <div class="flex justify-between gap-3 flex-wrap"><div><h2 class="text-lg font-semibold text-white">用户与栏目权限</h2><p class="text-xs text-slate-400 mt-1">新增用户默认只能浏览发现。授权栏目使用系统共享的网盘、订阅和日志。</p></div><button type="button" :disabled="loading || busy" @click="load" class="text-xs text-cyan-300">刷新用户</button></div>
    <form class="rounded-2xl border border-white/10 bg-surface p-4 sm:p-5 space-y-4" @submit.prevent="save">
      <div class="flex justify-between"><h3 class="font-semibold">{{ editing ? '编辑用户' : '添加用户' }}</h3><button v-if="editing" type="button" :disabled="busy" @click="reset" class="text-xs text-cyan-300">取消编辑</button></div>
      <div class="grid sm:grid-cols-3 gap-3">
        <label class="text-xs text-slate-400">用户名<input v-model="form.username" aria-label="用户名" required pattern="[A-Za-z0-9_.-]{2,40}" minlength="2" maxlength="40" :disabled="busy" autocomplete="off" class="block w-full mt-1 rounded-lg bg-canvas border border-white/10 px-3 py-2 text-white" placeholder="2–40 位字母、数字、_.-"></label>
        <label class="text-xs text-slate-400">{{ editing ? '重置密码（留空保留）' : '初始密码（至少 8 位）' }}<input v-model="form.password" aria-label="用户密码" type="password" :required="!editing" minlength="8" maxlength="128" :disabled="busy" autocomplete="new-password" class="block w-full mt-1 rounded-lg bg-canvas border border-white/10 px-3 py-2 text-white"></label>
        <label class="text-xs text-slate-400">身份<select v-model="form.role" aria-label="用户身份" :disabled="busy" class="block w-full mt-1 rounded-lg bg-canvas border border-white/10 px-3 py-2 text-white"><option value="user">普通用户</option><option value="admin">管理员（全部权限）</option></select></label>
      </div>
      <fieldset :disabled="busy || form.role === 'admin'" class="grid sm:grid-cols-2 lg:grid-cols-3 gap-3 text-xs">
        <label v-for="(label, key) in permissionLabels" :key="key" class="flex items-center gap-2"><input v-model="form.permissions" type="checkbox" :value="key" :aria-label="label" :disabled="key === 'discover'">{{ label }}</label>
      </fieldset>
      <p v-if="form.role === 'admin'" class="text-xs text-amber-300">管理员拥有所有栏目和用户管理权限，不受上方复选框限制。</p>
      <label class="flex items-center gap-2 text-xs"><input v-model="form.enabled" type="checkbox" :disabled="busy">启用该用户（停用后原登录失效）</label>
      <p v-if="error" role="alert" class="text-xs text-rose-300">{{ error }}</p>
      <button type="submit" :disabled="busy" class="bg-cyan-500 text-slate-950 rounded-lg px-4 py-2 text-sm font-semibold disabled:opacity-50">{{ busy ? '保存中…' : editing ? '保存用户与权限' : '创建用户' }}</button>
    </form>
    <div class="space-y-3">
      <article v-for="user in users" :key="user.id" class="rounded-xl border border-white/10 bg-surface p-4">
        <div class="flex justify-between gap-3 flex-wrap"><div><b>{{ user.username }}</b><span class="ml-2 text-xs" :class="user.enabled ? 'text-emerald-300' : 'text-slate-500'">{{ user.is_owner ? '原管理员（受保护）' : user.role === 'admin' ? '管理员' : '普通用户' }} · {{ user.enabled ? '启用' : '停用' }}</span></div>
          <div v-if="!user.is_owner && user.id !== identity.id" class="flex gap-3 text-xs"><button type="button" :disabled="busy" @click="edit(user)" class="text-cyan-300">编辑权限 / 重置密码</button><button type="button" :disabled="busy" @click="remove(user)" class="text-rose-300">删除用户</button></div>
          <small v-else class="text-slate-500">自己的密码可通过右上角账号按钮修改</small>
        </div>
        <p class="mt-2 text-xs text-slate-400 break-words">{{ user.role === 'admin' ? '全部栏目与管理操作' : user.permissions.map(p => permissionLabels[p] || p).join(' · ') }}</p>
      </article>
    </div>
  </div>
</template>
