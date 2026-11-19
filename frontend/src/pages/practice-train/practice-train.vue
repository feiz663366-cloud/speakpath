<script setup lang="ts">
import { computed, ref } from 'vue'
import { onLoad, onUnload } from '@dcloudio/uni-app'
import { practiceApi } from '../../services/practice-api'
import { handleActivationError } from '../../services/http'
import { RecordingCapture, arrayBufferToBase64 } from '../../services/recording-capture'

type Phase = 'idle' | 'recording' | 'reviewing' | 'analyzing'

type Task = {
  practice_type: 'reading' | 'free'
  material_id: string | null
  title: string
  prompt: string
  reference: string | null
  board: string | null
  duration_target_sec: number
  outline?: string[]
  phrases?: string[]
}

const task = ref<Task | null>(null)
const phase = ref<Phase>('idle')
const elapsed = ref(0)
const level = ref(0)
const partial = ref('')
const transcript = ref('')
const sessionId = ref('')
const errorText = ref('')
const micDenied = ref(false)

let capture: RecordingCapture | null = null
let timer: ReturnType<typeof setInterval> | null = null
let chain: Promise<void> = Promise.resolve()
let stopped = false

const targetMin = computed(() => Math.round((task.value?.duration_target_sec || 60) / 60))
const elapsedText = computed(() => {
  const total = Math.floor(elapsed.value)
  return `${String(Math.floor(total / 60)).padStart(2, '0')}:${String(total % 60).padStart(2, '0')}`
})
const progress = computed(() => {
  const target = task.value?.duration_target_sec || 60
  return Math.min(100, (elapsed.value / target) * 100)
})
const bars = computed(() => {
  // 22 根柱子，根据实时音量做动态高度
  const base = [0.32, 0.5, 0.4, 0.68, 0.55, 0.82, 0.62, 0.95, 0.72, 0.86, 0.6, 0.9, 0.74, 1, 0.66, 0.84, 0.52, 0.7, 0.44, 0.6, 0.36, 0.48]
  const boost = 0.35 + level.value * 0.9
  return base.map((value) => Math.max(0.12, Math.min(1, value * boost)))
})

const initTask = () => {
  const stored = uni.getStorageSync('yanlianPracticeTask')
  if (!stored) {
    uni.showToast({ title: '训练任务已失效，请重新选择', icon: 'none' })
    setTimeout(() => uni.navigateBack(), 900)
    return
  }
  task.value = stored as Task
}

/* ---------------------------------------------------------------- 录音 */
const enqueueChunk = (pcm: ArrayBuffer) => {
  const base64 = arrayBufferToBase64(pcm)
  const current = sessionId.value
  chain = chain
    .then(async () => {
      const res = await practiceApi.feedChunk(current, base64)
      if (res.partial) partial.value = res.partial
    })
    .catch(() => {
      /* 单块失败不影响整体，结束时以最终结果为准 */
    })
}

const startRecording = async () => {
  if (phase.value !== 'idle') return
  errorText.value = ''
  micDenied.value = false
  transcript.value = ''
  partial.value = ''
  elapsed.value = 0
  stopped = false

  try {
    const session = await practiceApi.createSession()
    sessionId.value = session.session_id
  } catch (error) {
    if (handleActivationError(error)) return
    errorText.value = `识别服务未就绪：${(error as Error).message}`
    uni.showModal({ title: '无法开始', content: errorText.value, showCancel: false })
    return
  }

  try {
    capture = new RecordingCapture({
      onChunk: (pcm) => enqueueChunk(pcm),
      onLevel: (value) => (level.value = value),
    })
    await capture.start()
  } catch (error) {
    capture = null
    micDenied.value = true
    // 错误文案由采集层按平台给好（浏览器 → 地址栏授权；小程序 → 右上角设置）
    const message = (error as Error).message || '麦克风启动失败'
    errorText.value = message
    uni.showModal({
      title: '需要麦克风权限',
      content: message,
      showCancel: false,
    })
    return
  }

  phase.value = 'recording'
  timer = setInterval(() => {
    elapsed.value += 1
    const target = task.value?.duration_target_sec || 60
    // 超过目标 60% 自动收尾，避免录音过长
    if (elapsed.value >= Math.min(target * 1.6, 330)) stopRecording()
  }, 1000)
}

const stopRecording = async () => {
  if (phase.value !== 'recording' || stopped) return
  stopped = true
  if (timer) clearInterval(timer)
  timer = null
  elapsed.value = Math.max(elapsed.value, capture?.duration || 0)
  if (capture) {
    try {
      await capture.stop()
    } catch {
      /* 忽略关闭异常 */
    }
    capture = null
  }
  phase.value = 'analyzing'
  try {
    await chain
    const res = await practiceApi.finishSession(sessionId.value)
    transcript.value = res.transcript || ''
    phase.value = 'reviewing'
    if (!res.transcript) {
      errorText.value = res.hint || '没有识别到内容，请检查麦克风后重试'
      return
    }
    // 识别结果没有标点，后台补一次断句；用户若已开始编辑则不覆盖
    practiceApi
      .punctuate(res.transcript)
      .then((result) => {
        if (result.text && transcript.value === res.transcript) transcript.value = result.text
      })
      .catch(() => {
        /* 断句失败不影响使用 */
      })
  } catch (error) {
    phase.value = 'reviewing'
    // 未激活：跳激活页，用户激活后返回仍停在当前界面，可再次提交
    if (handleActivationError(error)) return
    errorText.value = (error as Error).message
  }
}

/* ---------------------------------------------------------------- 提交评分 */
const submit = async () => {
  if (!task.value) return
  const text = transcript.value.trim()
  if (text.length < 10) {
    uni.showToast({ title: '内容太短，至少说十几个字', icon: 'none' })
    return
  }
  phase.value = 'analyzing'
  try {
    const report = await practiceApi.evaluate({
      session_id: sessionId.value || null,
      transcript: text,
      practice_type: task.value.practice_type,
      prompt: task.value.prompt,
      material_id: task.value.material_id,
      board: task.value.board,
      duration_target_sec: task.value.duration_target_sec,
    })
    uni.setStorageSync('yanlianPracticeReport', report)
    uni.redirectTo({ url: '/pages/practice-report/practice-report' })
  } catch (error) {
    phase.value = 'reviewing'
    if (handleActivationError(error)) return
    uni.showModal({ title: '评分失败', content: (error as Error).message, showCancel: false })
  }
}

const restart = () => {
  transcript.value = ''
  partial.value = ''
  elapsed.value = 0
  phase.value = 'idle'
}

const exit = () => {
  if (phase.value === 'recording') {
    uni.showModal({
      title: '结束本次训练？',
      content: '录音将不会保存评分',
      success: (res) => {
        if (res.confirm) {
          stopRecording().then(() => uni.navigateBack())
        }
      },
    })
    return
  }
  uni.navigateBack()
}

onLoad(() => initTask())

onUnload(() => {
  if (timer) clearInterval(timer)
  capture?.stop()
  capture = null
})
</script>

<template>
  <view class="page">

    <!-- 题目区 -->
    <view class="task-card">
      <text class="task-label">{{ task?.practice_type === 'reading' ? '朗读素材' : '本次题目' }}</text>
      <text class="task-title">{{ task?.title }}</text>
      <view v-if="task?.outline?.length" class="task-outline">
        <text v-for="(line, index) in task.outline.slice(0, 3)" :key="index" class="outline-item">{{ index + 1 }}. {{ line }}</text>
      </view>
    </view>

    <!-- 录音区 -->
    <view class="stage">
      <view class="timer-row">
        <text class="timer">{{ elapsedText }}</text>
        <text class="timer-target">目标 {{ targetMin }} 分钟</text>
      </view>
      <view class="progress-track">
        <view class="progress-fill" :style="{ width: progress + '%' }" />
      </view>

      <view class="wave" :class="{ live: phase === 'recording' }">
        <view v-for="(height, index) in bars" :key="index" class="bar" :style="{ height: (height * 100) + '%' }" />
      </view>

      <text class="stage-hint">
        <template v-if="phase === 'idle'">点下方按钮开始，说完再点一次结束</template>
        <template v-else-if="phase === 'recording'">正在聆听，可以一直说，不用按暂停</template>
        <template v-else-if="phase === 'analyzing'">正在处理…</template>
        <template v-else>核对一下识别结果，改完再生成报告</template>
      </text>

      <view v-if="phase === 'recording'" class="live-caption">
        <text class="caption-text">{{ partial || '…' }}</text>
      </view>
    </view>

    <!-- 操作区 -->
    <view v-if="phase === 'idle'" class="action-zone">
      <view class="record-btn" @click="startRecording">
        <text class="record-icon">◉</text>
      </view>
      <text class="action-label">开始录音</text>
    </view>

    <view v-else-if="phase === 'recording'" class="action-zone">
      <view class="record-btn recording" @click="stopRecording">
        <view class="stop-square" />
      </view>
      <text class="action-label">结束录音</text>
    </view>

    <view v-else-if="phase === 'reviewing'" class="review-zone">
      <view class="review-head">
        <text class="review-title">我的回答</text>
        <text class="review-tip">识别结果可修改</text>
      </view>
      <textarea v-model="transcript" class="review-input" :maxlength="4000" placeholder="识别结果会出现在这里，可以修改后再提交" />
      <text v-if="errorText" class="error-text">{{ errorText }}</text>
      <view class="review-actions">
        <view class="ghost-btn" @click="restart">重录</view>
        <view class="primary-btn" @click="submit">生成训练报告</view>
      </view>
    </view>

    <view v-else class="analyzing-zone">
      <view class="dot-row">
        <view class="dot" /><view class="dot" /><view class="dot" />
      </view>
      <text class="analyzing-text">AI 正在分析你的表达，约 5-15 秒</text>
    </view>
  </view>
</template>

<style scoped>
.page {
  min-height: 100vh;
  background: #fdf8f2;
  padding: 22rpx 28rpx 40rpx;
  box-sizing: border-box;
  display: flex;
  flex-direction: column;
}
.topbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 18rpx 4rpx 18rpx;
}
.topbar-back {
  font-size: 52rpx;
  color: #7a6552;
  width: 60rpx;
  line-height: 1;
}
.topbar-title {
  font-size: 32rpx;
  font-weight: 800;
  color: #2f2119;
}
.topbar-space {
  width: 60rpx;
}
.task-card {
  background: #fff;
  border-radius: 24rpx;
  padding: 24rpx 24rpx 26rpx;
  border: 1rpx solid #f2e4d4;
}
.task-label {
  display: block;
  font-size: 20rpx;
  color: #b09a86;
  font-weight: 600;
}
.task-title {
  display: block;
  font-size: 32rpx;
  font-weight: 800;
  color: #2b1f16;
  line-height: 1.5;
  margin-top: 12rpx;
}
.task-outline {
  margin-top: 16rpx;
  padding-top: 16rpx;
  border-top: 1rpx solid #f7ede2;
}
.outline-item {
  display: block;
  font-size: 22rpx;
  color: #8a7361;
  line-height: 1.7;
}
.stage {
  flex: 1;
  display: flex;
  flex-direction: column;
  align-items: center;
  padding-top: 44rpx;
}
.timer-row {
  display: flex;
  align-items: baseline;
  gap: 16rpx;
}
.timer {
  font-size: 72rpx;
  font-weight: 800;
  color: #2f2119;
  letter-spacing: 2rpx;
  font-variant-numeric: tabular-nums;
}
.timer-target {
  font-size: 21rpx;
  color: #b09a86;
}
.progress-track {
  width: 78%;
  height: 8rpx;
  background: #f0e2d2;
  border-radius: 8rpx;
  margin-top: 18rpx;
  overflow: hidden;
}
.progress-fill {
  height: 100%;
  background: linear-gradient(90deg, #d08a52, #b4582a);
  border-radius: 8rpx;
  transition: width 0.4s linear;
}
.wave {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 8rpx;
  height: 150rpx;
  margin-top: 40rpx;
  width: 100%;
}
.bar {
  width: 10rpx;
  border-radius: 8rpx;
  background: #e8d6c3;
  transition: height 0.12s ease-out;
}
.wave.live .bar {
  background: linear-gradient(180deg, #d07a42, #a8491f);
}
.stage-hint {
  display: block;
  font-size: 22rpx;
  color: #a08a77;
  margin-top: 12rpx;
  text-align: center;
}
.live-caption {
  margin-top: 26rpx;
  width: 100%;
  background: #fff;
  border: 1rpx solid #f2e4d4;
  border-radius: 18rpx;
  padding: 20rpx;
  min-height: 110rpx;
}
.caption-text {
  display: block;
  font-size: 25rpx;
  color: #5c4b3d;
  line-height: 1.7;
}
.action-zone {
  display: flex;
  flex-direction: column;
  align-items: center;
  padding: 20rpx 0 30rpx;
}
.record-btn {
  width: 148rpx;
  height: 148rpx;
  border-radius: 50%;
  background: linear-gradient(140deg, #c86a35, #9f4620);
  display: flex;
  align-items: center;
  justify-content: center;
  box-shadow: 0 16rpx 40rpx rgba(159, 70, 32, 0.32);
}
.record-btn.recording {
  background: linear-gradient(140deg, #d9534f, #a8322e);
  box-shadow: 0 16rpx 40rpx rgba(168, 50, 46, 0.34);
}
.record-icon {
  font-size: 46rpx;
  color: #fff8f0;
}
.stop-square {
  width: 46rpx;
  height: 46rpx;
  border-radius: 10rpx;
  background: #fff8f0;
}
.action-label {
  display: block;
  font-size: 23rpx;
  color: #a08a77;
  margin-top: 18rpx;
}
.review-zone {
  background: #fff;
  border-radius: 24rpx;
  border: 1rpx solid #f2e4d4;
  padding: 24rpx;
  margin-top: 10rpx;
}
.review-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 14rpx;
}
.review-title {
  font-size: 25rpx;
  font-weight: 800;
  color: #2f2119;
}
.review-tip {
  font-size: 19rpx;
  color: #b7a08a;
}
.review-input {
  width: 100%;
  height: 260rpx;
  background: #fbf6f0;
  border-radius: 16rpx;
  padding: 20rpx;
  font-size: 25rpx;
  line-height: 1.75;
  color: #3a2c21;
  box-sizing: border-box;
}
.error-text {
  display: block;
  font-size: 21rpx;
  color: #c0503f;
  margin-top: 12rpx;
}
.review-actions {
  display: flex;
  gap: 16rpx;
  margin-top: 22rpx;
}
.ghost-btn {
  width: 180rpx;
  text-align: center;
  padding: 24rpx 0;
  border-radius: 16rpx;
  border: 1rpx solid #e6cdb4;
  color: #8a6f58;
  font-size: 26rpx;
  font-weight: 700;
  background: #fff8f0;
}
.primary-btn {
  flex: 1;
  text-align: center;
  padding: 24rpx 0;
  border-radius: 16rpx;
  background: linear-gradient(135deg, #c06432, #a34d24);
  color: #fff8f0;
  font-size: 27rpx;
  font-weight: 800;
  box-shadow: 0 10rpx 24rpx rgba(163, 77, 36, 0.26);
}
.analyzing-zone {
  display: flex;
  flex-direction: column;
  align-items: center;
  padding: 40rpx 0;
}
.dot-row {
  display: flex;
  gap: 12rpx;
}
.dot {
  width: 14rpx;
  height: 14rpx;
  border-radius: 50%;
  background: #c08a62;
  animation: bounce 1.1s infinite ease-in-out;
}
.dot:nth-child(2) {
  animation-delay: 0.15s;
}
.dot:nth-child(3) {
  animation-delay: 0.3s;
}
@keyframes bounce {
  0%, 80%, 100% { transform: scale(0.7); opacity: 0.5; }
  40% { transform: scale(1.15); opacity: 1; }
}
.analyzing-text {
  font-size: 23rpx;
  color: #a08a77;
  margin-top: 20rpx;
}
</style>
