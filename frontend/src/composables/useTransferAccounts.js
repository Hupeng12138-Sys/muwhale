import { computed, ref } from 'vue'
import { api } from '../api/client'

export function useTransferAccounts() {
  const accounts = ref([]), accountId = ref(''), accountsLoading = ref(false), accountsError = ref('')
  let epoch = 0, controller
  const targetAccount = computed(() => accounts.value.find(a => a.account_id === accountId.value))
  const accountSignature = computed(() => targetAccount.value?.available ? `${accountId.value}:${targetAccount.value.account_token}` : '')
  function clearAccounts() {
    epoch++; controller?.abort(); controller = null; accounts.value = []; accountId.value = ''; accountsLoading.value = false; accountsError.value = ''
  }
  async function loadAccounts(preferred = accountId.value || 'cineflow', fallback = false) {
    controller?.abort(); const signalController = new AbortController(); controller = signalController
    const request = ++epoch; accountsLoading.value = true; accountsError.value = ''
    try {
      const data = await api.transferAccounts({ signal: signalController.signal })
      if (request !== epoch) return
      accounts.value = data.items || []
      const preferredReady = accounts.value.some(a => a.account_id === preferred && a.available)
      accountId.value = preferredReady || !fallback ? preferred : (accounts.value.find(a => a.available)?.account_id || '')
    } catch (e) {
      if (request === epoch && e.name !== 'AbortError') { accountsError.value = e.message; accounts.value = [] }
    } finally { if (request === epoch) accountsLoading.value = false }
  }
  return { accounts, accountId, targetAccount, accountSignature, accountsLoading, accountsError, loadAccounts, clearAccounts }
}
