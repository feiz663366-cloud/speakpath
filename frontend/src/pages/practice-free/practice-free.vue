<script setup lang="ts">
import { computed, ref } from 'vue'
import { onLoad, onUnload } from '@dcloudio/uni-app'
import { practiceApi, type Board, type GeneratedTopic } from '../../services/practice-api'
import { handleActivationError } from '../../services/http'
import { RecordingCapture, arrayBufferToBase64 } from '../../services/recording-capture'

const topic = ref('')
const boards = ref<Board[]>([])
const activeBoard = ref('improv')
const durationMin = ref(1)
const loading = ref(false)
const generating = ref(false)
const result = ref<GeneratedTopic | null>(null)
const hintOpen = ref(true)

const recording = ref(false)
const recognizing = ref(false)
let capture: RecordingCapture | null = null
let chunks: ArrayBuffer[] = []

const durations = [1, 2, 3, 5]
const activeBoardName = computed(() => boards.value.find((b) => b.key === activeBoard.value)?.name || '')

const loadBoards = async () => {
  try {
    const data = await practiceApi.boards()
    boards.value = data.free_boards
  } catch (error) {
    uni.showToast({ title: (error as Error).message, icon: 'none' })
  }
}

const generate = async () => {
  const text = topic.value.trim()
  if (!text) {
    uni.showToast({ title: '先输入你想练的话题', icon: 'none' })
    return
  }
  generating.value = true
  try {
    result.value = await practiceApi.generate({
      topic_hint: text,
      board: activeBoard.value,
      duration_sec: durationMin.value * 60,
    })
  } catch (error) {
    if (handleActivationError(error)) return
    uni.showToast({ title: (error as Error).message, icon: 'none' })
  } finally {
    generating.value = false
  }
}

/* ---------------------------------------------------------------- 语音输入话题 */
const mergeChunks = (): ArrayBuffer => {
  const total = chunks.reduce((sum, item) => sum + item.byteLength, 0)
  const merged = new Uint8Array(total)
  let offset = 0
  for (const item of chunks) {
    merged.set(new Uint8Array(item), offset)
    offset += item.byteLength
  }
  return merged.buffer
}

const toggleRecord = async () => {
  if (recognizing.value) return
  if (recording.value) {
    recording.value = false
    await capture?.stop()
    capture = null
    if (!chunks.length) return
    recognizing.value = true
    try {
      const pcm = mergeChunks()
      chunks = []
      const res = await practiceApi.transcribe(arrayBufferToBase64(pcm))
      if (res.transcript) {
        topic.value = res.transcript.slice(0, 60)
        uni.showToast({ title: '已转为文字', icon: 'none' })
      } else {
        uni.showToast({ title: '没听清，请再说一次', icon: 'none' })
      }
    } catch (error) {
      if (handleActivationError(error)) return
      uni.showToast({ title: (error as Error).message, icon: 'none' })
    } finally {
      recognizing.value = false
    }
    return
  }

  try {
    chunks = []
    capture = new RecordingCapture({
      onChunk: (pcm) => chunks.push(pcm),
    })
    await capture.start()
    recording.value = true
    uni.showToast({ title: '请说出话题，说完再点一次结束', icon: 'none' })
  } catch (error) {
    capture = null
    uni.showToast({ title: (error as Error).message, icon: 'none' })
  }
}

/* ---------------------------------------------------------------- 开始训练 */
const startTraining = () => {
  if (!result.value) return
  const item = result.value
  uni.setStorageSync('yanlianPracticeTask', {
    practice_type: 'free',
    material_id: null,
    title: item.title,
    prompt: `${item.prompt}\n${item.title}`,
    reference: null,
    board: activeBoard.value,
    duration_target_sec: durationMin.value * 60,
    outline: item.outline,
    phrases: item.phrases,
  })
  uni.navigateTo({ url: `/pages/practice-train/practice-train?duration=${durationMin.value * 60}` })
}

onLoad((options: any) => {
  if (options?.board) activeBoard.value = options.board
  loadBoards()
})

onUnload(() => {
  capture?.stop()
  capture = null
})
</script>

<template>
  <view class="page">

    <view class="intro">
      <text class="intro-eyebrow">自由论述</text>
      <text class="intro-title">输入你想练的话题</text>
      <text class="intro-desc">手动输入，或点麦克风说出话题，AI 会生成适合开口练习的题目</text>
    </view>

    <text class="field-label">话题</text>
    <view class="topic-row">
      <input v-model="topic" class="topic-input" placeholder="例如：面试、如何拒绝别人" maxlength="60" />
      <view class="voice-btn" :class="{ active: recording, busy: recognizing }" @click="toggleRecord">
        <text class="voice-icon">{{ recording ? '■' : '◉' }}</text>
        <text class="voice-text">{{ recognizing ? '识别中' : recording ? '结束' : '语音' }}</text>
      </view>
    </view>

    <text class="field-label">练习板块</text>
    <scroll-view class="board-scroll" scroll-x :show-scrollbar="false">
      <view class="board-chips">
        <view
          v-for="board in boards"
          :key="board.key"
          class="board-chip"
          :class="{ active: activeBoard === board.key }"
          @click="activeBoard = board.key"
        >
          {{ board.name }}
        </view>
      </view>
    </scroll-view>

    <text class="field-label">练习时长</text>
    <view class="duration-row">
      <view
        v-for="minute in durations"
        :key="minute"
        class="duration-item"
        :class="{ active: durationMin === minute }"
        @click="durationMin = minute"
      >
        {{ minute }}分钟
      </view>
    </view>

    <button class="generate-btn" :disabled="generating" @click="generate">
      {{ generating ? 'AI 正在出题…' : result ? '重新生成题目' : '生成题目' }}
    </button>

    <view v-if="result" class="result-card">
      <view class="result-head">
        <text class="result-tag">生成题目 · {{ activeBoardName }}</text>
      </view>
      <text class="result-title">{{ result.title }}</text>

      <view v-if="result.outline.length" class="block">
        <text class="block-title">表达思路</text>
        <view v-for="(line, index) in result.outline" :key="index" class="outline-line">
          <text class="outline-index">{{ index + 1 }}.</text>
          <text class="outline-text">{{ line }}</text>
        </view>
      </view>

      <view v-if="result.phrases.length" class="block">
        <text class="block-title">可用句式</text>
        <view v-for="(phrase, index) in result.phrases" :key="index" class="phrase-line">{{ phrase }}</view>
      </view>

      <view v-if="result.hint" class="hint-box">
        <view class="hint-head" @click="hintOpen = !hintOpen">
          <text class="hint-title">答案提示</text>
          <text class="hint-toggle">{{ hintOpen ? '收起' : '展开' }}</text>
        </view>
        <text v-if="hintOpen" class="hint-text">{{ result.hint }}</text>
      </view>
    </view>

    <view v-if="result" class="bottom-bar">
      <button class="start-btn" @click="startTraining">
        <text class="start-icon">◉</text>
        <text>开始训练</text>
      </button>
    </view>
    <view v-else class="bottom-space" />
  </view>
</template>

<style scoped>
.page {
  min-height: 100vh;
  background: #fdf8f2;
  padding: 22rpx 28rpx 200rpx;
  box-sizing: border-box;
}
.topbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 18rpx 4rpx 20rpx;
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
.intro {
  background: #eef4ea;
  border-radius: 24rpx;
  padding: 26rpx 24rpx;
  border: 1rpx solid #dde8d6;
}
.intro-eyebrow {
  display: block;
  font-size: 20rpx;
  color: #6b8a61;
  font-weight: 700;
}
.intro-title {
  display: block;
  font-size: 34rpx;
  font-weight: 800;
  color: #33422e;
  margin: 10rpx 0 8rpx;
}
.intro-desc {
  display: block;
  font-size: 21rpx;
  color: #718a68;
  line-height: 1.65;
}
.field-label {
  display: block;
  font-size: 22rpx;
  color: #a08a77;
  margin: 26rpx 4rpx 12rpx;
}
.topic-row {
  display: flex;
  gap: 14rpx;
}
.topic-input {
  flex: 1;
  background: #fff;
  border: 1rpx solid #f0dfc9;
  border-radius: 16rpx;
  height: 92rpx;
  padding: 0 22rpx;
  font-size: 27rpx;
  color: #2f2119;
}
.voice-btn {
  width: 150rpx;
  height: 92rpx;
  border-radius: 16rpx;
  border: 1rpx solid #e6cdb4;
  background: #fff8f0;
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 8rpx;
}
.voice-btn.active {
  background: #b4582a;
  border-color: #b4582a;
}
.voice-btn.busy {
  opacity: 0.6;
}
.voice-icon {
  font-size: 22rpx;
  color: #b4582a;
}
.voice-btn.active .voice-icon,
.voice-btn.active .voice-text {
  color: #fff5ec;
}
.voice-text {
  font-size: 23rpx;
  color: #a4653c;
  font-weight: 700;
}
.board-scroll {
  width: 100%;
  white-space: nowrap;
}
.board-chips {
  display: inline-flex;
  gap: 12rpx;
  padding: 2rpx 0 6rpx;
}
.board-chip {
  padding: 14rpx 24rpx;
  background: #fff;
  border: 1rpx solid #f0dfc9;
  border-radius: 40rpx;
  font-size: 23rpx;
  color: #8a6f58;
  white-space: nowrap;
}
.board-chip.active {
  background: #b4582a;
  border-color: #b4582a;
  color: #fff5ec;
  font-weight: 700;
}
.duration-row {
  display: flex;
  background: #f4e7d8;
  border-radius: 16rpx;
  padding: 6rpx;
}
.duration-item {
  flex: 1;
  text-align: center;
  font-size: 24rpx;
  color: #8a6f58;
  padding: 16rpx 0;
  border-radius: 12rpx;
  font-weight: 600;
}
.duration-item.active {
  background: #fff;
  color: #2f2119;
  font-weight: 800;
  box-shadow: 0 4rpx 12rpx rgba(150, 100, 60, 0.12);
}
.generate-btn {
  margin-top: 26rpx;
  background: linear-gradient(135deg, #b25b2e, #96471f);
  color: #fff8f0;
  border-radius: 18rpx;
  font-size: 29rpx;
  font-weight: 800;
  padding: 26rpx 0;
  border: 0;
  box-shadow: 0 10rpx 24rpx rgba(150, 71, 31, 0.26);
}
.generate-btn::after {
  border: 0;
}
.result-card {
  margin-top: 26rpx;
  background: #fff;
  border-radius: 28rpx;
  padding: 28rpx 26rpx 30rpx;
  border: 1rpx solid #f2e4d4;
  box-shadow: 0 10rpx 30rpx rgba(150, 100, 60, 0.06);
}
.result-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
}
.result-tag {
  font-size: 20rpx;
  color: #a08a77;
  font-weight: 600;
}
.result-title {
  display: block;
  font-size: 34rpx;
  font-weight: 800;
  color: #2b1f16;
  line-height: 1.5;
  margin: 16rpx 0 6rpx;
}
.block {
  margin-top: 24rpx;
  padding-top: 22rpx;
  border-top: 1rpx solid #f7ede2;
}
.block-title {
  display: block;
  font-size: 21rpx;
  font-weight: 700;
  color: #b4582a;
  margin-bottom: 14rpx;
}
.outline-line {
  display: flex;
  gap: 10rpx;
  margin-bottom: 10rpx;
}
.outline-index {
  font-size: 23rpx;
  color: #c08a62;
  font-weight: 700;
}
.outline-text {
  flex: 1;
  font-size: 24rpx;
  color: #4a382a;
  line-height: 1.65;
}
.phrase-line {
  font-size: 23rpx;
  color: #5d7a56;
  background: #f3f7f0;
  border-radius: 10rpx;
  padding: 12rpx 16rpx;
  margin-bottom: 10rpx;
}
.hint-box {
  margin-top: 22rpx;
  background: #fbf3ea;
  border-radius: 18rpx;
  padding: 20rpx;
}
.hint-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
}
.hint-title {
  font-size: 21rpx;
  font-weight: 700;
  color: #a8825f;
}
.hint-toggle {
  font-size: 20rpx;
  color: #b7a08a;
}
.hint-text {
  display: block;
  font-size: 23rpx;
  color: #5c4b3d;
  line-height: 1.8;
  margin-top: 14rpx;
}
.bottom-bar {
  position: fixed;
  left: 0;
  right: 0;
  bottom: 0;
  padding: 20rpx 28rpx calc(20rpx + env(safe-area-inset-bottom));
  background: linear-gradient(to top, #fdf8f2 70%, rgba(253, 248, 242, 0));
}
.start-btn {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 12rpx;
  background: linear-gradient(135deg, #c06432, #a34d24);
  color: #fff8f0;
  border-radius: 20rpx;
  font-size: 30rpx;
  font-weight: 800;
  padding: 30rpx 0;
  border: 0;
  box-shadow: 0 12rpx 28rpx rgba(163, 77, 36, 0.3);
}
.start-btn::after {
  border: 0;
}
.start-icon {
  font-size: 26rpx;
}
.bottom-space {
  height: 20rpx;
}
</style>
