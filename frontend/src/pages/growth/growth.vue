<script setup lang="ts">
import { computed, ref } from 'vue'
import { onShow } from '@dcloudio/uni-app'
import { handleActivationError } from '../../services/http'
import { practiceApi, type GrowthStats, type PracticeRecord } from '../../services/practice-api'
import { readingApi, type ReadingRecordBrief, type ReadingStatsOverview } from '../../services/reading-api'

const tab = ref<'reading' | 'free' | 'ai' | 'selected' | 'question'>('reading')
const practiceStats = ref<GrowthStats | null>(null)
const readingStats = ref<ReadingStatsOverview | null>(null)
const records = ref<PracticeRecord[]>([])
const readingRecords = ref<ReadingRecordBrief[]>([])
const loading = ref(false)

const totalCount = computed(() => (practiceStats.value?.total_count || 0) + (readingStats.value?.sessions || 0))
const average = computed(() => {
  const values = [practiceStats.value?.avg_score, readingStats.value?.averages?.total].filter(
    (value): value is number => typeof value === 'number',
  )
  return values.length ? (values.reduce((sum, value) => sum + value, 0) / values.length).toFixed(1) : '0.0'
})
const minutes = computed(() => {
  const practice = practiceStats.value?.total_duration_sec || 0
  const reading = readingRecords.value.reduce((sum, item) => sum + (item.duration_sec || 0), 0)
  return Math.round((practice + reading) / 60)
})
const trend = computed(() => (practiceStats.value?.recent_scores || []).slice(-7))
const trendMax = computed(() => Math.max(100, ...trend.value.map((item) => item.score)))

const load = async () => {
  loading.value = true
  const [pStats, pRecords, rStats, rRecords] = await Promise.all([
    practiceApi.stats('all').catch(() => null),
    practiceApi.records('all').catch((error) => {
      handleActivationError(error)
      return { items: [] as PracticeRecord[] }
    }),
    readingApi.stats().catch(() => null),
    readingApi.records('all').catch(() => ({ items: [] as ReadingRecordBrief[] })),
  ])
  practiceStats.value = pStats
  records.value = pRecords.items || []
  readingStats.value = rStats
  readingRecords.value = rRecords.items || []
  loading.value = false
}

const openPracticeRecord = (item: PracticeRecord) =>
  uni.navigateTo({ url: `/pages/practice-report/practice-report?record_id=${item.id}` })
const startReading = () => uni.navigateTo({ url: '/pages/reading/reading' })

onShow(load)
</script>

<template>
  <view class="page">
    <view class="head"><text class="head__title">成长记录</text></view>

    <view class="tabs">
      <view class="tab" :class="{ active: tab === 'reading' }" @click="tab = 'reading'">朗读复述</view>
      <view class="tab" :class="{ active: tab === 'free' }" @click="tab = 'free'">自由表达</view>
      <view class="tab" :class="{ active: tab === 'ai' }" @click="tab = 'ai'">AI帮练</view>
      <view class="tab" :class="{ active: tab === 'selected' }" @click="tab = 'selected'">精选朗读</view>
      <view class="tab" :class="{ active: tab === 'question' }" @click="tab = 'question'">我的题库</view>
    </view>

    <view class="stats">
      <view class="stat"><text class="stat__num">{{ totalCount }}</text><text class="stat__label">总次数</text></view>
      <view class="stat"><text class="stat__num">{{ average }}</text><text class="stat__label">平均分</text></view>
      <view class="stat"><text class="stat__num">{{ minutes }}min</text><text class="stat__label">累计时长</text></view>
    </view>

    <view class="card">
      <view class="card__head"><text class="card__title">得分趋势</text><text class="card__badge">近7天</text></view>
      <view v-if="trend.length" class="chart">
        <view v-for="(point, index) in trend" :key="index" class="chart__col">
          <text class="chart__value">{{ point.score }}</text>
          <view class="chart__track"><view class="chart__bar" :style="{ height: `${point.score / trendMax * 100}%` }" /></view>
          <text class="chart__date">{{ point.date }}</text>
        </view>
      </view>
      <text v-else class="empty__inline">完成一次训练后，这里会出现你的趋势</text>
    </view>

    <view class="card recent">
      <view class="card__head"><text class="card__title">最近记录</text><text class="card__link" @click="startReading">去朗读 →</text></view>
      <view v-for="item in records.slice(0, 3)" :key="item.id" class="record" @click="openPracticeRecord(item)">
        <view><text class="record__title">{{ item.title }}</text><text class="record__meta">{{ item.created_at.slice(5, 10) }} · 训练报告</text></view>
        <text class="record__score">{{ item.total_score }}分</text>
      </view>
      <view v-for="item in readingRecords.slice(0, 2)" :key="item.id" class="record">
        <view><text class="record__title">{{ item.title }}</text><text class="record__meta">{{ item.created_at.slice(5, 10) }} · 朗读报告</text></view>
        <text class="record__score">{{ item.total }}分</text>
      </view>
      <text v-if="!records.length && !readingRecords.length" class="empty__inline">暂无历史记录</text>
    </view>

    <text v-if="loading" class="loading">正在读取成长数据…</text>
    <app-bottom-nav active="growth" />
  </view>
</template>

<style lang="scss" scoped>
.page { min-height: 100vh; padding: 72rpx 40rpx 160rpx; box-sizing: border-box; background: $paper-100; }
.head { text-align: center; margin-bottom: 56rpx; }
.head__title { font-family: $font-cn; font-size: 44rpx; font-weight: $fw-semibold; color: $ink-900; }
.tabs { display: flex; gap: 4rpx; padding: 6rpx; margin-bottom: 24rpx; overflow: hidden; background: #E9DDCE; border-radius: 24rpx; }
.tab { flex: 1; min-width: 0; padding: 18rpx 4rpx; text-align: center; white-space: nowrap; font-family: $font-cn; font-size: 21rpx; color: $ink-600; border-radius: 18rpx; }
.tab.active { background: $paper-000; color: $ink-900; font-weight: $fw-semibold; box-shadow: 0 4rpx 12rpx rgba(26,24,21,.06); }
.stats { display: flex; gap: 16rpx; margin-bottom: 24rpx; }
.stat { flex: 1; min-width: 0; padding: 34rpx 12rpx; text-align: center; background: $paper-000; border: 1px solid $paper-200; border-radius: 24rpx; }
.stat__num { display: block; font-family: $font-en; font-size: 46rpx; font-weight: $fw-semibold; color: $ink-900; }
.stat__label { display: block; margin-top: 10rpx; font-family: $font-cn; font-size: 23rpx; color: $ink-600; }
.card { margin-bottom: 24rpx; padding: 36rpx 32rpx; background: $paper-000; border: 1px solid $paper-200; border-radius: 28rpx; }
.card__head { display: flex; align-items: center; justify-content: space-between; margin-bottom: 34rpx; }
.card__title { font-family: $font-cn; font-size: 32rpx; font-weight: $fw-semibold; color: $ink-900; }
.card__badge { padding: 10rpx 20rpx; font-family: $font-cn; font-size: 22rpx; color: $accent-600; background: $accent-100; border-radius: 999rpx; }
.card__link { font-family: $font-cn; font-size: 23rpx; color: $ink-600; }
.chart { display: flex; align-items: flex-end; height: 250rpx; gap: 14rpx; padding: 16rpx 0 0; border-top: 1px solid $paper-200; }
.chart__col { flex: 1; height: 100%; display: flex; flex-direction: column; align-items: center; justify-content: flex-end; }
.chart__value { height: 28rpx; font-family: $font-meta; font-size: 18rpx; color: $ink-600; }
.chart__track { width: 22rpx; height: 170rpx; display: flex; align-items: flex-end; background: $paper-200; }
.chart__bar { width: 100%; min-height: 4rpx; background: $ink-900; }
.chart__date { margin-top: 12rpx; font-family: $font-meta; font-size: 18rpx; color: $ink-500; }
.record { display: flex; align-items: center; justify-content: space-between; padding: 24rpx 0; border-top: 1px solid $paper-200; }
.record__title, .record__meta { display: block; font-family: $font-cn; }
.record__title { font-size: 26rpx; color: $ink-900; }
.record__meta { margin-top: 8rpx; font-size: 21rpx; color: $ink-500; }
.record__score { font-family: $font-meta; font-size: 30rpx; color: $ink-900; }
.empty__inline { display: block; padding: 46rpx 0 24rpx; text-align: center; font-family: $font-cn; font-size: 24rpx; color: $ink-500; }
.loading { display: block; text-align: center; color: $ink-500; font-size: 22rpx; }
</style>

<style lang="scss" scoped>
.page { background: #EAF2F7; color: #243447; }
.head__title, .card__title, .record__title { color: #243447; }
.tabs { background: #DCE9F0; }
.tab { color: #6E8293; }
.tab.active { background: #FFFFFF; color: #243447; box-shadow: 0 4rpx 12rpx rgba(36,52,71,.08); }
.stats .stat, .card { background: #FFFFFF; border-color: #D9E4EA; }
.stat__num, .record__score { color: #243447; }
.stat__label, .record__meta, .card__link, .empty__inline, .loading, .chart__value, .chart__date { color: #6E8293; }
.card__badge { color: #243447; background: #F4D58D; }
.chart { border-top-color: #D9E4EA; }
.chart__track { background: #DCE9F0; }
.chart__bar { background: #8CC6E8; }
.record { border-top-color: #D9E4EA; }
</style>
