<script setup>
import { ref, computed } from 'vue'
import { api } from '../api/client'
const props = defineProps({ subscription: { type: Object, required: true } })
const emit = defineEmits(['saved', 'cancel'])
const start = ref(props.subscription.start_episode || 1)
const saving = ref(false), error = ref('')
const valid = computed(() => Number.isInteger(start.value) && start.value >= 1 && start.value <= 9999)
async function save() {
  if (saving.value || !valid.value) return
  saving.value = true; error.value = ''
  try {
    await api.updateSubscription(props.subscription.id, { start_episode: start.value })
    emit('saved')
  } catch (e) { error.value = e.message }
  finally { saving.value = false }
}
</script>

<template>
  <form class="p-3 my-3 rounded-xl bg-canvas border border-cyan-500/30 space-y-3" @submit.prevent="save">
    <label class="block text-xs text-slate-300">从第几集开始保存（包含该集）
      <input v-model.number="start" aria-label="追剧起始集数" type="number" min="1" max="9999" step="1" required :disabled="saving" class="block mt-1 w-full min-w-0 rounded-lg bg-panel border border-white/10 px-3 py-2 text-sm text-white">
    </label>
    <p class="text-xs text-slate-400">例如已有第 1–9 集，填 10。仅保存第 10 集及之后尚未记录的内容；修改不会清空已存进度。请等待正在进行的检查结束后再修改。</p>
    <p v-if="!valid" class="text-xs text-rose-300">请输入 1–9999 的整数。</p>
    <p v-if="error" role="alert" class="text-xs text-rose-300">{{ error }}</p>
    <div class="flex gap-3 text-xs"><button type="submit" :disabled="saving || !valid" class="text-cyan-300 disabled:opacity-50">{{ saving ? '保存中…' : '保存起始集数' }}</button><button type="button" :disabled="saving" @click="emit('cancel')" class="text-slate-400">取消</button></div>
  </form>
</template>
