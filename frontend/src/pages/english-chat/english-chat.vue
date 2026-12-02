<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, ref } from 'vue'
import { onLoad } from '@dcloudio/uni-app'
import { guardEntry } from '../../services/activation-guard'
import { apiRequest, uploadEnglishAudio, synthesizeEnglishSpeech } from '@/services/api'

type ChatMessage = { role: 'user' | 'assistant'; content: string; translation?: string; correction?: string; helpful_phrases?: string[] }
type ChatResponse = { reply: string; translation: string; correction: string; helpful_phrases: string[] }
type ReviewResponse = {
  total_score: number; overall_comment: string; level_observation: string;
  dimensions: { name: string; score: number; comment: string; evidence: string }[];
  corrections: { original: string; revised: string; reason: string }[];
  useful_phrases: string[]; strengths: string[]; improvements: string[]; next_practice: string
}

const level = ref('beginner')
const mode = ref('scene')
const topic = ref('daily')
const correctionMode = ref('after')
const messages = ref<ChatMessage[]>([])
const draft = ref('')
const loading = ref(false)
const starting = ref(true)
const errorText = ref('')
const isRecording = ref(false)
const isRecognizing = ref(false)
const isReviewing = ref(false)
const isSpeaking = ref(false)
let currentAudio: any = null
const startedAt = ref(Date.now())
const recorder = ref<any>(null)
const recognition = ref<any>(null)
const scrollIntoView = computed(() => `msg-${Math.max(0, messages.value.length - 1)}`)

const levelLabel = computed(() => ({ beginner: '入门', elementary: '初级', intermediate: '中级', advanced: '高级' }[level.value] || '初级'))
const topicLabel = computed(() => ({ daily: '日常交流', travel: '旅行出行', work: '职场沟通', interview: '求职面试', business: '商务交流', campus: '校园学习' }[topic.value] || '日常交流'))

onLoad(async (options) => {
  if (!(await guardEntry())) return
  level.value = String(options?.level || 'beginner')
  mode.value = String(options?.mode || 'scene')
  topic.value = String(options?.topic || 'daily')
  correctionMode.value = String(options?.correction || 'after')
  startedAt.value = Date.now()
  startConversation()
  setupRecorder()
})

onBeforeUnmount(() => {
  try { recognition.value?.stop?.() } catch { /* ignore */ }
  try { if (isRecording.value) recorder.value?.stop?.() } catch { /* ignore */ }
  try { currentAudio?.stop?.(); currentAudio?.destroy?.() } catch { /* ignore */ }
})

function setupRecorder() {
  // #ifdef MP-WEIXIN
  try {
    recorder.value = uni.getRecorderManager()
    recorder.value.onStop(async (result: { tempFilePath: string }) => {
      isRecording.value = false
      if (!result?.tempFilePath) return
      isRecognizing.value = true
      uni.showLoading({ title: '正在识别英语…', mask: true })
      try {
        const resultText = await uploadEnglishAudio(result.tempFilePath, 'mp3')
        draft.value = resultText.text
        uni.showToast({ title: '识别完成，请检查后发送', icon: 'none', duration: 2200 })
      } catch (error) {
        uni.showToast({ title: error instanceof Error ? error.message : '识别失败', icon: 'none', duration: 2600 })
      } finally {
        isRecognizing.value = false
        uni.hideLoading()
      }
    })
    recorder.value.onError((error: { errMsg?: string }) => {
      isRecording.value = false
      uni.showToast({ title: error.errMsg || '录音失败', icon: 'none' })
    })
  } catch {
    // Runtime may not expose the recorder API in preview environments.
  }
  // #endif
}

async function startConversation() {
  starting.value = true
  errorText.value = ''
  try {
    const response = await apiRequest<ChatResponse>({
      url: '/english/chat',
      data: { level: level.value, mode: mode.value, topic: topic.value, user_message: '', history: [], correction_mode: correctionMode.value },
    })
    messages.value.push({ role: 'assistant', content: response.reply, translation: response.translation, helpful_phrases: response.helpful_phrases })
  } catch (error) {
    errorText.value = error instanceof Error ? error.message : '无法开始对话'
  } finally {
    starting.value = false
  }
}

async function sendMessage() {
  const text = draft.value.trim()
  if (!text || loading.value || isRecording.value || isRecognizing.value) return
  const previous = messages.value.map(({ role, content }) => ({ role, content }))
  messages.value.push({ role: 'user', content: text })
  draft.value = ''
  loading.value = true
  errorText.value = ''
  try {
    const response = await apiRequest<ChatResponse>({
      url: '/english/chat',
      data: {
        level: level.value,
        mode: mode.value,
        topic: topic.value,
        user_message: text,
        history: previous.slice(-16),
        correction_mode: correctionMode.value,
      },
    })
    messages.value.push({ role: 'assistant', content: response.reply, translation: response.translation, correction: response.correction, helpful_phrases: response.helpful_phrases })
    await nextTick()
  } catch (error) {
    messages.value.pop()
    draft.value = text
    errorText.value = error instanceof Error ? error.message : '发送失败，请重试'
  } finally {
    loading.value = false
  }
}

function startVoiceInput() {
  // #ifdef H5
  const browserWindow = window as unknown as {
    SpeechRecognition?: new () => any
    webkitSpeechRecognition?: new () => any
  }
  const SpeechRecognitionCtor = browserWindow.SpeechRecognition || browserWindow.webkitSpeechRecognition
  if (!SpeechRecognitionCtor) {
    uni.showModal({ title: '当前浏览器不支持语音识别', content: '可以直接输入英文，或使用最新版 Chrome 浏览器打开 H5 版本。', showCancel: false })
    return
  }
  try {
    const instance = new SpeechRecognitionCtor()
    recognition.value = instance
    instance.lang = 'en-US'
    instance.interimResults = true
    instance.continuous = false
    instance.maxAlternatives = 1
    isRecognizing.value = true
    let finalText = ''
    instance.onresult = (event: any) => {
      let interim = ''
      for (let i = event.resultIndex; i < event.results.length; i += 1) {
        const transcript = event.results[i][0]?.transcript || ''
        if (event.results[i].isFinal) finalText += transcript
        else interim += transcript
      }
      draft.value = `${finalText}${interim}`.trim()
    }
    instance.onerror = (event: { error?: string }) => {
      isRecognizing.value = false
      if (event.error !== 'no-speech' && event.error !== 'aborted') {
        uni.showToast({ title: '语音识别暂不可用，请改用文字输入', icon: 'none' })
      }
    }
    instance.onend = () => { isRecognizing.value = false }
    instance.start()
  } catch {
    isRecognizing.value = false
    uni.showToast({ title: '无法启动麦克风，请检查浏览器权限', icon: 'none' })
  }
  // #endif

  // #ifdef MP-WEIXIN
  if (!recorder.value) {
    uni.showToast({ title: '录音能力初始化失败，请重新进入页面', icon: 'none' })
    return
  }
  if (isRecording.value) {
    recorder.value.stop()
    return
  }
  uni.authorize({
    scope: 'scope.record',
    success: () => {
      isRecording.value = true
      recorder.value.start({ duration: 55000, sampleRate: 16000, numberOfChannels: 1, encodeBitRate: 48000, format: 'mp3' })
    },
    fail: () => uni.showModal({ title: '需要麦克风权限', content: '请在小程序设置中允许使用麦克风，再进行口语练习。', showCancel: false }),
  })
  // #endif
}

async function speak(text: string) {
  if (isSpeaking.value) return
  isSpeaking.value = true
  try {
    const result = await synthesizeEnglishSpeech(text, level.value)
    // #ifdef H5
    if (typeof window !== 'undefined') {
      currentAudio?.pause?.()
      currentAudio = new Audio(`data:audio/mpeg;base64,${result.audio_base64}`)
      currentAudio.onended = () => { isSpeaking.value = false }
      currentAudio.onerror = () => { isSpeaking.value = false; uni.showToast({ title: '音频播放失败', icon: 'none' }) }
      await currentAudio.play()
      return
    }
    // #endif
    // #ifdef MP-WEIXIN
    await new Promise<void>((resolve, reject) => {
      const filePath = `${wx.env.USER_DATA_PATH}/yanlian-tts-${Date.now()}.mp3`
      const fs = uni.getFileSystemManager()
      fs.writeFile({
        filePath,
        data: result.audio_base64,
        encoding: 'base64',
        success: () => {
          currentAudio = uni.createInnerAudioContext()
          currentAudio.src = filePath
          currentAudio.onEnded(() => {
            currentAudio?.destroy?.()
            currentAudio = null
            isSpeaking.value = false
            fs.unlink({ filePath, fail: () => undefined })
            resolve()
          })
          currentAudio.onError((error: { errMsg?: string }) => {
            currentAudio?.destroy?.()
            currentAudio = null
            isSpeaking.value = false
            fs.unlink({ filePath, fail: () => undefined })
            reject(new Error(error.errMsg || '音频播放失败'))
          })
          currentAudio.play()
        },
        fail: (error: { errMsg?: string }) => reject(new Error(error.errMsg || '无法保存语音文件')),
      })
    })
    // #endif
  } catch (error) {
    // #ifdef H5
    if (typeof window !== 'undefined' && 'speechSynthesis' in window) {
      currentAudio = null
      window.speechSynthesis.cancel()
      const utterance = new SpeechSynthesisUtterance(text)
      utterance.lang = 'en-US'
      utterance.rate = level.value === 'beginner' ? 0.82 : 0.95
      utterance.onend = () => { isSpeaking.value = false }
      utterance.onerror = () => { isSpeaking.value = false }
      window.speechSynthesis.speak(utterance)
      return
    }
    // #endif
    isSpeaking.value = false
    isSpeaking.value = false
    uni.showToast({ title: error instanceof Error ? error.message : '语音播报暂不可用', icon: 'none', duration: 2400 })
  }
}

async function finishPractice() {
  if (isRecording.value) recorder.value?.stop?.()
  const userTurns = messages.value.filter((message) => message.role === 'user')
  if (!userTurns.length) {
    uni.showToast({ title: '至少完成一轮回答后才能生成复盘', icon: 'none' })
    return
  }
  isReviewing.value = true
  uni.showLoading({ title: '正在生成复盘…', mask: true })
  try {
    const report = await apiRequest<ReviewResponse>({
      url: '/english/review',
      data: {
        level: level.value,
        mode: mode.value,
        topic: topic.value,
        conversation: messages.value.slice(-40).map(({ role, content }) => ({ role, content })),
      },
    })
    uni.setStorageSync('yanlianEnglishLastReport', {
      ...report,
      config: { level: level.value, levelLabel: levelLabel.value, topic: topicLabel.value, mode: mode.value },
      durationSeconds: Math.max(1, Math.round((Date.now() - startedAt.value) / 1000)),
      conversation: messages.value,
      createdAt: new Date().toISOString(),
    })
    uni.hideLoading()
    uni.navigateTo({ url: '/pages/english-report/english-report' })
  } catch (error) {
    uni.hideLoading()
    uni.showToast({ title: error instanceof Error ? error.message : '复盘生成失败', icon: 'none', duration: 2600 })
  } finally {
    isReviewing.value = false
  }
}
</script>

<template>
  <view class="chat-page">
    <view class="chat-header">
      <view><text class="header-title">英语口语练习</text><text class="header-sub">{{ levelLabel }} · {{ topicLabel }}</text></view>
      <view class="end-button" :class="{ disabled: isReviewing }" @click="finishPractice">结束并复盘</view>
    </view>
    <view class="coach-tip"><text class="tip-dot"></text><text>尽量用英语回答。遇到不会表达的内容，可以先用简单句。</text></view>

    <scroll-view class="conversation" scroll-y :scroll-into-view="scrollIntoView" :scroll-with-animation="true">
      <view class="session-intro"><text>本次练习</text><text class="session-chip">{{ mode === 'scene' ? 'AI 情景对话' : '自由口语' }}</text></view>
      <view v-for="(message, index) in messages" :id="`msg-${index}`" :key="index" class="message-row" :class="message.role">
        <view v-if="message.role === 'assistant'" class="avatar">AI</view>
        <view class="bubble-wrap">
          <view class="bubble" :class="message.role">
            <text class="message-text">{{ message.content }}</text>
            <view v-if="message.role === 'assistant'" class="bubble-actions" @click="speak(message.content)"> <text>🔊</text><text>朗读</text></view>
          </view>
          <view v-if="message.role === 'assistant' && message.translation" class="translation">{{ message.translation }}</view>
          <view v-if="message.correction" class="correction"><text class="correction-title">表达小提示</text><text>{{ message.correction }}</text></view>
          <view v-if="message.helpful_phrases?.length" class="phrase-list"><text v-for="(phrase, pIndex) in message.helpful_phrases" :key="pIndex" class="phrase">{{ phrase }}</text></view>
        </view>
        <view v-if="message.role === 'user'" class="avatar user-avatar">我</view>
      </view>
      <view v-if="starting" class="loading-line">AI 正在准备对话…</view>
      <view v-if="loading" class="message-row assistant"><view class="avatar">AI</view><view class="typing">正在组织语言…</view></view>
      <view v-if="errorText" class="error-box"><text>{{ errorText }}</text><text class="retry" @click="startConversation">重新连接</text></view>
      <view class="conversation-bottom"></view>
    </scroll-view>

    <view class="composer-wrap">
      <view v-if="isRecognizing" class="record-hint">正在识别语音，请稍候…</view>
      <view v-else-if="isRecording" class="record-hint recording">正在录音，点击麦克风结束录音</view>
      <view class="composer">
        <view class="mic-button" :class="{ recording: isRecording, busy: isRecognizing }" @click="startVoiceInput">{{ isRecording ? '■' : '🎙' }}</view>
        <textarea v-model="draft" class="input" auto-height maxlength="3000" placeholder="输入英文，或点击麦克风说英语…" :disabled="loading || isRecognizing" />
        <button class="send-button" :disabled="!draft.trim() || loading || isRecognizing" @click="sendMessage">发送</button>
      </view>
      <text class="composer-note">{{ mode === 'scene' ? '保持自然交流，不必追求每句话都完美。' : '尽量多说一些，AI 会根据你的水平继续追问。' }}</text>
    </view>
  </view>
</template>

<style lang="scss" scoped>
/* ============================================================
   英语口语 · 文字对话（纸面成绩单体系）
   只承载样式：纸白面 + 1px 描边 + 直角 + 发丝分隔线，无阴影无渐变。
   AI 说的话 / AI 点评一律 quote-block（3rpx 墨竖线 + 24rpx 缩进）。
   朱砂只出现在「录音中」与「错误提示」两处（白名单第 2 / 4 条）。
   ============================================================ */

.chat-page {
  @include page-shell;
  height: 100vh;
  display: flex;
  flex-direction: column;
}

/* ---------------- 顶部 ---------------- */
.chat-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: var(--status-bar-height, 0px) $page-x $sp-3;
  background: $paper-000;
  border-bottom: $border-default;
}

.header-title {
  display: block;
  font-family: $font-cn;
  font-size: $fs-body;
  font-weight: $fw-semibold;
  line-height: $lh-h3;
  color: $ink-900;
}

.header-sub {
  display: block;
  margin-top: $sp-1;
  @include meta;
  color: $ink-500;
}

/* 文字按钮：1px 墨色描边 + 直角半档圆角，不加底色 */
.end-button {
  padding: $sp-2 $sp-4;
  border: 1px solid $ink-900;
  border-radius: $r-2;
  font-family: $font-cn;
  font-size: $fs-caption;
  font-weight: $fw-medium;
  line-height: $lh-tight;
  color: $ink-900;
}

.end-button.disabled {
  opacity: 0.4;
}

/* ---------------- 提示条 ---------------- */
.coach-tip {
  display: flex;
  align-items: center;
  gap: $sp-2;
  padding: $sp-3 $page-x;
  background: $paper-200;
  font-family: $font-cn;
  font-size: $fs-caption;
  line-height: $lh-body;
  color: $ink-600;
}

.tip-dot {
  display: inline-block;
  flex-shrink: 0;
  width: 8rpx;
  height: 8rpx;
  border-radius: $r-full;
  background: $ink-500;
}

/* ---------------- 会话流 ---------------- */
.conversation {
  flex: 1;
  height: 0;
  padding: 0 $page-x-tight;
}

.session-intro {
  display: flex;
  align-items: center;
  gap: $sp-3;
  margin: $sp-5 0;
  @include meta;
  color: $ink-500;
}

.session-chip {
  padding: $sp-1 $sp-2;
  border: $border-default;
  border-radius: $r-1;
  @include meta;
  color: $ink-600;
}

.message-row {
  display: flex;
  align-items: flex-start;
  gap: $sp-3;
  margin: 0 0 $sp-5;
}

.message-row.user {
  justify-content: flex-end;
}

/* 头像：直角小方块 + 1px 描边，不用彩色圆底 */
.avatar {
  flex: none;
  display: flex;
  align-items: center;
  justify-content: center;
  width: 56rpx;
  height: 56rpx;
  border: $border-default;
  border-radius: $r-1;
  background: $paper-000;
  font-family: $font-en;
  font-size: $fs-label;
  font-weight: $fw-medium;
  letter-spacing: $ls-meta;
  color: $ink-600;
}

.user-avatar {
  background: $paper-200;
  color: $ink-900;
}

.bubble-wrap {
  max-width: 82%;
  display: flex;
  flex-direction: column;
  align-items: flex-start;
}

.message-row.user .bubble-wrap {
  align-items: flex-end;
}

.bubble {
  padding: $sp-4;
  background: $paper-050;
  border: $border-default;
  border-radius: $r-2;
}

.bubble.user {
  background: $paper-200;
  border: 1px solid $paper-300;
}

/* AI 说的话：唯一形态 = 引文块 */
.bubble.assistant .message-text {
  @include quote-block;
  display: block;
  word-break: break-word;
}

.bubble.user .message-text {
  display: block;
  font-family: $font-cn;
  font-size: $fs-body-sm;
  line-height: $lh-body;
  color: $ink-900;
  word-break: break-word;
}

.bubble-actions {
  display: flex;
  align-items: center;
  gap: $sp-2;
  margin-top: $sp-3;
  padding-top: $sp-2;
  border-top: $border-default;
  @include meta;
  color: $ink-600;
}

.translation {
  display: block;
  margin-top: $sp-2;
  font-family: $font-en;
  font-size: $fs-caption;
  line-height: $lh-body;
  color: $ink-500;
}

/* AI 表达小提示 = AI 点评，仍走引文块 */
.correction {
  margin-top: $sp-3;
  @include quote-block;
}

.correction-title {
  display: block;
  margin-bottom: $sp-1;
  @include label;
  color: $ink-600;
}

/* 可复用短语：纯文字行，不用彩色 chip */
.phrase-list {
  display: flex;
  flex-direction: column;
  gap: $sp-1;
  margin-top: $sp-3;
}

.phrase {
  display: block;
  font-family: $font-en;
  font-size: $fs-caption;
  line-height: $lh-body;
  color: $ink-600;
}

.loading-line {
  padding: $sp-5 0;
  text-align: center;
  @include meta;
  color: $ink-500;
}

.typing {
  padding: $sp-3 $sp-4;
  background: $paper-050;
  border: $border-default;
  border-radius: $r-2;
  @include meta;
  color: $ink-500;
}

/* 错误提示 = 警示，白名单第 2 条 */
.error-box {
  padding: $sp-3 $sp-4;
  border: 1px solid $accent-500;
  border-left-width: 3rpx;
  border-radius: $r-0;
  font-family: $font-cn;
  font-size: $fs-caption;
  line-height: $lh-body;
  color: $accent-500;
}

.retry {
  display: inline-block;
  margin-left: $sp-3;
  font-weight: $fw-medium;
  color: $ink-900;
  text-decoration: underline;
  text-decoration-thickness: 1px;
  text-underline-offset: 6rpx;
}

.conversation-bottom {
  height: $sp-5;
}

/* ---------------- 输入区（底部固定条） ---------------- */
.composer-wrap {
  background: $bg-page;
  border-top: $border-default;
  padding: $sp-4 $page-x-tight;
  @include safe-bottom($sp-3);
}

.record-hint {
  margin-bottom: $sp-2;
  text-align: center;
  @include meta;
  color: $ink-600;
}

/* 录音中，白名单第 4 条 */
.record-hint.recording {
  color: $accent-500;
}

.composer {
  display: flex;
  align-items: flex-end;
  gap: $sp-3;
}

.mic-button {
  flex: none;
  display: flex;
  align-items: center;
  justify-content: center;
  width: 76rpx;
  height: 76rpx;
  border: 1px solid $ink-900;
  border-radius: $r-full;
  background: $paper-000;
  font-size: $fs-h3;
  line-height: 1;
  color: $ink-900;
}

/* 录音中：只换描边与字色，不填红底 */
.mic-button.recording {
  border-color: $accent-500;
  color: $accent-500;
}

.mic-button.busy {
  opacity: 0.4;
}

.input {
  flex: 1;
  box-sizing: border-box;
  min-height: 74rpx;
  max-height: 180rpx;
  padding: $sp-3 $sp-4;
  background: $paper-000;
  border: $border-default;
  border-radius: $r-2;
  font-family: $font-cn;
  font-size: $fs-body-sm;
  line-height: $lh-tight;
  color: $ink-900;
}

/* 主按钮：墨色实心 + 8rpx 直角 */
.send-button {
  flex: none;
  width: 100rpx;
  height: 74rpx;
  line-height: 74rpx;
  margin: 0;
  padding: 0;
  background: $ink-900;
  border: 0;
  border-radius: $r-2;
  font-family: $font-cn;
  font-size: $fs-caption;
  font-weight: $fw-semibold;
  color: $paper-050;
}

.send-button[disabled] {
  background: $paper-300;
  color: $paper-050;
}

.composer-note {
  display: block;
  margin: $sp-2 0 0;
  @include meta;
  color: $ink-500;
}
</style>
