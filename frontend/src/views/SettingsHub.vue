<script setup>
import { computed, ref, watch } from 'vue'
import { Settings, History, Users } from 'lucide-vue-next'
import { can, isAdmin } from '../composables/usePermissions'
import SettingsView from './SettingsView.vue'
import LogsView from './LogsView.vue'
import UsersView from './UsersView.vue'

const emit = defineEmits(['toast', 'playback'])
const active = ref('')
const tabs = computed(() => [
  ...(can('settings') ? [{ id: 'config', label: '基础设置', icon: Settings }] : []),
  ...(can('logs') ? [{ id: 'logs', label: '日志', icon: History }] : []),
  ...(isAdmin() ? [{ id: 'users', label: '用户管理', icon: Users }] : []),
])
watch(tabs, value => {
  if (!value.some(tab => tab.id === active.value)) active.value = value[0]?.id || ''
}, { immediate: true })
</script>

<template>
  <div class="space-y-5">
    <nav aria-label="设置栏目" class="flex flex-wrap gap-2">
      <button v-for="tab in tabs" :key="tab.id" type="button" @click="active = tab.id"
        :aria-current="active === tab.id ? 'page' : undefined"
        class="flex items-center gap-2 rounded-xl px-4 py-2 text-sm font-medium border transition"
        :class="active === tab.id ? 'bg-cyan-500/15 border-cyan-400/40 text-cyan-200' : 'bg-surface border-white/10 text-slate-400 hover:text-white'">
        <component :is="tab.icon" class="w-4 h-4" />{{ tab.label }}
      </button>
    </nav>
    <SettingsView v-if="active === 'config' && can('settings')" @toast="emit('toast', $event)" @playback="emit('playback')" />
    <LogsView v-else-if="active === 'logs' && can('logs')" @toast="emit('toast', $event)" />
    <UsersView v-else-if="active === 'users' && isAdmin()" @toast="emit('toast', $event)" />
    <p v-else class="text-sm text-slate-400">没有可访问的设置栏目，请联系管理员。</p>
  </div>
</template>
