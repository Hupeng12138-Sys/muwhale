<script setup>
import { ref, computed, watch, onMounted, onUnmounted } from 'vue'
import { Compass, BellRing, History, Settings, Sparkles, LogOut, Tv, Users, User } from 'lucide-vue-next'
import { api, setToken } from './api/client'
import { isMediaSubscribed } from './utils/subscriptionMatch'
import LoginView from './components/LoginView.vue'
import DiscoverView from './views/DiscoverView.vue'
import SubscriptionsView from './views/SubscriptionsView.vue'
import LogsView from './views/LogsView.vue'
import SettingsView from './views/SettingsView.vue'
import PlaybackView from './views/PlaybackView.vue'
import MobileGuideView from './views/MobileGuideView.vue'
import MediaDetailModal from './components/MediaDetailModal.vue'
import DownloadModal from './components/DownloadModal.vue'
import SubscribeModal from './components/SubscribeModal.vue'
import UsersView from './views/UsersView.vue'
import AccountPasswordModal from './components/AccountPasswordModal.vue'
import { identity, applyIdentity, clearIdentity, can, isAdmin } from './composables/usePermissions'

const authChecked = ref(false)
const authenticated = ref(false)
const currentUser = ref('')
const isDefaultPassword = ref(false)
const showPassword = ref(false)
let authTimer

const activeTab = ref(location.hash === '#playback' ? 'playback' : location.hash === '#guide' ? 'guide' : 'discover')
const subsList = ref([])

function isItemSubscribed(item) {
  return isMediaSubscribed(item, subsList.value)
}

const detailItem = ref(null)
const showDetail = ref(false)
const downloadItem = ref(null)
const showDownload = ref(false)
const subscribeItem = ref(null)
const showSubscribe = ref(false)

const toasts = ref([])

function pushToast({ type = 'info', text }) {
  const id = Date.now() + Math.random()
  toasts.value.push({ id, type, text })
  setTimeout(() => {
    toasts.value = toasts.value.filter((t) => t.id !== id)
  }, 4200)
}

function openDetail(item) {
  detailItem.value = item
  showDetail.value = true
}

function openDownload(item) {
  if (!can('transfer')) { pushToast({ type: 'info', text: '请联系管理员开通网盘转存权限' }); return }
  downloadItem.value = item
  showDownload.value = true
}

function openSubscribe(item) {
  if (!can('subscriptions')) { pushToast({ type: 'info', text: '请联系管理员开通追剧权限' }); return }
  subscribeItem.value = item
  showSubscribe.value = true
}

function manageSubscription(item) {
  if (!can('subscriptions')) return
  activeTab.value = 'subscriptions'
  if (item?.title) {
    pushToast({ type: 'info', text: `已切换到订阅管理：${item.title}` })
  }
}

async function refreshSubs() {
  if (!authenticated.value || !can('subscriptions')) { subsList.value = []; return }
  try {
    const res = await api.listSubscriptions()
    subsList.value = res.items || []
  } catch {}
}

async function checkAuth() {
  try {
    const st = await api.authStatus()
    applyIdentity(st)
    authenticated.value = !!st.authenticated
    enforceAccess()
    currentUser.value = st.username || ''
    isDefaultPassword.value = Boolean(st.is_default_password)
    if (authenticated.value) {
      await refreshSubs()
    }
  } catch {
    authenticated.value = false
  } finally {
    authChecked.value = true
  }
}

function handleLoggedIn(info) {
  applyIdentity(info)
  enforceAccess()
  authenticated.value = true
  currentUser.value = info.username || ''
  isDefaultPassword.value = Boolean(info.isDefaultPassword)
  refreshSubs()
}

function clearSession() {
  setToken(''); clearIdentity(); authenticated.value = false; currentUser.value = ''; subsList.value = []
  activeTab.value = 'discover'; showDownload.value = false; showSubscribe.value = false; showDetail.value = false; showPassword.value = false
}
async function logout() { try { await api.logout() } catch {} finally { clearSession() } }
function onUnauthorized() { clearSession() }
function permittedTab(id) { return id === 'users' ? isAdmin() : can(id === 'guide' ? 'playback' : id) }
function enforceAccess() {
  if (!permittedTab(activeTab.value)) activeTab.value = 'discover'
  if (!can('subscriptions')) { showSubscribe.value = false; subsList.value = [] }
  if (!can('transfer')) showDownload.value = false
}
async function refreshAccess() {
  if (!authenticated.value) return
  try {
    const info = await api.authStatus()
    if (!info.authenticated) { clearSession(); return }
    applyIdentity(info); currentUser.value = info.username; enforceAccess()
  } catch {}
}
const allNavItems = [
  { id: 'discover', label: '发现', icon: Compass },
  { id: 'subscriptions', label: '追剧', icon: BellRing },
  { id: 'playback', label: '播放', icon: Tv },
  { id: 'logs', label: '日志', icon: History },
  { id: 'settings', label: '设置', icon: Settings },
  { id: 'users', label: '用户', icon: Users },
]
const navItems = computed(() => allNavItems.filter(n => permittedTab(n.id)))
watch(() => identity.value.role + '|' + identity.value.permissions.join(','), enforceAccess)

onMounted(() => {
  window.addEventListener('qp-unauthorized', onUnauthorized)
  window.addEventListener('qp-forbidden', refreshAccess)
  window.addEventListener('qp-auth-updated', refreshAccess)
  window.addEventListener('focus', refreshAccess)
  authTimer = setInterval(refreshAccess, 30000)
  checkAuth()
})

onUnmounted(() => {
  window.removeEventListener('qp-unauthorized', onUnauthorized)
  window.removeEventListener('qp-forbidden', refreshAccess)
  window.removeEventListener('qp-auth-updated', refreshAccess)
  window.removeEventListener('focus', refreshAccess)
  clearInterval(authTimer)
})
</script>

<template>
  <div v-if="!authChecked" class="min-h-screen flex items-center justify-center text-slate-400 text-sm">
    正在进入幕鲸...
  </div>

  <LoginView v-else-if="!authenticated" @logged-in="handleLoggedIn" />

  <div v-else class="min-h-screen flex flex-col text-slate-100">
    <!-- Top Glass Navbar -->
    <header class="sticky top-0 z-40 border-b border-white/[0.07] bg-canvas/75 backdrop-blur-2xl">
      <div class="max-w-7xl mx-auto px-3 sm:px-5 h-14 sm:h-16 flex items-center justify-between gap-3">
        <div class="flex items-center gap-2.5 cursor-pointer group" @click="activeTab = 'discover'">
          <img
            src="/logo.png"
            alt="幕鲸 MuWhale"
            class="w-9 h-9 sm:w-10 sm:h-10 object-contain drop-shadow-[0_4px_14px_rgba(99,102,241,0.45)] group-hover:scale-105 transition-transform"
          />
          <div>
            <div class="text-sm sm:text-base font-bold tracking-tight bg-gradient-to-r from-white via-indigo-100 to-cyan-200 bg-clip-text text-transparent leading-tight">
              幕鲸 <span class="font-medium text-xs text-slate-400">MuWhale</span>
            </div>
            <div class="text-[10px] text-slate-500 leading-tight">私人影院 · 自动追更</div>
          </div>
        </div>

        <!-- Desktop Pill Nav -->
        <nav aria-label="主导航" class="hidden lg:flex items-center gap-1 p-1 rounded-2xl bg-surface/70 border border-white/[0.07]">
          <button
            v-for="nav in navItems"
            :key="nav.id"
            @click="activeTab = nav.id"
            class="flex items-center gap-1.5 px-2 lg:px-4 py-1.5 rounded-xl text-sm font-medium transition-all"
            :class="
              activeTab === nav.id
                ? 'bg-gradient-to-r from-indigo-500/90 to-cyan-500/90 text-white shadow shadow-indigo-500/20'
                : 'text-slate-400 hover:text-white hover:bg-white/5'
            "
          >
            <component :is="nav.icon" class="w-4 h-4" />
            <span>{{ nav.label }}</span>
            <span
              v-if="nav.id === 'subscriptions' && subsList.length"
              class="ml-0.5 px-1.5 rounded-full text-[10px] bg-black/30 text-white"
            >
              {{ subsList.length }}
            </span>
          </button>
        </nav>

        <!-- User & Logout -->
        <div class="flex items-center gap-2">
          <span v-if="currentUser" class="text-xs text-slate-400 hidden md:inline max-w-24 truncate">{{ identity.username }}</span>
          <button type="button" @click="showPassword = true" aria-label="修改我的密码" title="修改我的密码" class="p-2 rounded-full bg-white/5 text-slate-300"><User class="w-4 h-4" /></button>
          <button
            @click="logout"
            title="退出登录"
            class="flex items-center gap-1.5 px-3 py-1.5 rounded-full bg-white/[0.06] hover:bg-white/15 border border-white/10 text-xs text-slate-300 transition"
          >
            <LogOut class="w-3.5 h-3.5" />
            <span class="hidden sm:inline">退出</span>
          </button>
        </div>
      </div>
    </header>

    <!-- Main content -->
    <main class="flex-1 max-w-7xl w-full mx-auto px-3 sm:px-5 py-4 sm:py-6 pb-28 lg:pb-10">
      <DiscoverView
        v-if="activeTab === 'discover'"
        :subscriptions="subsList"
        @select="openDetail"
        @download="openDownload"
        @subscribe="openSubscribe"
        @toast="pushToast"
        @go-settings="activeTab = 'settings'"
      />
      <SubscriptionsView @subscribe-more="openSubscribe"
        v-else-if="activeTab === 'subscriptions' && can('subscriptions')"
        @toast="pushToast"
        @changed="subsList = $event"
      />
      <UsersView v-else-if="activeTab === 'users' && isAdmin()" @toast="pushToast" />
      <LogsView @toast="pushToast" v-else-if="activeTab === 'logs' && can('logs')" />
      <PlaybackView v-else-if="activeTab === 'playback' && can('playback')" @toast="pushToast" @settings="activeTab = 'settings'" @guide="activeTab = 'guide'" />
      <MobileGuideView v-else-if="activeTab === 'guide' && can('playback')" @back="activeTab = 'playback'" @toast="pushToast" />
      <SettingsView v-else-if="activeTab === 'settings' && can('settings')" @toast="pushToast" @playback="activeTab = 'playback'" />
    </main>

    <!-- Floating Glass Mobile Bottom Tab Bar -->
    <nav aria-label="移动导航" class="lg:hidden fixed bottom-3 inset-x-3 z-40">
      <div :style="{ gridTemplateColumns: 'repeat(' + navItems.length + ', minmax(0,1fr))' }" class="grid h-16 rounded-2xl border border-white/15 bg-surface/85 backdrop-blur-2xl shadow-2xl shadow-black/70 px-1">
        <button
          v-for="nav in navItems"
          :key="nav.id"
          @click="activeTab = nav.id"
          class="flex flex-col items-center justify-center gap-0.5 text-[11px] font-medium transition relative rounded-xl my-1"
          :class="
            activeTab === nav.id
              ? 'text-white bg-gradient-to-b from-indigo-500/30 to-cyan-500/20'
              : 'text-slate-400'
          "
        >
          <component :is="nav.icon" class="w-5 h-5" :class="{ 'text-cyan-300': activeTab === nav.id }" />
          <span>{{ nav.label }}</span>
          <span
            v-if="nav.id === 'subscriptions' && subsList.length"
            class="absolute top-1 right-4 px-1.5 rounded-full text-[9px] bg-cyan-400 text-slate-950 font-bold"
          >
            {{ subsList.length }}
          </span>
        </button>
      </div>
    </nav>

    <!-- Modals -->
    <AccountPasswordModal v-if="showPassword" @close="showPassword = false" @updated="handleLoggedIn" />
    <MediaDetailModal
      :show="showDetail"
      :item="detailItem"
      :subscribed="isItemSubscribed(detailItem)"
      @close="showDetail = false"
      @download="openDownload"
      @subscribe="openSubscribe"
      @manage-sub="manageSubscription"
    />
    <DownloadModal
      :show="showDownload"
      :item="downloadItem"
      @close="showDownload = false"
      @toast="pushToast"
    />
    <SubscribeModal
      :show="showSubscribe"
      :item="subscribeItem"
      @close="showSubscribe = false"
      @created="refreshSubs"
      @toast="pushToast"
    />

    <!-- Toast stack -->
    <div class="fixed bottom-24 sm:bottom-5 right-3 sm:right-5 left-3 sm:left-auto z-50 space-y-2 sm:max-w-sm">
      <div
        v-for="t in toasts"
        :key="t.id"
        class="px-4 py-3 rounded-2xl text-xs font-medium shadow-2xl border backdrop-blur-xl"
        :class="
          t.type === 'success'
            ? 'bg-emerald-950/90 border-emerald-500/40 text-emerald-200'
            : t.type === 'error'
              ? 'bg-rose-950/90 border-rose-500/40 text-rose-200'
              : 'bg-surface/95 border-white/15 text-slate-100'
        "
      >
        {{ t.text }}
      </div>
    </div>
  </div>
</template>
