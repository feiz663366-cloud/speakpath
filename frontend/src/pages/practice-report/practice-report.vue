<script setup lang="ts">
import { computed, ref } from 'vue'
import { onLoad, onUnload } from '@dcloudio/uni-app'
import { audioUrl as buildAudioUrl, practiceApi, type PracticeReport } from '../../services/practice-api'
import { resolvePlayableAudio } from '../../services/audio-play'
import { handleActivationError } from '../../services/http'

const report = ref<PracticeReport | null>(null)
const createdAt = ref('')
const loading = ref(true)
const playing = ref(false)
const position = ref(0)
const audioDuration = ref(0)
let audio: UniApp.InnerAudioContext | null = null

const typeLabel = computed(() => (report.value?.practice_type === 'reading' ? '朗读训练' : '自由表达'))
const ringStyle = computed(() => {
  const score = report.value?.total_score ?? 0
  return { background: `conic-gradient(#b4582a ${score * 3.6}deg, #f0e2d2 0deg)` }
})
const audioUrl = computed(() => buildAudioUrl(report.value?.audio_url))

const fmt = (seconds: number) => {
  const total = Math.max(0, Math.floor(seconds))
  return `${String(Math.floor(total / 60)).padStart(2, '0')}:${String(total % 60).padStart(2, '0')}`
}
const positionText = computed(() => fmt(position.value))
const durationText = computed(() => fmt(audioDuration.value || report.value?.metrics.duration_sec || 0))
const progressWidth = computed(() => {
  const total = audioDuration.value || report.value?.metrics.duration_sec || 0
  if (!total) return 0
  return Math.min(100, (position.value / total) * 100)
})

const barColor = (score: number) => {
  if (score >= 90) return 'linear-gradient(90deg,#7ba86a,#5c8e4c)'
  if (score >= 80) return 'linear-gradient(90deg,#d09a52,#b8802f)'
  return 'linear-gradient(90deg,#d08060,#b4582a)'
}

const setupAudio = async () => {
  if (!audioUrl.value) return
  // 小程序端先下到本地临时文件再播，避免媒体通道的域名校验差异
  const playable = await resolvePlayableAudio(audioUrl.value)
  audio = uni.createInnerAudioContext()
  audio.src = playable
  audio.onCanplay(() => {
    audioDuration.value = audio?.duration || 0
  })
  audio.onTimeUpdate(() => {
    position.value = audio?.currentTime || 0
  })
  audio.onEnded(() => {
    playing.value = false
    position.value = 0
  })
  audio.onError(() => {
    playing.value = false
    uni.showToast({ title: '录音播放失败', icon: 'none' })
  })
}

const togglePlay = () => {
  if (!audio) return
  if (playing.value) {
    audio.pause()
    playing.value = false
    return
  }
  audio.play()
  playing.value = true
}

const load = async (recordId?: string) => {
  loading.value = true
  try {
    if (recordId) {
      const data = await practiceApi.record(recordId)
      report.value = data.report
      createdAt.value = data.created_at
    } else {
      const stored = uni.getStorageSync('yanlianPracticeReport') as PracticeReport
      if (stored) {
        report.value = stored
        const now = new Date()
        createdAt.value = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}-${String(now.getDate()).padStart(2, '0')} ${String(now.getHours()).padStart(2, '0')}:${String(now.getMinutes()).padStart(2, '0')}`
      }
    }
    if (report.value) setupAudio()
  } catch (error) {
    if (handleActivationError(error)) return
    uni.showToast({ title: (error as Error).message, icon: 'none' })
  } finally {
    loading.value = false
  }
}

const retry = () => {
  uni.redirectTo({ url: '/pages/practice-train/practice-train' })
}

const nextOne = () => {
  const task = uni.getStorageSync('yanlianPracticeTask') as any
  // 旧的 practice-read / practice-free 已下线（朗读由 /pages/reading 承接，
  // 自由表达并入雅思训练页），这里必须指向仍然注册的路由，否则点了没反应。
  if (task?.practice_type === 'reading') {
    uni.redirectTo({ url: '/pages/reading/reading' })
    return
  }
  uni.redirectTo({ url: '/pages/exam/exam?mode=drill_p2' })
}

onLoad((options: any) => load(options?.record_id))
onUnload(() => {
  audio?.destroy()
  audio = null
})
</script>

<template>
  <view class="page">

    <view v-if="report" class="content">
      <!-- 总分 -->
      <view class="score-card">
        <view class="score-ring" :style="ringStyle">
          <view class="score-inner">
            <text class="score-value">{{ report.total_score }}</text>
            <text class="score-label">总分</text>
          </view>
        </view>
        <text class="score-caption">{{ typeLabel }} · 报告已生成</text>
        <text class="score-time">{{ createdAt }}</text>
      </view>

      <text v-if="report.overall_comment" class="overall">{{ report.overall_comment }}</text>

      <!-- 录音 -->
      <view v-if="audioUrl" class="card">
        <text class="card-label">我的录音</text>
        <view class="player">
          <view class="play-btn" :class="{ playing }" @click="togglePlay">
            <text class="play-icon">{{ playing ? '❚❚' : '▶' }}</text>
          </view>
          <view class="player-body">
            <view class="player-track">
              <view class="player-fill" :style="{ width: progressWidth + '%' }" />
            </view>
            <view class="player-meta">
              <text class="player-time">{{ positionText }} / {{ durationText }}</text>
            </view>
          </view>
        </view>
      </view>

      <!-- 我的回答 -->
      <view class="card">
        <text class="card-label">我的回答</text>
        <text class="transcript">{{ report.transcript }}</text>
        <view class="metric-row">
          <text class="metric">语速 {{ report.metrics.speech_rate }} 字/分</text>
          <text class="metric">长停顿 {{ report.metrics.long_pause_count }} 次</text>
          <text class="metric">共 {{ report.metrics.char_count }} 字</text>
        </view>
      </view>

      <!-- 维度 -->
      <view class="card">
        <text class="card-label">各项得分</text>
        <view v-for="dim in report.dimensions" :key="dim.name" class="dim">
          <view class="dim-head">
            <text class="dim-name">{{ dim.name }}</text>
            <text class="dim-score">{{ dim.score }}</text>
          </view>
          <view class="dim-track">
            <view class="dim-fill" :style="{ width: dim.score + '%', background: barColor(dim.score) }" />
          </view>
          <text v-if="dim.comment" class="dim-comment">{{ dim.comment }}</text>
        </view>
      </view>

      <!-- 亮点 -->
      <view v-if="report.highlights?.length" class="card">
        <text class="card-label">做得好的地方</text>
        <view v-for="(item, index) in report.highlights" :key="index" class="bullet">
          <text class="bullet-dot good">✓</text>
          <text class="bullet-text">{{ item }}</text>
        </view>
      </view>

      <!-- 改进建议 -->
      <view v-if="report.improvements?.length" class="card">
        <text class="card-label">改进建议</text>
        <view v-for="(item, index) in report.improvements" :key="index" class="bullet">
          <text class="bullet-dot">{{ index + 1 }}</text>
          <text class="bullet-text">{{ item }}</text>
        </view>
      </view>

      <!-- 疑似偏差（朗读） -->
      <view v-if="report.missed?.length" class="card">
        <text class="card-label">疑似偏差</text>
        <view v-for="(item, index) in report.missed" :key="index" class="bullet">
          <text class="bullet-dot warn">!</text>
          <text class="bullet-text">{{ item }}</text>
        </view>
        <text class="footnote">识别结果可能有误差，以上仅供参考，建议回听录音确认。</text>
      </view>

      <!-- 原句改写（自由表达） -->
      <view v-if="report.suggestions?.length" class="card">
        <text class="card-label">原句改写</text>
        <view v-for="(item, index) in report.suggestions" :key="index" class="suggest">
          <text class="suggest-origin">「{{ item.original }}」</text>
          <text class="suggest-arrow">↓ 改为</text>
          <text class="suggest-new">{{ item.revised }}</text>
          <text v-if="item.reason" class="suggest-reason">{{ item.reason }}</text>
        </view>
      </view>

      <!-- 示范 -->
      <view v-if="report.sample_answer" class="card">
        <text class="card-label">示范表达</text>
        <text class="sample">{{ report.sample_answer }}</text>
      </view>

      <view v-if="report.retry_task" class="retry-box">
        <text class="retry-label">下一次练习</text>
        <text class="retry-text">{{ report.retry_task }}</text>
      </view>

      <view class="bottom-space" />
    </view>

    <view v-else-if="!loading" class="empty">
      <text class="empty-text">没有找到报告</text>
      <view class="empty-btn" @click="nextOne">去练习</view>
    </view>

    <view v-if="report" class="bottom-bar">
      <view class="ghost-btn" @click="retry">再次练习</view>
      <view class="primary-btn" @click="nextOne">换一题</view>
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
.content {
  padding-top: 6rpx;
}
.score-card {
  background: linear-gradient(150deg, #fff6ec, #f9ecdc);
  border-radius: 28rpx;
  border: 1rpx solid #f0dfc9;
  padding: 34rpx 26rpx 28rpx;
  display: flex;
  flex-direction: column;
  align-items: center;
}
.score-ring {
  width: 236rpx;
  height: 236rpx;
  border-radius: 50%;
  display: flex;
  align-items: center;
  justify-content: center;
  box-shadow: 0 10rpx 30rpx rgba(180, 88, 42, 0.12);
}
.score-inner {
  width: 186rpx;
  height: 186rpx;
  border-radius: 50%;
  background: #fffaf4;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
}
.score-value {
  font-size: 76rpx;
  font-weight: 800;
  color: #2f2119;
  line-height: 1;
}
.score-label {
  font-size: 20rpx;
  color: #a08a77;
  margin-top: 8rpx;
}
.score-caption {
  font-size: 23rpx;
  color: #8a7361;
  margin-top: 22rpx;
  font-weight: 700;
}
.score-time {
  font-size: 20rpx;
  color: #b7a08a;
  margin-top: 8rpx;
}
.overall {
  display: block;
  font-size: 24rpx;
  color: #6b5748;
  line-height: 1.75;
  background: #fff;
  border: 1rpx solid #f2e4d4;
  border-radius: 18rpx;
  padding: 20rpx 22rpx;
  margin-top: 20rpx;
}
.card {
  background: #fff;
  border-radius: 24rpx;
  border: 1rpx solid #f2e4d4;
  padding: 24rpx 24rpx 26rpx;
  margin-top: 20rpx;
}
.card-label {
  display: block;
  font-size: 21rpx;
  color: #b09a86;
  font-weight: 700;
  margin-bottom: 16rpx;
}
.player {
  display: flex;
  align-items: center;
  gap: 18rpx;
}
.play-btn {
  width: 84rpx;
  height: 84rpx;
  border-radius: 50%;
  background: #b4582a;
  display: flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
  box-shadow: 0 8rpx 20rpx rgba(180, 88, 42, 0.24);
}
.play-btn.playing {
  background: #8a4420;
}
.play-icon {
  color: #fff5ec;
  font-size: 28rpx;
}
.player-body {
  flex: 1;
}
.player-track {
  height: 8rpx;
  background: #f2e6d8;
  border-radius: 8rpx;
  overflow: hidden;
}
.player-fill {
  height: 100%;
  background: linear-gradient(90deg, #d08a52, #b4582a);
  border-radius: 8rpx;
  transition: width 0.2s linear;
}
.player-meta {
  display: flex;
  justify-content: flex-end;
  margin-top: 10rpx;
}
.player-time {
  font-size: 20rpx;
  color: #b09a86;
  font-variant-numeric: tabular-nums;
}
.transcript {
  display: block;
  font-size: 25rpx;
  color: #4a382a;
  line-height: 1.85;
}
.metric-row {
  display: flex;
  gap: 10rpx;
  flex-wrap: wrap;
  margin-top: 18rpx;
}
.metric {
  font-size: 19rpx;
  color: #8a7361;
  background: #fbf3ea;
  border-radius: 8rpx;
  padding: 7rpx 12rpx;
}
.dim {
  margin-bottom: 20rpx;
}
.dim:last-child {
  margin-bottom: 0;
}
.dim-head {
  display: flex;
  justify-content: space-between;
  align-items: baseline;
}
.dim-name {
  font-size: 23rpx;
  color: #4a382a;
  font-weight: 600;
}
.dim-score {
  font-size: 25rpx;
  color: #b4582a;
  font-weight: 800;
}
.dim-track {
  height: 12rpx;
  background: #f4e9dc;
  border-radius: 8rpx;
  margin-top: 10rpx;
  overflow: hidden;
}
.dim-fill {
  height: 100%;
  border-radius: 8rpx;
}
.dim-comment {
  display: block;
  font-size: 21rpx;
  color: #9a8574;
  line-height: 1.6;
  margin-top: 10rpx;
}
.bullet {
  display: flex;
  gap: 12rpx;
  margin-bottom: 14rpx;
}
.bullet-dot {
  width: 32rpx;
  height: 32rpx;
  border-radius: 50%;
  background: #f4e7d8;
  color: #a4653c;
  font-size: 18rpx;
  font-weight: 700;
  text-align: center;
  line-height: 32rpx;
  flex-shrink: 0;
  margin-top: 2rpx;
}
.bullet-dot.good {
  background: #e6f1e4;
  color: #4e7a4a;
}
.bullet-dot.warn {
  background: #fbe9d8;
  color: #b4582a;
}
.bullet-text {
  flex: 1;
  font-size: 23rpx;
  color: #4a382a;
  line-height: 1.7;
}
.footnote {
  display: block;
  font-size: 19rpx;
  color: #b7a08a;
  line-height: 1.6;
  margin-top: 6rpx;
}
.suggest {
  background: #fbf6f0;
  border-radius: 16rpx;
  padding: 16rpx 18rpx;
  margin-bottom: 14rpx;
}
.suggest:last-child {
  margin-bottom: 0;
}
.suggest-origin {
  display: block;
  font-size: 22rpx;
  color: #9a8574;
  line-height: 1.6;
}
.suggest-arrow {
  display: block;
  font-size: 18rpx;
  color: #c08a62;
  margin: 6rpx 0;
}
.suggest-new {
  display: block;
  font-size: 23rpx;
  color: #2f2119;
  font-weight: 600;
  line-height: 1.65;
}
.suggest-reason {
  display: block;
  font-size: 19rpx;
  color: #a08a77;
  margin-top: 8rpx;
}
.sample {
  display: block;
  font-size: 24rpx;
  color: #4a382a;
  line-height: 1.9;
}
.retry-box {
  margin-top: 20rpx;
  background: #f3f7f0;
  border: 1rpx solid #dde8d6;
  border-radius: 20rpx;
  padding: 22rpx;
}
.retry-label {
  display: block;
  font-size: 20rpx;
  color: #6b8a61;
  font-weight: 700;
}
.retry-text {
  display: block;
  font-size: 23rpx;
  color: #3f5239;
  line-height: 1.7;
  margin-top: 10rpx;
}
.bottom-bar {
  position: fixed;
  left: 0;
  right: 0;
  bottom: 0;
  display: flex;
  gap: 16rpx;
  padding: 20rpx 28rpx calc(20rpx + env(safe-area-inset-bottom));
  background: linear-gradient(to top, #fdf8f2 70%, rgba(253, 248, 242, 0));
}
.ghost-btn {
  width: 240rpx;
  text-align: center;
  padding: 26rpx 0;
  border-radius: 18rpx;
  border: 1rpx solid #e6cdb4;
  background: #fff8f0;
  color: #8a6f58;
  font-size: 26rpx;
  font-weight: 700;
}
.primary-btn {
  flex: 1;
  text-align: center;
  padding: 26rpx 0;
  border-radius: 18rpx;
  background: linear-gradient(135deg, #c06432, #a34d24);
  color: #fff8f0;
  font-size: 27rpx;
  font-weight: 800;
  box-shadow: 0 10rpx 24rpx rgba(163, 77, 36, 0.26);
}
.bottom-space {
  height: 30rpx;
}
.empty {
  padding: 160rpx 0;
  display: flex;
  flex-direction: column;
  align-items: center;
}
.empty-text {
  font-size: 25rpx;
  color: #a08a77;
}
.empty-btn {
  margin-top: 24rpx;
  padding: 20rpx 44rpx;
  background: #b4582a;
  color: #fff5ec;
  border-radius: 16rpx;
  font-size: 25rpx;
  font-weight: 700;
}
</style>
