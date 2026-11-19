<script setup lang="ts">
import { onShow } from '@dcloudio/uni-app'
import { ref } from 'vue'
import { practiceApi, type Board, type GrowthStats } from '../../services/practice-api'
import { activationApi } from '../../services/activation-api'

const freeBoards = ref<Board[]>([])
const stats = ref<GrowthStats | null>(null)
const loading = ref(true)
/** 未激活时给一条提示，避免用户点进训练才被拦。默认 true，避免首屏闪一下提示条 */
const activated = ref(true)

const goRead = () => uni.navigateTo({ url: '/pages/practice-read/practice-read' })
const goFree = (board?: string) =>
  uni.navigateTo({ url: `/pages/practice-free/practice-free${board ? `?board=${board}` : ''}` })
const goHistory = (tab = 'history') => uni.navigateTo({ url: `/pages/practice-history/practice-history?tab=${tab}` })
const goActivate = () => uni.navigateTo({ url: '/pages/activate/activate' })

const load = async () => {
  try {
    const [boardData, statData, me] = await Promise.all([
      practiceApi.boards(),
      practiceApi.stats().catch(() => null),
      activationApi.me().catch(() => null),
    ])
    freeBoards.value = boardData.free_boards
    stats.value = statData
    if (me) activated.value = me.activated
  } catch (error) {
    uni.showToast({ title: (error as Error).message, icon: 'none' })
  } finally {
    loading.value = false
  }
}

onShow(load)
</script>

<template>
  <view class="page">
    <view class="hero">
      <text class="hero-eyebrow">中文表达训练</text>
      <text class="hero-title">今天想练点什么？</text>
      <text class="hero-sub">一次 1 分钟，练的是敢开口、说得清</text>
      <view v-if="stats && stats.total_count > 0" class="hero-stats">
        <view class="hero-stat">
          <text class="stat-value">{{ stats.total_count }}</text>
          <text class="stat-label">已练习</text>
        </view>
        <view class="stat-divider" />
        <view class="hero-stat">
          <text class="stat-value">{{ stats.avg_score }}</text>
          <text class="stat-label">平均分</text>
        </view>
        <view class="stat-divider" />
        <view class="hero-stat">
          <text class="stat-value">{{ Math.round(stats.total_duration_sec / 60) }}</text>
          <text class="stat-label">累计分钟</text>
        </view>
      </view>
    </view>

    <view v-if="!activated" class="gate-tip" @click="goActivate">
      <view class="gate-copy">
        <text class="gate-title">当前未激活</text>
        <text class="gate-sub">输入激活码后即可开始全部训练</text>
      </view>
      <text class="gate-arrow">›</text>
    </view>

    <view class="mode-row">
      <view class="mode-card" @click="goRead">
        <view class="mode-icon icon-read">读</view>
        <text class="mode-title">精选朗读</text>
        <text class="mode-desc">对照标准文本，练字准、语速与停顿</text>
        <view class="mode-tag">有参考原文</view>
      </view>
      <view class="mode-card" @click="goFree()">
        <view class="mode-icon icon-free">说</view>
        <text class="mode-title">自由表达</text>
        <text class="mode-desc">说个话题，AI 出题并给表达思路</text>
        <view class="mode-tag tag-green">AI 生成题目</view>
      </view>
    </view>

    <view class="section-head">
      <text class="section-title">选择训练板块</text>
      <text class="section-hint">共 {{ freeBoards.length }} 个方向</text>
    </view>

    <view class="board-list">
      <view v-for="board in freeBoards" :key="board.key" class="board-item" @click="goFree(board.key)">
        <view class="board-copy">
          <text class="board-name">{{ board.name }}</text>
          <text class="board-desc">{{ board.hint || board.desc }}</text>
        </view>
        <text class="board-arrow">›</text>
      </view>
      <view v-if="loading && !freeBoards.length" class="board-empty">正在加载板块…</view>
    </view>

    <view class="footer-links">
      <view class="footer-link" @click="goHistory('history')">历史记录</view>
      <view class="footer-link" @click="goHistory('growth')">成长记录</view>
    </view>
  </view>
</template>

<style scoped>
.page {
  min-height: 100vh;
  background: #fdf8f2;
  padding: 32rpx 30rpx 60rpx;
  box-sizing: border-box;
}
.hero {
  background: linear-gradient(140deg, #fff6ec, #f7e7d6);
  border-radius: 30rpx;
  padding: 36rpx 32rpx 30rpx;
  border: 1rpx solid #f0dfc9;
}
.hero-eyebrow {
  display: block;
  font-size: 21rpx;
  letter-spacing: 2rpx;
  color: #a8764f;
  font-weight: 700;
}
.hero-title {
  display: block;
  font-size: 46rpx;
  font-weight: 800;
  color: #2f2119;
  margin: 14rpx 0 10rpx;
}
.hero-sub {
  display: block;
  font-size: 23rpx;
  color: #97785f;
  line-height: 1.6;
}
.hero-stats {
  display: flex;
  align-items: center;
  margin-top: 26rpx;
  padding-top: 24rpx;
  border-top: 1rpx solid #ecd8c2;
}
.hero-stat {
  flex: 1;
  display: flex;
  flex-direction: column;
  align-items: center;
}
.stat-value {
  font-size: 38rpx;
  font-weight: 800;
  color: #a4552a;
  line-height: 1.1;
}
.stat-label {
  font-size: 20rpx;
  color: #a68d78;
  margin-top: 6rpx;
}
.stat-divider {
  width: 1rpx;
  height: 46rpx;
  background: #ecd8c2;
}
.gate-tip {
  display: flex;
  align-items: center;
  justify-content: space-between;
  background: #fff4e8;
  border: 1rpx solid #f2ddc2;
  border-radius: 20rpx;
  padding: 22rpx 26rpx;
  margin-top: 20rpx;
}
.gate-copy {
  display: flex;
  flex-direction: column;
  gap: 6rpx;
}
.gate-title {
  font-size: 25rpx;
  font-weight: 800;
  color: #a8764f;
}
.gate-sub {
  font-size: 21rpx;
  color: #b08f70;
}
.gate-arrow {
  font-size: 34rpx;
  color: #d3b394;
}

.mode-row {
  display: flex;
  gap: 20rpx;
  margin-top: 24rpx;
}
.mode-card {
  flex: 1;
  background: #fff;
  border-radius: 26rpx;
  padding: 26rpx 22rpx;
  border: 1rpx solid #f2e4d4;
  box-shadow: 0 8rpx 24rpx rgba(150, 100, 60, 0.05);
}
.mode-icon {
  width: 62rpx;
  height: 62rpx;
  border-radius: 18rpx;
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 28rpx;
  font-weight: 800;
}
.icon-read {
  background: #fbe9d8;
  color: #b4582a;
}
.icon-free {
  background: #e6f1e4;
  color: #4e7a4a;
}
.mode-title {
  display: block;
  font-size: 29rpx;
  font-weight: 800;
  color: #2f2119;
  margin-top: 18rpx;
}
.mode-desc {
  display: block;
  font-size: 21rpx;
  color: #9a8574;
  line-height: 1.6;
  margin-top: 8rpx;
  min-height: 68rpx;
}
.mode-tag {
  display: inline-block;
  font-size: 18rpx;
  color: #b4582a;
  background: #fbe9d8;
  border-radius: 8rpx;
  padding: 5rpx 10rpx;
  margin-top: 12rpx;
}
.tag-green {
  color: #4e7a4a;
  background: #e6f1e4;
}
.section-head {
  display: flex;
  justify-content: space-between;
  align-items: baseline;
  margin: 40rpx 4rpx 18rpx;
}
.section-title {
  font-size: 30rpx;
  font-weight: 800;
  color: #2f2119;
}
.section-hint {
  font-size: 21rpx;
  color: #b09a86;
}
.board-list {
  background: #fff;
  border-radius: 26rpx;
  overflow: hidden;
  border: 1rpx solid #f2e4d4;
}
.board-item {
  display: flex;
  align-items: center;
  padding: 26rpx 26rpx;
  border-bottom: 1rpx solid #f7ede2;
}
.board-item:last-child {
  border-bottom: 0;
}
.board-copy {
  flex: 1;
}
.board-name {
  display: block;
  font-size: 28rpx;
  font-weight: 700;
  color: #35271d;
}
.board-desc {
  display: block;
  font-size: 21rpx;
  color: #a08a77;
  margin-top: 7rpx;
}
.board-arrow {
  font-size: 38rpx;
  color: #d3c0ac;
}
.board-empty {
  padding: 40rpx;
  text-align: center;
  font-size: 23rpx;
  color: #b09a86;
}
.footer-links {
  display: flex;
  gap: 20rpx;
  margin-top: 34rpx;
}
.footer-link {
  flex: 1;
  text-align: center;
  padding: 24rpx;
  background: #fff;
  border: 1rpx solid #f2e4d4;
  border-radius: 20rpx;
  font-size: 25rpx;
  font-weight: 700;
  color: #8a6f58;
}
</style>
