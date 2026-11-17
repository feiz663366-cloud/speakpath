<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, ref } from 'vue'
import { onLoad } from '@dcloudio/uni-app'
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

onLoad((options) => {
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

<style scoped>
.chat-page{height:100vh;display:flex;flex-direction:column;background:#f5f7fa;color:#1d293b}.chat-header{padding:var(--status-bar-height, 0px) 28rpx 18rpx;display:flex;align-items:center;justify-content:space-between;background:#fff;border-bottom:1rpx solid #edf0f4}.header-title{display:block;font-size:30rpx;font-weight:800}.header-sub{display:block;font-size:20rpx;color:#8a94a4;margin-top:6rpx}.end-button{padding:14rpx 20rpx;background:#edf3ff;color:#315d9e;border-radius:30rpx;font-size:21rpx;font-weight:700}.end-button.disabled{opacity:.5}.coach-tip{display:flex;align-items:center;gap:10rpx;padding:15rpx 26rpx;background:#f0f5fc;color:#637894;font-size:20rpx}.tip-dot{width:10rpx;height:10rpx;border-radius:50%;background:#6d91c7}.conversation{flex:1;height:0;padding:0 24rpx}.session-intro{display:flex;align-items:center;gap:12rpx;margin:22rpx 0 26rpx;color:#8a94a4;font-size:20rpx}.session-chip{padding:7rpx 13rpx;background:#e9eef6;color:#667a98;border-radius:20rpx;font-size:18rpx}.message-row{display:flex;align-items:flex-start;gap:12rpx;margin:0 0 23rpx}.message-row.user{justify-content:flex-end}.avatar{flex:none;width:58rpx;height:58rpx;border-radius:19rpx;background:#e4edfb;color:#315d9e;font-size:21rpx;font-weight:800;display:flex;align-items:center;justify-content:center}.user-avatar{background:#dcefe6;color:#317754}.bubble-wrap{max-width:82%;display:flex;flex-direction:column;align-items:flex-start}.message-row.user .bubble-wrap{align-items:flex-end}.bubble{padding:20rpx 21rpx;border-radius:8rpx 21rpx 21rpx 21rpx;background:#fff;box-shadow:0 4rpx 16rpx rgba(25,42,70,.04)}.bubble.user{background:#eaf2ff;border-radius:21rpx 8rpx 21rpx 21rpx}.message-text{font-size:25rpx;line-height:1.6;color:#283449;word-break:break-word}.bubble-actions{display:flex;align-items:center;gap:7rpx;color:#6684b0;font-size:19rpx;margin-top:12rpx}.translation{font-size:20rpx;color:#7f8999;line-height:1.5;padding:10rpx 6rpx 0}.correction{margin-top:10rpx;padding:13rpx 15rpx;border-radius:12rpx;background:#fff7e9;color:#936d36;font-size:20rpx;line-height:1.5}.correction-title{display:block;font-weight:800;margin-bottom:4rpx}.phrase-list{display:flex;flex-wrap:wrap;gap:8rpx;margin-top:10rpx}.phrase{background:#edf5ef;color:#4f8061;padding:8rpx 12rpx;border-radius:9rpx;font-size:18rpx}.loading-line{text-align:center;color:#8b96a5;font-size:21rpx;padding:20rpx}.typing{background:#fff;color:#8b96a5;padding:18rpx 22rpx;border-radius:8rpx 20rpx 20rpx 20rpx;font-size:22rpx}.error-box{padding:18rpx;background:#fff0ef;color:#aa4d48;border-radius:12rpx;font-size:20rpx;line-height:1.5}.retry{display:inline-block;margin-left:12rpx;color:#355f9d;font-weight:800}.conversation-bottom{height:22rpx}.composer-wrap{padding:16rpx 20rpx calc(18rpx + env(safe-area-inset-bottom));background:#fff;border-top:1rpx solid #edf0f4}.record-hint{text-align:center;color:#6982a7;font-size:19rpx;margin-bottom:10rpx}.record-hint.recording{color:#c55d59}.composer{display:flex;align-items:flex-end;gap:12rpx}.mic-button{width:76rpx;height:76rpx;border-radius:22rpx;background:#edf3ff;color:#315d9e;display:flex;align-items:center;justify-content:center;font-size:28rpx;flex:none}.mic-button.recording{background:#fff0ef;color:#c6534d}.mic-button.busy{opacity:.5}.input{flex:1;min-height:74rpx;max-height:180rpx;background:#f3f5f8;border-radius:18rpx;padding:18rpx 17rpx;font-size:23rpx;line-height:1.45}.send-button{flex:none;width:100rpx;height:74rpx;line-height:74rpx;border-radius:17rpx;background:#172b4d;color:#fff;font-size:23rpx;font-weight:750;margin:0}.send-button[disabled]{background:#b6c0cf;color:#f6f8fb}.composer-note{display:block;color:#a0a8b4;font-size:18rpx;margin:10rpx 4rpx 0}
</style>
