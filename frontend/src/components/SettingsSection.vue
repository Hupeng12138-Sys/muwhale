<script setup>
import { ChevronDown } from 'lucide-vue-next'
defineProps({ title: { type: String, required: true }, icon: [Object, Function], iconClass: String, hint: String })
const emit = defineEmits(['toggle'])
</script>

<template>
  <details class="settings-section rounded-2xl bg-surface border border-white/10" @toggle="emit('toggle', $event.target.open)">
    <summary class="flex items-center gap-3 p-5 cursor-pointer list-none rounded-2xl hover:bg-white/[0.03] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400">
      <component :is="icon" v-if="icon" class="w-5 h-5 shrink-0" :class="iconClass" />
      <span class="min-w-0 flex-1 text-sm font-semibold text-white break-words">{{ title }}<small v-if="hint" class="ml-2 text-[11px] font-normal text-slate-400">{{ hint }}</small></span>
      <ChevronDown class="section-chevron w-4 h-4 shrink-0 text-slate-400 transition-transform" />
    </summary>
    <div class="p-5 pt-4 space-y-4 border-t border-white/5"><slot /></div>
  </details>
</template>

<style scoped>
summary::-webkit-details-marker { display: none; }
.settings-section[open] > summary .section-chevron { transform: rotate(180deg); }
</style>
