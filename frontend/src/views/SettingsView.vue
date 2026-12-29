<script setup>
import { ref, computed, onMounted } from 'vue'
import { Save, Cloud, Search, Tv, Bell, Film, CheckCircle2, Loader2 } from 'lucide-vue-next'
import { api } from '../api/client'
import SettingsSection from '../components/SettingsSection.vue'
import StrmEmbySettings from '../components/StrmEmbySettings.vue'

const emit = defineEmits(['toast', 'playback'])

const settings = ref({
  quark: {
    cookie: '',
    tv_dir: '/影视/电视剧',
    movie_dir: '/影视/电影',
    anime_dir: '/影视/动漫',
    variety_dir: '/影视/综艺',
    filter_ads: true,
    ad_keywords: '广告,推广,公众号,加群,扫码,备用,必看,教程,下载APP',
  },
  pansou: {
    base_url: 'http://localhost:8888',
    token: '',
    timeout: 25,
  },
  smartstrm: {
    enabled: true,
    webhook_url: '',
    default_task: '电视剧',
    tv_task: '电视剧',
    movie_task: '电影',
    anime_task: '动漫',
    variety_task: '综艺',
    event: 'cs_strm',
    path_prefix: '',
  },
  tmdb: {
    api_key: '',
    api_base: 'https://api.themoviedb.org/3',
    image_base: 'https://image.tmdb.org/t/p/w500',
    proxy: '',
    omdb_api_key: '',
  },
  notify: {
    enabled: false,
    on_success: true,
    on_error: true,
    telegram_enabled: false,
    telegram_bot_token: '',
    telegram_chat_id: '',
    telegram_api_base: 'https://api.telegram.org',
    wecom_enabled: false,
    wecom_webhook_url: '',
    bark_enabled: false,
    bark_url: '',
    webhook_enabled: false,
    webhook_url: '',
  },
})

const saving = ref(false)
const testing = ref('')
const quarkStatus = ref(null)
const integrationRefreshKey = ref(0)

const defaultDirs = computed(() =>
  [...new Set([settings.value.quark.tv_dir, settings.value.quark.movie_dir, settings.value.quark.anime_dir, settings.value.quark.variety_dir].filter(Boolean))]
)

async function load() {
  try {
    const data = await api.getSettings()
    settings.value = data
  } catch (e) {
    emit('toast', { type: 'error', text: `读取配置失败: ${e.message}` })
  }
}

async function save() {
  saving.value = true
  try {
    await api.saveSettings(settings.value)
    integrationRefreshKey.value++
    emit('toast', { type: 'success', text: '基础设置已保存' })
  } catch (e) {
    emit('toast', { type: 'error', text: `保存失败: ${e.message}` })
  } finally {
    saving.value = false
  }
}

async function testQuark() {
  testing.value = 'quark'
  try {
    const res = await api.testQuark(settings.value.quark)
    quarkStatus.value = res
    emit('toast', { type: res.ok ? 'success' : 'error', text: res.message })
  } finally {
    testing.value = ''
  }
}

async function testPansou() {
  testing.value = 'pansou'
  try {
    const res = await api.testPansou(settings.value.pansou)
    emit('toast', { type: res.ok ? 'success' : 'error', text: `PanSou: ${res.message}` })
  } finally {
    testing.value = ''
  }
}

async function testSmartStrm() {
  testing.value = 'smartstrm'
  try {
    const res = await api.testSmartStrm({
      savepath: settings.value.quark.tv_dir || '/影视/电视剧',
      category: 'tv',
      settings: settings.value.smartstrm,
    })
    emit('toast', { type: res.ok ? 'success' : 'error', text: res.message })
  } finally {
    testing.value = ''
  }
}

async function testNotify() {
  testing.value = 'notify'
  try {
    const res = await api.testNotify({ settings: settings.value.notify })
    emit('toast', { type: res.ok ? 'success' : 'error', text: res.message })
  } finally {
    testing.value = ''
  }
}

onMounted(load)
</script>

<template>
  <div class="max-w-4xl mx-auto space-y-6 pb-10">
    <div class="flex items-center justify-between gap-3 flex-wrap">
      <div>
        <h2 class="text-lg font-semibold text-white">系统设置</h2>
        <p class="text-xs text-slate-400 mt-0.5">
          管理默认存储账号、STRM 与 Emby 联动及搜索/通知/安全配置。更多夸克账号在「播放 → 存储管理」添加，保存时可逐次选择。
        </p>
      </div>
      <button
        @click="save"
        :disabled="saving"
        class="flex items-center gap-2 px-5 py-2.5 rounded-xl bg-cyan-500 hover:bg-cyan-400 text-slate-950 font-semibold text-sm transition disabled:opacity-50"
      >
        <Loader2 v-if="saving" class="w-4 h-4 animate-spin" />
        <Save v-else class="w-4 h-4" />
        保存基础设置
      </button>
    </div>

    <!-- 1. Storage Account -->
    <SettingsSection title="1. 默认主存储账号" :icon="Cloud" icon-class="text-cyan-400">
      <div class="flex items-center justify-end gap-2 flex-wrap">
        
        <button
          @click="testQuark"
          :disabled="testing === 'quark'"
          class="px-3 py-1.5 rounded-lg bg-white/10 hover:bg-white/15 text-xs text-slate-200 transition"
        >
          {{ testing === 'quark' ? '检测中...' : '检测 Cookie 与容量' }}
        </button>
      </div>

      <div
        v-if="quarkStatus?.ok"
        class="flex items-center gap-2 rounded-xl bg-emerald-500/10 border border-emerald-500/20 px-3.5 py-2 text-xs text-emerald-300"
      >
        <CheckCircle2 class="w-4 h-4 shrink-0" />
        <span>
          {{ quarkStatus.nickname }} · 已用 {{ quarkStatus.used_gb }} GB / 总容量 {{ quarkStatus.total_gb }} GB（剩余
          {{ quarkStatus.free_gb }} GB）
        </span>
      </div>

      <p class="text-xs text-slate-400">
        此处维护默认主账号和分类目录模板。可在「播放 → 存储管理」添加其他夸克 Cookie 账号，搜索转存、自动选优和追剧均可选择目标账号。主账号的 TV 播放绑定仍在下方维护；其他账号使用各自的 STRM 任务。
      </p>
      <div>
        <label class="block text-xs text-slate-400 mb-1">夸克 Cookie（从 pan.quark.cn 浏览器 F12 请求头复制）</label>
        <textarea
          v-model="settings.quark.cookie"
          rows="3"
          placeholder="粘贴完整的 Cookie 字符串..."
          class="w-full rounded-xl bg-canvas border border-white/10 px-3 py-2 text-xs text-slate-200 font-mono focus:outline-none focus:border-cyan-500"
        />
      </div>

      <div class="grid grid-cols-1 sm:grid-cols-2 gap-3">
        <div>
          <label class="block text-xs text-slate-400 mb-1">电视剧默认根目录</label>
          <input v-model="settings.quark.tv_dir" class="w-full rounded-lg bg-canvas border border-white/10 px-3 py-2 text-sm text-white" />
        </div>
        <div>
          <label class="block text-xs text-slate-400 mb-1">电影默认根目录</label>
          <input v-model="settings.quark.movie_dir" class="w-full rounded-lg bg-canvas border border-white/10 px-3 py-2 text-sm text-white" />
        </div>
        <div>
          <label class="block text-xs text-slate-400 mb-1">动漫默认根目录</label>
          <input v-model="settings.quark.anime_dir" class="w-full rounded-lg bg-canvas border border-white/10 px-3 py-2 text-sm text-white" />
        </div>
        <div>
          <label class="block text-xs text-slate-400 mb-1">综艺默认根目录</label>
          <input v-model="settings.quark.variety_dir" class="w-full rounded-lg bg-canvas border border-white/10 px-3 py-2 text-sm text-white" />
        </div>
      </div>

      <div class="flex flex-col sm:flex-row sm:items-center gap-3 pt-1">
        <label class="flex items-center gap-2 text-xs text-slate-300 cursor-pointer shrink-0">
          <input type="checkbox" v-model="settings.quark.filter_ads" class="rounded bg-canvas border-slate-600 text-cyan-500" />
          自动过滤广告/说明文件
        </label>
        <input
          v-model="settings.quark.ad_keywords"
          placeholder="广告过滤关键词，逗号分隔"
          class="flex-1 rounded-lg bg-canvas border border-white/10 px-3 py-1.5 text-xs text-slate-300"
        />
      </div>
    </SettingsSection>

    <!-- 2. STRM Auto-Generation & Emby Refresh -->
    <div class="space-y-4">
      <StrmEmbySettings
        :refresh-key="integrationRefreshKey"
        :directories="defaultDirs"
        @toast="emit('toast', $event)"
        @playback="emit('playback')"
      />

      <!-- Optional External SmartStrm Fallback -->
      <SettingsSection title="可选备用：SmartStrm 外部 Webhook（仅在未启用内置 Quark302 时生效）" :icon="Tv" icon-class="text-emerald-400">
        <div class="space-y-3 mt-4">
          <div class="flex items-center justify-between gap-2 flex-wrap">
            <label class="flex items-center gap-1.5 text-xs text-slate-300 cursor-pointer">
              <input type="checkbox" v-model="settings.smartstrm.enabled" class="rounded bg-canvas border-slate-600 text-emerald-500" />
              启用 SmartStrm 外部联动
            </label>
            <button
              @click="testSmartStrm"
              :disabled="testing === 'smartstrm'"
              class="px-3 py-1.5 rounded-lg bg-white/10 hover:bg-white/15 text-xs text-slate-200 transition"
            >
              {{ testing === 'smartstrm' ? '触发中...' : '测试 Webhook' }}
            </button>
          </div>
          <div class="grid grid-cols-1 sm:grid-cols-3 gap-3">
            <div class="sm:col-span-2">
              <label class="block text-xs text-slate-400 mb-1">SmartStrm Webhook 地址</label>
              <input
                v-model="settings.smartstrm.webhook_url"
                placeholder="http://192.168.1.10:8024/webhook/你的Token"
                class="w-full rounded-lg bg-canvas border border-white/10 px-3 py-2 text-sm text-white"
              />
            </div>
            <div>
              <label class="block text-xs text-slate-400 mb-1">路径前缀映射（可选）</label>
              <input
                v-model="settings.smartstrm.path_prefix"
                placeholder="如 /quark，直连留空"
                class="w-full rounded-lg bg-canvas border border-white/10 px-3 py-2 text-sm text-white"
              />
            </div>
          </div>
          <div class="grid grid-cols-2 sm:grid-cols-4 gap-3">
            <div>
              <label class="block text-xs text-slate-400 mb-1">电视剧任务名</label>
              <input v-model="settings.smartstrm.tv_task" class="w-full rounded-lg bg-canvas border border-white/10 px-3 py-2 text-xs text-white" />
            </div>
            <div>
              <label class="block text-xs text-slate-400 mb-1">电影任务名</label>
              <input v-model="settings.smartstrm.movie_task" class="w-full rounded-lg bg-canvas border border-white/10 px-3 py-2 text-xs text-white" />
            </div>
            <div>
              <label class="block text-xs text-slate-400 mb-1">动漫任务名</label>
              <input v-model="settings.smartstrm.anime_task" class="w-full rounded-lg bg-canvas border border-white/10 px-3 py-2 text-xs text-white" />
            </div>
            <div>
              <label class="block text-xs text-slate-400 mb-1">综艺任务名</label>
              <input v-model="settings.smartstrm.variety_task" class="w-full rounded-lg bg-canvas border border-white/10 px-3 py-2 text-xs text-white" />
            </div>
          </div>
          <p class="text-[11px] text-slate-400">修改此处后请点击页面右上角「保存基础设置」生效。</p>
        </div>
      </SettingsSection>
    </div>

    <!-- 3. PanSou Settings -->
    <SettingsSection title="3. PanSou 搜索服务" :icon="Search" icon-class="text-cyan-400">
      <div class="flex items-center justify-end">
        
        <button
          @click="testPansou"
          :disabled="testing === 'pansou'"
          class="px-3 py-1.5 rounded-lg bg-white/10 hover:bg-white/15 text-xs text-slate-200 transition"
        >
          {{ testing === 'pansou' ? '测试中...' : '测试连通性' }}
        </button>
      </div>
      <div class="grid grid-cols-1 sm:grid-cols-3 gap-3">
        <div class="sm:col-span-2">
          <label class="block text-xs text-slate-400 mb-1">PanSou API 地址</label>
          <input
            v-model="settings.pansou.base_url"
            placeholder="http://192.168.1.10:8888"
            class="w-full rounded-lg bg-canvas border border-white/10 px-3 py-2 text-sm text-white"
          />
        </div>
        <div>
          <label class="block text-xs text-slate-400 mb-1">访问 Token（可选）</label>
          <input
            v-model="settings.pansou.token"
            type="password"
            placeholder="未开启鉴权可留空"
            class="w-full rounded-lg bg-canvas border border-white/10 px-3 py-2 text-sm text-white"
          />
        </div>
      </div>
    </SettingsSection>

    <!-- 4. Notifications -->
    <SettingsSection title="4. 消息通知推送" :icon="Bell" icon-class="text-amber-400">
      <div class="flex items-center justify-end">
        
        <div class="flex items-center gap-3">
          <label class="flex items-center gap-1.5 text-xs text-slate-300 cursor-pointer">
            <input type="checkbox" v-model="settings.notify.enabled" class="rounded bg-canvas border-slate-600 text-amber-500" />
            启用通知
          </label>
          <button
            @click="testNotify"
            :disabled="testing === 'notify'"
            class="px-3 py-1.5 rounded-lg bg-white/10 hover:bg-white/15 text-xs text-slate-200 transition"
          >
            {{ testing === 'notify' ? '发送中...' : '发送测试通知' }}
          </button>
        </div>
      </div>

      <div class="flex gap-5 text-xs text-slate-300">
        <label class="flex items-center gap-1.5 cursor-pointer">
          <input type="checkbox" v-model="settings.notify.on_success" class="rounded bg-canvas border-slate-600" />
          入库成功时通知
        </label>
        <label class="flex items-center gap-1.5 cursor-pointer">
          <input type="checkbox" v-model="settings.notify.on_error" class="rounded bg-canvas border-slate-600" />
          搜索/转存失败时通知
        </label>
      </div>

      <div class="rounded-xl bg-canvas/60 border border-white/5 p-3.5 space-y-2.5">
        <label class="flex items-center gap-2 text-xs font-medium text-slate-200 cursor-pointer">
          <input type="checkbox" v-model="settings.notify.telegram_enabled" class="rounded bg-canvas border-slate-600" />
          Telegram Bot
        </label>
        <div v-if="settings.notify.telegram_enabled" class="grid grid-cols-1 sm:grid-cols-3 gap-2.5">
          <input v-model="settings.notify.telegram_bot_token" placeholder="Bot Token" class="rounded-lg bg-surface border border-white/10 px-3 py-1.5 text-xs text-white" />
          <input v-model="settings.notify.telegram_chat_id" placeholder="Chat ID" class="rounded-lg bg-surface border border-white/10 px-3 py-1.5 text-xs text-white" />
          <input v-model="settings.notify.telegram_api_base" placeholder="API 地址(支持反代)" class="rounded-lg bg-surface border border-white/10 px-3 py-1.5 text-xs text-white" />
        </div>
      </div>

      <div class="rounded-xl bg-canvas/60 border border-white/5 p-3.5 space-y-2.5">
        <label class="flex items-center gap-2 text-xs font-medium text-slate-200 cursor-pointer">
          <input type="checkbox" v-model="settings.notify.wecom_enabled" class="rounded bg-canvas border-slate-600" />
          企业微信群机器人 Webhook
        </label>
        <input
          v-if="settings.notify.wecom_enabled"
          v-model="settings.notify.wecom_webhook_url"
          placeholder="https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=..."
          class="w-full rounded-lg bg-surface border border-white/10 px-3 py-1.5 text-xs text-white"
        />
      </div>

      <div class="rounded-xl bg-canvas/60 border border-white/5 p-3.5 space-y-2.5">
        <label class="flex items-center gap-2 text-xs font-medium text-slate-200 cursor-pointer">
          <input type="checkbox" v-model="settings.notify.bark_enabled" class="rounded bg-canvas border-slate-600" />
          Bark (iOS 推送)
        </label>
        <input
          v-if="settings.notify.bark_enabled"
          v-model="settings.notify.bark_url"
          placeholder="https://api.day.app/你的DeviceKey"
          class="w-full rounded-lg bg-surface border border-white/10 px-3 py-1.5 text-xs text-white"
        />
      </div>

      <div class="rounded-xl bg-canvas/60 border border-white/5 p-3.5 space-y-2.5">
        <label class="flex items-center gap-2 text-xs font-medium text-slate-200 cursor-pointer">
          <input type="checkbox" v-model="settings.notify.webhook_enabled" class="rounded bg-canvas border-slate-600" />
          自定义 Webhook (POST JSON)
        </label>
        <input
          v-if="settings.notify.webhook_enabled"
          v-model="settings.notify.webhook_url"
          placeholder="https://your-notify-endpoint/hook"
          class="w-full rounded-lg bg-surface border border-white/10 px-3 py-1.5 text-xs text-white"
        />
      </div>
    </SettingsSection>

    <!-- 5. TMDB & Ratings Settings -->
    <SettingsSection title="5. TMDB &amp; 国外评分（IMDb / 烂番茄）" :icon="Film" icon-class="text-violet-400">
      
      <div class="grid grid-cols-1 sm:grid-cols-3 gap-3">
        <div>
          <label class="block text-xs text-slate-400 mb-1">TMDB API Key（可选）</label>
          <input v-model="settings.tmdb.api_key" placeholder="填上可开启 TMDB 榜单与播出日历" class="w-full rounded-lg bg-canvas border border-white/10 px-3 py-2 text-sm text-white" />
        </div>
        <div>
          <label class="block text-xs text-slate-400 mb-1">OMDb API Key（可选，增强烂番茄/IMDb评分）</label>
          <input v-model="settings.tmdb.omdb_api_key" placeholder="omdbapi.com 免费 Key，留空也可直抓烂番茄" class="w-full rounded-lg bg-canvas border border-white/10 px-3 py-2 text-sm text-white" />
        </div>
        <div>
          <label class="block text-xs text-slate-400 mb-1">HTTP 代理（可选）</label>
          <input v-model="settings.tmdb.proxy" placeholder="如 http://192.168.1.10:7890" class="w-full rounded-lg bg-canvas border border-white/10 px-3 py-2 text-sm text-white" />
        </div>
      </div>
    </SettingsSection>

  </div>
</template>
