<script setup lang="ts">
import { ref } from 'vue'
import { onLoad } from '@dcloudio/uni-app'
import { goBackOrHome } from '../../services/nav'
import {
  practiceApi,
  type Board,
  type MaterialBrief,
  type MaterialDetail,
} from '../../services/practice-api'

type Step = 'board' | 'list' | 'detail'

const step = ref<Step>('board')
const boards = ref<Board[]>([])
const materials = ref<MaterialBrief[]>([])
const detail = ref<MaterialDetail | null>(null)
const activeBoard = ref<Board | null>(null)
const durationMin = ref(1)
const loading = ref(false)
const speaking = ref(false)

const durations = [1, 3, 5]

const loadBoards = async () => {
  loading.value = true
  try {
    const data = await practiceApi.boards()
    boards.value = data.boards
  } catch (error) {
    uni.showToast({ title: (error as Error).message, icon: 'none' })
  } finally {
    loading.value = false
  }
}

const openBoard = async (board: Board) => {
  activeBoard.value = board
  step.value = 'list'
  loading.value = true
  try {
    const data = await practiceApi.materials(board.key)
    materials.value = data.items
  } catch (error) {
    uni.showToast({ title: (error as Error).message, icon: 'none' })
  } finally {
    loading.value = false
  }
}

const openMaterial = async (item: MaterialBrief) => {
  loading.value = true
  try {
    detail.value = await practiceApi.material(item.id)
    step.value = 'detail'
  } catch (error) {
    uni.showToast({ title: (error as Error).message, icon: 'none' })
  } finally {
    loading.value = false
  }
}

const back = () => {
  stopSpeak()
  if (step.value === 'detail') {
    step.value = 'list'
    return
  }
  if (step.value === 'list') {
    step.value = 'board'
    return
  }
  goBackOrHome()
}

/** 用浏览器语音合成示范朗读（H5 可用；小程序端自动隐藏） */
const stopSpeak = () => {
  speaking.value = false
  try {
    ;(window as any).speechSynthesis?.cancel()
  } catch {
    /* 忽略 */
  }
}

const toggleSpeak = () => {
  if (!detail.value) return
  const synth = (window as any).speechSynthesis
  if (!synth) {
    uni.showToast({ title: '当前环境不支持语音示范', icon: 'none' })
    return
  }
  if (speaking.value) {
    stopSpeak()
    return
  }
  const utter = new SpeechSynthesisUtterance(detail.value.text)
  utter.lang = 'zh-CN'
  utter.rate = 0.95
  utter.onend = () => (speaking.value = false)
  utter.onerror = () => (speaking.value = false)
  speaking.value = true
  synth.speak(utter)
}

const startTraining = () => {
  if (!detail.value) return
  stopSpeak()
  uni.setStorageSync('yanlianPracticeTask', {
    practice_type: 'reading',
    material_id: detail.value.id,
    title: detail.value.title,
    prompt: detail.value.title,
    reference: detail.value.text,
    board: detail.value.board,
    duration_target_sec: durationMin.value * 60,
  })
  uni.navigateTo({ url: `/pages/practice-train/practice-train?duration=${durationMin.value * 60}` })
}

onLoad(() => {
  loadBoards()
})
</script>

<template>
  <view class="page">

    <!-- 第一步：选板块 -->
    <view v-if="step === 'board'" class="panel">
      <text class="panel-lead">选择朗读素材的板块</text>
      <view class="tile-list">
        <view v-for="board in boards" :key="board.key" class="tile" @click="openBoard(board)">
          <view class="tile-body">
            <text class="tile-name">{{ board.name }}</text>
            <text class="tile-desc">{{ board.desc }} · {{ board.count }} 篇</text>
          </view>
          <text class="tile-arrow">›</text>
        </view>
      </view>
    </view>

    <!-- 第二步：选素材 -->
    <view v-if="step === 'list'" class="panel">
      <text class="panel-lead">{{ activeBoard?.name }} · {{ materials.length }} 篇素材</text>
      <view class="tile-list">
        <view v-for="item in materials" :key="item.id" class="tile" @click="openMaterial(item)">
          <view class="tile-body">
            <text class="tile-name">{{ item.title }}</text>
            <text class="tile-desc">{{ item.scenario }} · {{ item.word_count }} 字</text>
          </view>
          <text class="tile-arrow">›</text>
        </view>
      </view>
    </view>

    <!-- 第三步：详情 -->
    <view v-if="step === 'detail' && detail" class="detail">
      <view class="chips">
        <text class="chip chip-main">精选朗读</text>
        <text class="chip">标准答案</text>
        <text class="chip">{{ Math.ceil((detail.text.length || detail.word_count) / 230 * 60) }}秒原文</text>
      </view>

      <text class="field-label">训练时长</text>
      <view class="duration-row">
        <view
          v-for="minute in durations"
          :key="minute"
          class="duration-item"
          :class="{ active: durationMin === minute }"
          @click="durationMin = minute"
        >
          {{ minute }} 分钟
        </view>
      </view>

      <view class="card">
        <view class="card-head">
          <text class="card-tag">题目</text>
          <text class="card-scene">{{ detail.scenario }}</text>
        </view>
        <text class="card-title">{{ detail.title }}</text>

        <view class="answer-box">
          <view class="answer-head">
            <text class="answer-label">答案</text>
            <view class="play-btn" :class="{ playing: speaking }" @click="toggleSpeak">
              <text class="play-icon">{{ speaking ? '❚❚' : '▶' }}</text>
            </view>
          </view>
          <text class="answer-text">{{ detail.text }}</text>
        </view>

        <view class="tips">
          <text class="tips-title">朗读要点</text>
          <view v-for="(tip, index) in detail.tips" :key="index" class="tip-line">
            <text class="tip-index">{{ index + 1 }}</text>
            <text class="tip-text">{{ tip }}</text>
          </view>
        </view>
      </view>
    </view>

    <view v-if="step === 'detail'" class="bottom-bar">
      <button class="start-btn" @click="startTraining">
        <text class="start-icon">◉</text>
        <text>开始训练</text>
      </button>
    </view>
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
  padding: 18rpx 4rpx 24rpx;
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
.panel-lead {
  display: block;
  font-size: 24rpx;
  color: #a08a77;
  margin: 6rpx 4rpx 20rpx;
}
.tile-list {
  background: #fff;
  border-radius: 26rpx;
  overflow: hidden;
  border: 1rpx solid #f2e4d4;
}
.tile {
  display: flex;
  align-items: center;
  padding: 28rpx 26rpx;
  border-bottom: 1rpx solid #f7ede2;
}
.tile:last-child {
  border-bottom: 0;
}
.tile-body {
  flex: 1;
}
.tile-name {
  display: block;
  font-size: 29rpx;
  font-weight: 700;
  color: #35271d;
}
.tile-desc {
  display: block;
  font-size: 21rpx;
  color: #a08a77;
  margin-top: 7rpx;
}
.tile-arrow {
  font-size: 38rpx;
  color: #d3c0ac;
}
.chips {
  display: flex;
  gap: 12rpx;
  flex-wrap: wrap;
  margin: 4rpx 0 22rpx;
}
.chip {
  font-size: 20rpx;
  color: #8a6f58;
  background: #f6ebdf;
  border-radius: 10rpx;
  padding: 8rpx 14rpx;
}
.chip-main {
  background: #b4582a;
  color: #fff5ec;
  font-weight: 700;
}
.field-label {
  display: block;
  font-size: 22rpx;
  color: #a08a77;
  margin: 0 4rpx 12rpx;
}
.duration-row {
  display: flex;
  background: #f4e7d8;
  border-radius: 16rpx;
  padding: 6rpx;
  margin-bottom: 24rpx;
}
.duration-item {
  flex: 1;
  text-align: center;
  font-size: 25rpx;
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
.card {
  background: #fff;
  border-radius: 28rpx;
  padding: 28rpx 26rpx 30rpx;
  border: 1rpx solid #f2e4d4;
  box-shadow: 0 10rpx 30rpx rgba(150, 100, 60, 0.06);
}
.card-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
}
.card-tag {
  font-size: 20rpx;
  color: #a08a77;
  font-weight: 600;
}
.card-scene {
  font-size: 20rpx;
  color: #b7a08a;
}
.card-title {
  display: block;
  font-size: 38rpx;
  font-weight: 800;
  color: #2b1f16;
  line-height: 1.45;
  margin: 16rpx 0 22rpx;
}
.answer-box {
  background: #fbf3ea;
  border-radius: 20rpx;
  padding: 22rpx 20rpx 24rpx;
  position: relative;
}
.answer-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 12rpx;
}
.answer-label {
  font-size: 20rpx;
  color: #a8825f;
  font-weight: 700;
}
.play-btn {
  width: 54rpx;
  height: 54rpx;
  border-radius: 50%;
  background: #b4582a;
  display: flex;
  align-items: center;
  justify-content: center;
  box-shadow: 0 6rpx 16rpx rgba(180, 88, 42, 0.28);
}
.play-btn.playing {
  background: #8a4420;
}
.play-icon {
  color: #fff5ec;
  font-size: 22rpx;
}
.answer-text {
  display: block;
  font-size: 26rpx;
  line-height: 1.9;
  color: #4a382a;
}
.tips {
  margin-top: 24rpx;
  background: #f4f7f2;
  border-radius: 18rpx;
  padding: 20rpx 20rpx 8rpx;
}
.tips-title {
  display: block;
  font-size: 21rpx;
  font-weight: 700;
  color: #5d7a56;
  margin-bottom: 12rpx;
}
.tip-line {
  display: flex;
  gap: 12rpx;
  margin-bottom: 12rpx;
}
.tip-index {
  width: 28rpx;
  height: 28rpx;
  border-radius: 50%;
  background: #dbe8d7;
  color: #5d7a56;
  font-size: 18rpx;
  text-align: center;
  line-height: 28rpx;
  font-weight: 700;
  flex-shrink: 0;
  margin-top: 4rpx;
}
.tip-text {
  flex: 1;
  font-size: 22rpx;
  color: #6f7a6c;
  line-height: 1.65;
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
</style>
