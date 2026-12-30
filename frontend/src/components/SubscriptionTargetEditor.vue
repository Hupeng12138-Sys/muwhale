<script setup>
import { ref, onMounted, onUnmounted, watch } from 'vue'
import { api } from '../api/client'
import { useTransferAccounts } from '../composables/useTransferAccounts'
import TransferAccountPicker from './TransferAccountPicker.vue'
import TransferFolderPicker from './TransferFolderPicker.vue'
const props = defineProps({ subscription: { type: Object, required: true } })
const emit = defineEmits(['saved', 'cancel', 'toast'])
const { accounts, accountId, targetAccount, accountSignature, accountsLoading, accountsError, loadAccounts, clearAccounts } = useTransferAccounts()
const path = ref(props.subscription.save_dir), saving = ref(false), error = ref('')
onMounted(() => loadAccounts(props.subscription.account_id || 'cineflow', false))
onUnmounted(clearAccounts)
watch(accountSignature, (next, old) => { if (old && next !== old) path.value = '' })
async function save() {
  if (!targetAccount.value?.available || !path.value.trim() || saving.value) return
  if (!window.confirm('将此追剧改为保存到「' + targetAccount.value.name + '」：\n' + path.value + '\n会重置已存记录，从已设置的起始集数向新目标补齐。云端文件和已有 STRM 保留。')) return
  saving.value = true; error.value = ''
  try {
    await api.updateSubscription(props.subscription.id, { account_id: accountId.value, account_token: targetAccount.value.account_token, save_dir: path.value.trim() })
    emit('saved')
  } catch (e) { error.value = e.message }
  finally { saving.value = false }
}
</script>
<template>
  <div class="p-3 my-3 rounded-xl bg-canvas border border-cyan-500/30 space-y-3">
    <TransferAccountPicker v-model="accountId" :accounts="accounts" :loading="accountsLoading" :error="accountsError" :disabled="saving" @reload="loadAccounts()" />
    <input v-model="path" aria-label="追剧新的保存目录" :disabled="saving" class="w-full min-w-0 bg-panel border border-white/10 rounded-lg px-3 py-2 text-xs text-white" placeholder="所选账号中的保存目录">
    <TransferFolderPicker :account="targetAccount" :disabled="saving" @select="path = $event" />
    <p class="text-xs text-slate-400">凭据更新后也可在这里重新确认目标。修改时请先等待正在进行的检查结束。</p>
    <p v-if="error" class="text-xs text-rose-300">{{ error }}</p>
    <div class="flex gap-3 text-xs"><button type="button" :disabled="saving || accountsLoading || !targetAccount?.available || !path.trim()" @click="save" class="text-cyan-300 disabled:opacity-50">{{ saving ? '保存中…' : '确认新的保存目标' }}</button><button type="button" :disabled="saving" @click="emit('cancel')" class="text-slate-400">取消</button></div>
  </div>
</template>
