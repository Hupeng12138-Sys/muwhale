<script setup>
import { ref, watch, onUnmounted } from 'vue'
import { api } from '../api/client'
const props = defineProps({ account: Object, disabled: Boolean })
const emit = defineEmits(['select'])
const open = ref(false), trail = ref([]), folders = ref([]), loading = ref(false), error = ref(''), page = ref(1), more = ref(false)
let epoch = 0, controller
function cancel() { epoch++; controller?.abort(); controller = null; loading.value = false }
watch(() => `${props.account?.account_id}:${props.account?.account_token}:${props.account?.available}`, () => { cancel(); open.value = false; trail.value = []; folders.value = []; error.value = '' })
onUnmounted(cancel)
async function browse(nextPage = 1) {
  cancel(); const request = epoch, account = props.account
  if (!account?.available || props.disabled) return
  controller = new AbortController(); loading.value = true; error.value = ''; folders.value = []; more.value = false
  try {
    const data = await api.listQuarkDirs(trail.value.at(-1)?.fid || '0', { account_id: account.account_id, account_token: account.account_token, page: nextPage, signal: controller.signal })
    if (request !== epoch) return
    folders.value = data.items || []; page.value = nextPage; more.value = !!data.more
  } catch (e) { if (request === epoch && e.name !== 'AbortError') error.value = e.message }
  finally { if (request === epoch) loading.value = false }
}
function path() { return '/' + trail.value.map(v => v.file_name).join('/') }
function enter(row) { if (loading.value || props.disabled) return; trail.value.push(row); browse() }
function up() { if (loading.value || props.disabled) return; trail.value.pop(); browse() }
async function toggle() { if (props.disabled) return; open.value = !open.value; if (open.value) await browse(); else cancel() }
</script>
<template>
  <div>
    <button type="button" :disabled="disabled || !account?.available" @click="toggle" class="text-xs text-cyan-300 py-1 disabled:opacity-50">{{ open ? '收起目录浏览' : '浏览所选网盘的目录' }}</button>
    <div v-if="open" class="rounded-lg border border-white/10 bg-canvas/70 p-3 mt-1 space-y-2">
      <p class="text-xs text-slate-300 break-all">{{ account.name }} → {{ path() }}</p>
      <div class="flex gap-3 flex-wrap text-xs">
        <button type="button" :disabled="!trail.length || loading || disabled" @click="up" class="text-slate-300 disabled:opacity-40">返回上级</button>
        <button type="button" :disabled="loading || disabled" @click="browse(page)" class="text-slate-300 disabled:opacity-40">刷新目录</button>
        <button type="button" :disabled="loading || disabled || !!error" @click="emit('select', path()); open = false; cancel()" class="text-cyan-300 font-semibold disabled:opacity-40">使用当前目录</button>
      </div>
      <p v-if="error" class="text-xs text-rose-300">{{ error }}</p>
      <p v-else-if="loading" class="text-xs text-slate-400">正在读取所选账号的文件夹…</p>
      <div v-else class="max-h-32 overflow-y-auto space-y-1">
        <button v-for="row in folders" :key="row.fid" type="button" :disabled="disabled" @click="enter(row)" class="block w-full text-left py-1.5 px-2 rounded bg-white/5 text-xs text-slate-200 break-all">📁 {{ row.file_name }}</button>
        <p v-if="!folders.length" class="text-xs text-slate-400">当前页没有子文件夹。</p>
      </div>
      <div class="flex gap-3 text-xs text-slate-400"><button type="button" :disabled="page <= 1 || loading || disabled" @click="browse(page - 1)">上一页</button><span>第 {{ page }} 页</span><button type="button" :disabled="!more || loading || disabled" @click="browse(page + 1)">下一页</button></div>
    </div>
  </div>
</template>
