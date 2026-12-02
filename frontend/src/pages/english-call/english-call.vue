<script setup lang="ts">
import { computed, nextTick, ref } from 'vue'
import { onLoad, onUnload } from '@dcloudio/uni-app'
import { LiveClient, type LiveEvent } from '@/services/live-client'
import { VoiceCapture } from '@/services/voice-capture'
import { SpeechPlayer } from '@/services/speech-playback'
import { apiRequest, wechatLogin } from '@/services/api'
import { goBackOrHome } from '../../services/nav'
import { guardEntry } from '../../services/activation-guard'

type Bubble = {
  role: 'user' | 'assistant'
  content: string
  translation?: string
  correction?: string
}

type CallState = 'connecting' | 'idle' | 'user' | 'thinking' | 'speaking' | 'error'

const LEVEL_LABELS: Record<string, string> = {
  beginner: '入门',
  elementary: '初级',
  intermediate: '中级',
  advanced: '高级',
}
const TOPIC_LABELS: Record<string, string> = {
  daily: '日常交流',
  travel: '旅行出行',
  work: '职场沟通',
  interview: '求职面试',
  business: '商务交流',
  campus: '校园学习',
}

const level = ref('beginner')
const mode = ref('scene')
const topic = ref('daily')

const state = ref<CallState>('connecting')
const statusText = ref('正在接通…')
const errorText = ref('')
const micReady = ref(false)
const muted = ref(false)
const level01 = ref(0)
const elapsed = ref(0)
const showTextInput = ref(false)
const draft = ref('')
const asrProvider = ref('')

const userPartial = ref('')
const aiStreaming = ref('')
const bubbles = ref<Bubble[]>([])
const scrollTarget = ref('')

let client: LiveClient | null = null
let capture: VoiceCapture | null = null
let player: SpeechPlayer | null = null
let timer: ReturnType<typeof setInterval> | null = null
let boostTimer: ReturnType<typeof setInterval> | null = null
let generating = false
let playing = false
let releasing = false

const levelLabel = computed(() => LEVEL_LABELS[level.value] || '英语练习')
const topicLabel = computed(() => TOPIC_LABELS[topic.value] || '自由交流')
const elapsedText = computed(() => {
  const minutes = Math.floor(elapsed.value / 60)
  const seconds = elapsed.value % 60
  return `${String(minutes).padStart(2, '0')}:${String(seconds).padStart(2, '0')}`
})

/** AI 是否正在"占线"：生成中或播报中都算，此时不把麦克风音频送给识别 */
function aiBusy(): boolean {
  return generating || playing
}

function refreshStatus(): void {
  if (state.value === 'error') return
  if (state.value === 'connecting') {
    statusText.value = '正在接通…'
    return
  }
  if (generating) {
    statusText.value = 'AI 正在回答…'
    return
  }
  if (playing) {
    statusText.value = 'AI 正在说话（可以直接打断）'
    return
  }
  if (capture?.isSpeaking) {
    statusText.value = '正在听你说…'
    return
  }
  statusText.value = '我在听，随时可以说'
}

function scrollToBottom(): void {
  void nextTick(() => {
    const last = bubbles.value.length - 1
    scrollTarget.value = last >= 0 ? `bubble-${last}` : ''
  })
}

function pushBubble(bubble: Bubble): void {
  bubbles.value.push(bubble)
  scrollToBottom()
}

function handleEvent(event: LiveEvent): void {
  switch (event.type) {
    case 'ready':
      asrProvider.value = event.asr?.provider || ''
      if (event.asr && event.asr.model_ready === false) {
        errorText.value = event.asr.load_error || '语音识别模型未就绪，可先用文字输入。'
      }
      return
    case 'asr':
      if (event.partial) {
        userPartial.value = event.partial
        state.value = 'user'
        refreshStatus()
      }
      if (event.final) {
        userPartial.value = ''
        pushBubble({ role: 'user', content: event.final })
        state.value = 'thinking'
        refreshStatus()
      }
      return
    case 'reply_start':
      generating = true
      aiStreaming.value = ''
      state.value = 'thinking'
      refreshStatus()
      return
    case 'reply_delta':
      aiStreaming.value += event.text
      return
    case 'reply_sentence':
      // 收到一句就立刻朗读，不等整段生成完
      player?.enqueue(event.text)
      return
    case 'reply_done': {
      generating = false
      const text = (event.text || aiStreaming.value || '').trim()
      aiStreaming.value = ''
      if (text) {
        const last = bubbles.value[bubbles.value.length - 1]
        if (last && last.role === 'assistant' && last.content === text) {
          // 已存在，不重复插入
        } else {
          pushBubble({ role: 'assistant', content: text })
        }
      }
      refreshStatus()
      return
    }
    case 'enrich': {
      for (let i = bubbles.value.length - 1; i >= 0; i -= 1) {
        if (bubbles.value[i].role === 'assistant') {
          bubbles.value[i] = {
            ...bubbles.value[i],
            translation: event.translation || bubbles.value[i].translation,
            correction: event.correction || bubbles.value[i].correction,
          }
          break
        }
      }
      return
    }
    case 'error':
      errorText.value = event.message
      if (event.fatal === 'asr') {
        micReady.value = false
      }
      return
    default:
      return
  }
}

async function startCall(): Promise<void> {
  state.value = 'connecting'
  refreshStatus()
  errorText.value = ''

  player = new SpeechPlayer({
    onSpeakingChange: (value) => {
      playing = value
      if (value) state.value = 'speaking'
      else if (!generating) state.value = 'idle'
      refreshStatus()
    },
    onUnavailable: (reason) => {
      // 播报不可用时只提示一次，通话本身继续（字幕照常推进），不打断用户
      uni.showToast({ title: reason, icon: 'none', duration: 2600 })
    },
  })
  const rateMap: Record<string, number> = { beginner: 0.82, elementary: 0.9, intermediate: 0.98, advanced: 1.05 }
  player.setRate(rateMap[level.value] ?? 0.95)
  player.setLevel(level.value)

  client = new LiveClient({
    onEvent: handleEvent,
    onClose: () => {
      if (releasing) return
      if (state.value !== 'error') {
        errorText.value = '连接已断开，请返回重试。'
        state.value = 'error'
        statusText.value = '已断开'
      }
    },
  })

  try {
    await wechatLogin()
    const ready = await client.connect()
    asrProvider.value = ready.asr?.provider || ''
    client.start({ level: level.value, mode: mode.value, topic: topic.value, enrich: true })
  } catch (error) {
    state.value = 'error'
    statusText.value = '连接失败'
    errorText.value = error instanceof Error ? error.message : '无法连接实时服务'
    return
  }

  // 先让 AI 开口，再开麦克风，缩短第一句话的等待
  client.open()
  await startMicrophone()

  state.value = 'idle'
  refreshStatus()
  timer = setInterval(() => {
    elapsed.value += 1
  }, 1000)
}

async function startMicrophone(): Promise<void> {
  try {
    capture = new VoiceCapture(
      {
        onFrame: ({ pcm }) => {
          if (muted.value || !client) return
          if (aiBusy()) return // AI 说话期间不上传，避免把自己的声音当成用户
          client.sendAudio(pcm)
        },
        onLevel: (value) => {
          level01.value = value
        },
        onSpeechStart: () => {
          // 抢话：AI 还在说 → 立刻静音、掐断上游生成、补发刚才那几百毫秒
          if (aiBusy()) {
            player?.interrupt()
            client?.interrupt()
            generating = false
            playing = false
            for (const frame of capture?.takePreroll() || []) {
              client?.sendAudio(frame)
            }
          }
          state.value = 'user'
          refreshStatus()
        },
        onSpeechEnd: () => {
          client?.endOfSpeech()
          refreshStatus()
        },
        onError: (message) => {
          errorText.value = message
        },
      },
      { silenceMs: 320 },
    )
    await capture.start()
    micReady.value = true
    // 播报期间提高人声门槛，降低扬声器回声误触发
    boostTimer = setInterval(() => {
      capture?.setBoost(aiBusy() ? 1.8 : 1)
    }, 300)
  } catch (error) {
    micReady.value = false
    errorText.value =
      error instanceof Error
        ? `${error.message} 你也可以点右下角键盘图标用文字继续。`
        : '麦克风打开失败，可改用文字输入。'
    showTextInput.value = true
  }
}

function sendDraft(): void {
  const text = draft.value.trim()
  if (!text || !client) return
  draft.value = ''
  state.value = 'thinking'
  client.sendText(text)
  refreshStatus()
}

function toggleMute(): void {
  muted.value = !muted.value
}

async function hangUp(): Promise<void> {
  if (releasing) return
  releasing = true
  if (timer) clearInterval(timer)
  timer = null
  if (boostTimer) clearInterval(boostTimer)
  boostTimer = null
  capture?.stop()
  capture = null
  player?.interrupt()
  const userTurns = bubbles.value.filter((item) => item.role === 'user')
  const conversation = bubbles.value.map(({ role, content }) => ({ role, content }))

  try {
    client?.close()
  } catch {
    /* ignore */
  }

  if (userTurns.length < 1) {
    uni.showModal({
      title: '本次还没有对话',
      content: '至少说一句话才能生成复盘。',
      showCancel: false,
      success: () => goBackOrHome(),
    })
    releasing = false
    return
  }

  uni.showLoading({ title: '正在生成复盘…', mask: true })
  try {
    const report = await apiRequest<Record<string, unknown>>({
      url: '/english/review',
      data: { level: level.value, mode: mode.value, topic: topic.value, conversation },
    })
    uni.setStorageSync('yanlianEnglishLastReport', {
      ...report,
      config: {
        level: level.value,
        levelLabel: levelLabel.value,
        topic: topicLabel.value,
        mode: mode.value,
      },
      durationSeconds: Math.max(1, elapsed.value),
      conversation: bubbles.value,
      createdAt: new Date().toISOString(),
    })
    uni.hideLoading()
    uni.navigateTo({ url: '/pages/english-report/english-report' })
  } catch (error) {
    uni.hideLoading()
    uni.showToast({
      title: error instanceof Error ? error.message : '复盘生成失败',
      icon: 'none',
      duration: 2600,
    })
    releasing = false
  }
}

function back(): void {
  if (bubbles.value.length > 0) {
    uni.showModal({
      title: '结束本次通话？',
      content: '离开将不会保存本次复盘。',
      success: (result) => {
        if (result.confirm) {
          releasing = true
          capture?.stop()
          player?.interrupt()
          client?.close()
          goBackOrHome()
        }
      },
    })
    return
  }
  releasing = true
  capture?.stop()
  player?.interrupt()
  client?.close()
  goBackOrHome()
}

onLoad(async (query) => {
  if (!(await guardEntry())) return
  level.value = (query?.level as string) || 'beginner'
  mode.value = (query?.mode as string) || 'scene'
  topic.value = (query?.topic as string) || 'daily'
  void startCall()
})

onUnload(() => {
  releasing = true
  if (timer) clearInterval(timer)
  if (boostTimer) clearInterval(boostTimer)
  capture?.stop()
  player?.dispose()
  client?.close()
})
</script>

<template>
  <view class="call-page">
    <view class="topbar">
      <view class="back" @click="back">‹</view>
      <view class="meta">
        <text class="meta-title">{{ levelLabel }} · {{ topicLabel }}</text>
        <text class="meta-sub">{{ elapsedText }} · {{ state === 'connecting' ? '连接中' : '通话中' }}</text>
      </view>
      <view class="asr-tag">{{ asrProvider === 'vosk' ? '本地识别' : asrProvider || '识别中' }}</view>
    </view>

    <view class="stage">
      <view class="orb" :class="[state, { loud: level01 > 0.35 }]">
        <view class="ring ring-1" :style="{ transform: `scale(${1 + level01 * 0.28})` }"></view>
        <view class="ring ring-2" :style="{ transform: `scale(${1 + level01 * 0.5})`, opacity: 1 - level01 * 0.6 }"></view>
        <text class="orb-icon">{{ state === 'speaking' ? '🔊' : state === 'user' ? '🎙' : state === 'thinking' ? '…' : '📞' }}</text>
      </view>
      <text class="status">{{ statusText }}</text>
      <view class="bars">
        <view v-for="n in 5" :key="n" class="bar" :style="{ height: `${6 + level01 * 34 * (1 - Math.abs(n - 3) / 3)}px` }"></view>
      </view>
      <text v-if="errorText" class="error">{{ errorText }}</text>
    </view>

    <scroll-view class="feed" scroll-y :scroll-into-view="scrollTarget" :scroll-with-animation="true">
      <view v-for="(item, index) in bubbles" :id="`bubble-${index}`" :key="index" class="row" :class="item.role">
        <view class="bubble" :class="item.role">
          <text class="bubble-text">{{ item.content }}</text>
          <text v-if="item.translation" class="translation">{{ item.translation }}</text>
          <view v-if="item.correction" class="tip"><text class="tip-label">小提示</text><text class="tip-text">{{ item.correction }}</text></view>
        </view>
      </view>

      <view v-if="userPartial" class="row user">
        <view class="bubble user partial"><text class="bubble-text">{{ userPartial }}</text></view>
      </view>
      <view v-if="aiStreaming" class="row assistant">
        <view class="bubble assistant streaming"><text class="bubble-text">{{ aiStreaming }}<text class="caret">▍</text></text></view>
      </view>
      <view v-if="!bubbles.length && !aiStreaming && !userPartial" class="hint">
        <text>接通后直接说英语就行，不用按键。</text>
        <text class="hint-sub">AI 说话时你随时可以抢话，它会立刻停下来听你说。</text>
      </view>
      <view class="feed-bottom"></view>
    </scroll-view>

    <view class="composer">
      <view class="icon-btn" :class="{ off: muted }" @click="toggleMute"><text>{{ muted ? '🔇' : '🎙' }}</text></view>
      <view class="icon-btn" @click="showTextInput = !showTextInput"><text>⌨</text></view>
      <view class="hangup" @click="hangUp"><text>结束通话</text></view>
    </view>

    <view v-if="showTextInput" class="text-panel">
      <input
        v-model="draft"
        class="text-input"
        placeholder="也可以打字，回车发送"
        confirm-type="send"
        @confirm="sendDraft"
      />
      <view class="send" @click="sendDraft"><text>发送</text></view>
    </view>
  </view>
</template>

<style lang="scss" scoped>
/* ============================================================
   英语口语 · 实时通话（纸面成绩单体系）
   从暗色渐变主题改为纸面：纸白面 + 1px 描边 + 直角 + 发丝线。
   这是唯一允许状态色的页面：朱砂只用于
     · 录音中（.orb.user / .bars 之外的 .orb 描边）
     · AI 说话中（.orb.speaking / .caret）
     · 错误（.error）
   其余全部墨色。波纹/圆环改为静态发丝圆，渐变与阴影全部删除。
   ============================================================ */

.call-page {
  @include page-shell;
  min-height: 100vh;
  display: flex;
  flex-direction: column;
}

/* ---------------- 顶栏 ---------------- */
.topbar {
  display: flex;
  align-items: center;
  gap: $sp-3;
  padding: $sp-5 $page-x $sp-2;
}

.back {
  width: 60rpx;
  height: 60rpx;
  line-height: 54rpx;
  text-align: center;
  font-size: $fs-h1;
  color: $ink-900;
}

.meta {
  flex: 1;
  display: flex;
  flex-direction: column;
}

.meta-title {
  font-family: $font-cn;
  font-size: $fs-body-sm;
  font-weight: $fw-semibold;
  line-height: $lh-h3;
  color: $ink-900;
}

/* 计时是读数：等宽 + tabular-nums */
.meta-sub {
  margin-top: $sp-1;
  @include meta;
  font-variant-numeric: tabular-nums;
  color: $ink-600;
}

.asr-tag {
  padding: $sp-1 $sp-3;
  border: $border-default;
  border-radius: $r-1;
  background: transparent;
  @include meta;
  color: $ink-600;
}

/* ---------------- 舞台 ---------------- */
.stage {
  display: flex;
  flex-direction: column;
  align-items: center;
  padding: $sp-6 $page-x $sp-3;
}

/* 静态圆：paper-200 面 + 发丝描边，状态只改描边色 */
.orb {
  position: relative;
  width: 190rpx;
  height: 190rpx;
  display: flex;
  align-items: center;
  justify-content: center;
  border: 1px solid $border-hairline;
  border-radius: $r-full;
  background: $paper-200;
  transition: border-color $dur-base $ease-out;
}

.orb.user {
  border-color: $accent-500;
  background: $paper-000;
}

.orb.speaking {
  border-color: $accent-500;
  background: $paper-050;
}

.orb.thinking {
  border-color: $border-hairline;
  background: $paper-050;
}

.orb.error {
  border-color: $accent-500;
  background: $paper-000;
}

/* 波纹环：静态发丝圆，scale 由内联样式驱动，保留 */
.ring {
  position: absolute;
  inset: 0;
  border: 1px solid $border-hairline;
  border-radius: $r-full;
  transition: transform $dur-fast $ease-out;
}

.ring-2 {
  border-color: $border-subtle;
}

.orb-icon {
  font-size: $fs-h1;
  line-height: 1;
}

.status {
  margin-top: $sp-5;
  font-family: $font-cn;
  font-size: $fs-body-sm;
  line-height: $lh-body;
  letter-spacing: $ls-wide;
  color: $ink-800;
}

/* 音量指示：竖条墨色，直角 */
.bars {
  display: flex;
  align-items: flex-end;
  gap: $sp-2;
  height: 42rpx;
  margin-top: $sp-3;
}

.bar {
  width: 8rpx;
  border-radius: $r-0;
  background: $ink-900;
  transition: height $dur-fast $ease-linear;
}

/* 警示 */
.error {
  margin-top: $sp-4;
  padding: 0 $sp-4;
  text-align: center;
  font-family: $font-cn;
  font-size: $fs-caption;
  line-height: $lh-body;
  color: $accent-500;
}

/* ---------------- 对话流 ---------------- */
.feed {
  flex: 1;
  padding: $sp-4 $page-x 0;
  overflow: hidden;
}

.row {
  display: flex;
  margin-bottom: $sp-4;
}

.row.user {
  justify-content: flex-end;
}

.bubble {
  max-width: 82%;
  padding: $sp-4;
  background: $paper-050;
  border: $border-default;
  border-radius: $r-2;
}

.bubble.user {
  background: $paper-200;
  border: 1px solid $paper-300;
}

/* 识别中的半截话：降一档纸色，不用透明度糊 */
.bubble.partial {
  background: $paper-100;
}

/* 流式未完成：虚线描边 */
.bubble.streaming {
  border: 1px dashed $border-marker;
}

/* AI 说的话：唯一形态 = 引文块 */
.bubble.assistant .bubble-text {
  @include quote-block;
  display: block;
  word-break: break-word;
}

.bubble.user .bubble-text {
  display: block;
  font-family: $font-cn;
  font-size: $fs-body-sm;
  line-height: $lh-body;
  color: $ink-900;
  word-break: break-word;
}

/* AI 说话中，白名单第 4 条 */
.caret {
  color: $accent-500;
}

.translation {
  display: block;
  margin-top: $sp-2;
  font-family: $font-en;
  font-size: $fs-caption;
  line-height: $lh-body;
  color: $ink-500;
}

/* 小提示 = AI 点评，走引文块 */
.tip {
  margin-top: $sp-3;
  @include quote-block;
}

.tip-label {
  display: block;
  margin-bottom: $sp-1;
  @include label;
  color: $ink-600;
}

.tip-text {
  display: block;
}

.hint {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: $sp-3;
  padding: $sp-7 $sp-4;
}

.hint text {
  text-align: center;
  font-family: $font-cn;
  font-size: $fs-caption;
  line-height: $lh-body;
  color: $ink-600;
}

.hint .hint-sub {
  font-family: $font-cn;
  font-size: $fs-caption;
  line-height: $lh-body;
  color: $ink-500;
}

.feed-bottom {
  height: $sp-5;
}

/* ---------------- 底部操作条 ---------------- */
.composer {
  display: flex;
  align-items: center;
  gap: $sp-4;
  padding: $sp-4 $page-x;
  background: $bg-page;
  border-top: $border-default;
  @include safe-bottom($sp-3);
}

/* 圆形图标按钮：1px 墨色描边 */
.icon-btn {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 84rpx;
  height: 84rpx;
  border: 1px solid $ink-900;
  border-radius: $r-full;
  background: transparent;
  font-size: $fs-h3;
  line-height: 1;
}

/* 静音态：降为纸色描边 */
.icon-btn.off {
  border-color: $paper-400;
  background: $paper-200;
}

/* 结束通话 = 危险按钮形态：朱砂描边 + 朱砂文字，不填红底 */
.hangup {
  flex: 1;
  display: flex;
  align-items: center;
  justify-content: center;
  height: 84rpx;
  border: 1px solid $accent-500;
  border-radius: $r-2;
  background: transparent;
}

.hangup text {
  font-family: $font-cn;
  font-size: $fs-body-sm;
  font-weight: $fw-semibold;
  color: $accent-500;
}

/* ---------------- 文字输入面板 ---------------- */
.text-panel {
  display: flex;
  gap: $sp-3;
  padding: 0 $page-x $sp-5;
  background: $bg-page;
}

.text-input {
  flex: 1;
  box-sizing: border-box;
  height: 76rpx;
  padding: 0 $sp-4;
  background: $paper-000;
  border: $border-default;
  border-radius: $r-2;
  font-family: $font-cn;
  font-size: $fs-body-sm;
  color: $ink-900;
}

.send {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 120rpx;
  height: 76rpx;
  background: $ink-900;
  border-radius: $r-2;
}

.send text {
  font-family: $font-cn;
  font-size: $fs-caption;
  font-weight: $fw-semibold;
  color: $paper-050;
}
</style>
