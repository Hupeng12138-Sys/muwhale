<script setup>
defineProps({ modelValue: String, accounts: { type: Array, default: () => [] }, loading: Boolean, error: String, disabled: Boolean })
defineEmits(['update:modelValue', 'reload'])
</script>

<template>
  <div class="space-y-1.5">
    <label class="block text-xs text-slate-300">保存到哪个夸克网盘</label>
    <div class="flex gap-2">
      <select aria-label="目标夸克账号" :value="modelValue" :disabled="disabled || loading" @change="$emit('update:modelValue', $event.target.value)" class="min-w-0 flex-1 bg-canvas border border-cyan-500/40 rounded-lg px-3 py-2 text-sm text-white disabled:opacity-50">
        <option value="" disabled>{{ loading ? '正在读取账号…' : '请选择已配置 Cookie 的账号' }}</option>
        <option v-if="modelValue && !accounts.some(a => a.account_id === modelValue)" :value="modelValue" disabled>原账号已移除，请重新选择</option>
        <option v-for="a in accounts" :key="a.account_id" :value="a.account_id" :disabled="!a.available">{{ a.name }}{{ a.available ? '' : `（${a.reason}）` }}</option>
      </select>
      <button type="button" :disabled="disabled || loading" @click="$emit('reload')" class="px-3 text-xs text-cyan-300 rounded-lg bg-white/5 disabled:opacity-50">刷新账号</button>
    </div>
    <p v-if="error" class="text-xs text-rose-300">{{ error }}</p>
    <p class="text-[11px] text-slate-400">可在「播放 → 存储管理」添加多个夸克 Cookie 账号。仅显示账号名称，不显示凭据。</p>
  </div>
</template>
