<script setup>
import { ref } from 'vue'
import { api, setToken } from '../api/client'
import { applyIdentity, identity } from '../composables/usePermissions'
const emit = defineEmits(['close', 'updated'])
const current = ref(''), password = ref(''), repeat = ref(''), busy = ref(false), error = ref('')
async function save() {
  if (password.value !== repeat.value) { error.value = '两次新密码不一致'; return }
  busy.value = true; error.value = ''
  try {
    const result = await api.changePassword({ current_password: current.value, new_password: password.value })
    setToken(result.token); applyIdentity(result); current.value = ''; password.value = ''; repeat.value = ''; emit('updated', result); emit('close')
  } catch (e) { error.value = e.message }
  finally { busy.value = false }
}
</script>
<template>
  <div class="fixed inset-0 z-50 bg-black/75 flex items-center justify-center p-4" @click.self="!busy && emit('close')">
    <form role="dialog" aria-modal="true" aria-label="修改我的密码" class="bg-surface rounded-2xl p-5 space-y-4 w-full max-w-sm border border-white/10" @submit.prevent="save">
      <h2 class="font-semibold text-white">修改我的密码 · {{ identity.username }}</h2>
      <label class="block text-xs text-slate-300">当前密码<input v-model="current" type="password" autocomplete="current-password" maxlength="128" required class="block mt-1 w-full rounded-lg bg-canvas border border-white/10 p-2"></label>
      <label class="block text-xs text-slate-300">新密码（8–128 个字符）<input v-model="password" type="password" autocomplete="new-password" minlength="8" maxlength="128" required class="block mt-1 w-full rounded-lg bg-canvas border border-white/10 p-2"></label>
      <label class="block text-xs text-slate-300">确认新密码<input v-model="repeat" type="password" autocomplete="new-password" minlength="8" maxlength="128" required class="block mt-1 w-full rounded-lg bg-canvas border border-white/10 p-2"></label>
      <p v-if="error" role="alert" class="text-xs text-rose-300">{{ error }}</p>
      <div class="flex justify-end gap-3 text-sm"><button type="button" :disabled="busy" @click="emit('close')">取消</button><button type="submit" :disabled="busy" class="px-3 py-2 bg-cyan-500 text-slate-950 rounded-lg">{{ busy ? '保存中…' : '修改密码' }}</button></div>
    </form>
  </div>
</template>
