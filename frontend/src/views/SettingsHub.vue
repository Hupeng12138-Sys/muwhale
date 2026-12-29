<script setup>
import { ref, watchEffect } from 'vue'
import { History, Users } from 'lucide-vue-next'
import { can, isAdmin } from '../composables/usePermissions'
import SettingsSection from '../components/SettingsSection.vue'
import SettingsView from './SettingsView.vue'
import LogsView from './LogsView.vue'
import UsersView from './UsersView.vue'

const emit = defineEmits(['toast', 'playback'])
const logsLoaded = ref(false)
const usersLoaded = ref(false)
watchEffect(() => {
  if (!can('logs')) logsLoaded.value = false
  if (!isAdmin()) usersLoaded.value = false
})
</script>

<template>
  <div class="max-w-4xl mx-auto space-y-6 pb-10">
    <SettingsView v-if="can('settings')" @toast="emit('toast', $event)" @playback="emit('playback')" />
    <div v-else>
      <h2 class="text-lg font-semibold text-white">系统设置</h2>
      <p class="mt-1 text-xs text-slate-400">点击标题展开已授权的管理栏目。</p>
    </div>
    <SettingsSection v-if="can('logs')" title="6. 日志" :icon="History" icon-class="text-cyan-400" @toggle="open => { if (open) logsLoaded = true }">
      <LogsView v-if="logsLoaded" @toast="emit('toast', $event)" />
    </SettingsSection>
    <SettingsSection v-if="isAdmin()" title="7. 用户管理" :icon="Users" icon-class="text-violet-400" @toggle="open => { if (open) usersLoaded = true }">
      <UsersView v-if="usersLoaded" @toast="emit('toast', $event)" />
    </SettingsSection>
  </div>
</template>
