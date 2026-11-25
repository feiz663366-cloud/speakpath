<script setup lang="ts">
import { computed, ref } from 'vue'
import { onLoad, onShow } from '@dcloudio/uni-app'
import { practiceApi, type GrowthStats } from '../../services/practice-api'
import { ieltsApi, fmtClock } from '../../services/ielts-api'
import { handleActivationError } from '../../services/http'

/**
 * 记录列表要合并两个来源：
 * - 中文训练（朗读 / 自由表达）：五维百分制，存 practice_records
 * - 雅思口语：band 制，存 ielts_records
 *
 * 两张表的量纲不同（100 分 vs 9 分档），**绝不能混算平均分**，
 * 所以统一成一个 Row 只用于列表展示，分数各自带单位（分 / BAND）。
 * 成长页的统计仍然只算中文训练，那是唯一口径一致的序列。
 */
type RowKind = 'ielts' | 'reading' | 'free'

type Row = {
  id: string
  kind: RowKind
  title: string
  created_at: string
  duration_sec: number
  scoreText: string
  unitText: string
  tone: 'high' | 'mid' | 'low'
  tags: string[]
}

const tab = ref<'history' | 'growth'>('history')
const filter = ref<'all' | 'ielts' | 'reading' | 'free'>('all')
const rows = ref<Row[]>([])
const stats = ref<GrowthStats | null>(null)
const loading = ref(false)
const ieltsCount = ref(0)

const filters: { key: 'all' | 'ielts' | 'reading' | 'free'; label: string }[] = [
  { key: 'all', label: '全部' },
  { key: 'ielts', label: '雅思口语' },
  { key: 'reading', label: '朗读训练' },
  { key: 'free', label: '自由表达' },
]

const trendMax = computed(() => {
  const list = stats.value?.recent_scores || []
  return Math.max(100, ...list.map((item) => item.score))
})

const IELTS_MODE_LABEL: Record<string, string> = {
  mock: '完整模考',
  drill_p1: 'Part 1 快练',
  drill_p2: 'Part 2 快练',
  drill_p3: 'Part 3 快练',
}

const ieltsTone = (band: number): Row['tone'] => (band >= 7 ? 'high' : band >= 6 ? 'mid' : 'low')

const toIeltsRow = (item: {
  id: string
  created_at: string
  mode: string
  topic?: string
  band?: number
  duration_sec?: number
}): Row => ({
  id: item.id,
  kind: 'ielts',
  title: item.topic || IELTS_MODE_LABEL[item.mode] || '雅思口语',
  created_at: item.created_at,
  duration_sec: item.duration_sec || 0,
  scoreText: item.band != null ? item.band.toFixed(1) : '—',
  unitText: 'BAND',
  tone: item.band != null ? ieltsTone(item.band) : 'low',
  tags: [IELTS_MODE_LABEL[item.mode] || '雅思口语'],
})

const toPracticeRow = (item: {
  id: string
  created_at: string
  practice_type: string
  title: string
  duration_sec: number
  total_score: number
  weak_points?: string[]
}): Row => ({
  id: item.id,
  kind: item.practice_type === 'reading' ? 'reading' : 'free',
  title: item.title,
  created_at: item.created_at,
  duration_sec: item.duration_sec,
  scoreText: String(item.total_score),
  unitText: '分',
  tone: item.total_score >= 90 ? 'high' : item.total_score >= 80 ? 'mid' : 'low',
  tags: (item.weak_points || []).slice(0, 2),
})

const loadHistory = async () => {
  loading.value = true
  const collected: Row[] = []

  // 雅思记录先拉：它是主产品线，拉不到不该影响中文记录展示
  if (filter.value === 'all' || filter.value === 'ielts') {
    try {
      const data = await ieltsApi.records(30)
      ieltsCount.value = data.items?.length || 0
      collected.push(...(data.items || []).map(toIeltsRow))
    } catch {
      ieltsCount.value = 0
    }
  } else {
    // 即使不展示，也要知道有没有雅思记录（成长页空态会用到）
    void ieltsApi
      .records(1)
      .then((data) => {
        ieltsCount.value = data.items?.length || 0
      })
      .catch(() => {
        ieltsCount.value = 0
      })
  }

  // 中文记录按原接口取（未激活会 403，属预期）
  if (filter.value !== 'ielts') {
    try {
      const data = await practiceApi.records(filter.value === 'all' ? 'all' : filter.value)
      collected.push(...(data.items || []).map(toPracticeRow))
    } catch (error) {
      if (handleActivationError(error)) {
        loading.value = false
        return
      }
      // 未激活时中文记录 403 是预期，不弹错误；只要雅思有内容就照常展示
      if (!collected.length && filter.value !== 'ielts') {
        uni.showToast({ title: (error as Error).message, icon: 'none' })
      }
    }
  }

  collected.sort((a, b) => (a.created_at < b.created_at ? 1 : -1))
  rows.value = collected
  loading.value = false
}

const loadStats = async () => {
  try {
    stats.value = await practiceApi.stats('all')
  } catch {
    stats.value = null
  }
}

const switchFilter = (key: 'all' | 'ielts' | 'reading' | 'free') => {
  filter.value = key
  void loadHistory()
}

const openRecord = (item: Row) => {
  if (item.kind === 'ielts') {
    uni.navigateTo({ url: `/pages/report/report?record_id=${item.id}` })
    return
  }
  uni.navigateTo({ url: `/pages/practice-report/practice-report?record_id=${item.id}` })
}

const typeText = (row: Row) =>
  row.kind === 'ielts' ? '雅思口语' : row.kind === 'reading' ? '朗读训练' : '自由表达'
const fmtDate = (value: string) => (value || '').slice(5, 16)
const fmtDuration = (seconds: number) => {
  const total = Math.round(seconds || 0)
  return total >= 60 ? `${Math.floor(total / 60)}分${total % 60}秒` : `${total}秒`
}
/** 雅思记录用 m:ss 更像成绩单，中文训练用「X分Y秒」更口语 */
const durationText = (row: Row) =>
  row.kind === 'ielts' ? fmtClock(row.duration_sec) || '—' : fmtDuration(row.duration_sec)


onLoad((options: any) => {
  if (options?.tab === 'growth') tab.value = 'growth'
})

onShow(() => {
  loadHistory()
  loadStats()
})
</script>

<template>
  <view class="page">

    <view class="tabs">
      <view class="tab" :class="{ active: tab === 'history' }" @click="tab = 'history'">历史记录</view>
      <view class="tab" :class="{ active: tab === 'growth' }" @click="tab = 'growth'">成长记录</view>
    </view>

    <!-- 历史记录 -->
    <view v-if="tab === 'history'">
      <view class="filters">
        <view
          v-for="item in filters"
          :key="item.key"
          class="filter-chip"
          :class="{ active: filter === item.key }"
          @click="switchFilter(item.key)"
        >
          {{ item.label }}
        </view>
      </view>

      <view v-if="rows.length" class="record-list">
        <view v-for="item in rows" :key="`${item.kind}-${item.id}`" class="record" @click="openRecord(item)">
          <view class="record-body">
            <text class="record-type">{{ typeText(item) }}</text>
            <text class="record-title">{{ item.title }}</text>
            <text class="record-meta">{{ fmtDate(item.created_at) }} · {{ durationText(item) }}</text>
            <view v-if="item.tags.length" class="record-tags">
              <text v-for="(tag, index) in item.tags" :key="index" class="record-tag">{{ tag }}</text>
            </view>
          </view>
          <view class="record-score" :class="item.tone">
            <text class="score-num">{{ item.scoreText }}</text>
            <text class="score-unit">{{ item.unitText }}</text>
          </view>
        </view>
      </view>
      <view v-else-if="!loading" class="empty">
        <text class="empty-title">还没有记录</text>
        <text class="empty-desc">完成一次训练后，这里会显示你的报告</text>
      </view>
    </view>

    <!-- 成长记录 -->
    <view v-else>
      <view v-if="stats && stats.total_count > 0" class="growth">
        <view class="stat-grid">
          <view class="stat-card">
            <text class="stat-num">{{ stats.total_count }}</text>
            <text class="stat-name">总次数</text>
          </view>
          <view class="stat-card highlight">
            <text class="stat-num">{{ stats.avg_score }}</text>
            <text class="stat-name">平均分</text>
          </view>
          <view class="stat-card">
            <text class="stat-num">{{ Math.round(stats.total_duration_sec / 60) }}</text>
            <text class="stat-name">累计分钟</text>
          </view>
        </view>

        <view class="card">
          <view class="card-head">
            <text class="card-label">得分趋势</text>
            <text class="card-hint">近 {{ stats.recent_scores.length }} 次</text>
          </view>
          <view class="chart">
            <view v-for="(point, index) in stats.recent_scores" :key="index" class="chart-col">
              <text class="chart-value">{{ point.score }}</text>
              <view class="chart-bar-wrap">
                <view class="chart-bar" :style="{ height: (point.score / trendMax * 100) + '%' }" />
              </view>
              <text class="chart-date">{{ point.date }}</text>
            </view>
          </view>
        </view>

        <view v-if="stats.weak_keywords.length" class="card">
          <text class="card-label">需要加强的点</text>
          <view class="keyword-row">
            <view v-for="word in stats.weak_keywords" :key="word.text" class="keyword">
              <text class="keyword-text">{{ word.text }}</text>
              <text class="keyword-count">×{{ word.count }}</text>
            </view>
          </view>
          <text class="card-footnote">统计最近 10 次训练中出现频率最高的短板</text>
        </view>

        <view class="card">
          <text class="card-label">最近训练</text>
          <view v-for="item in records.slice(0, 5)" :key="item.id" class="mini-record" @click="openRecord(item)">
            <view class="mini-body">
              <text class="mini-title">{{ item.title }}</text>
              <text class="mini-meta">{{ fmtDate(item.created_at) }} · {{ typeText(item.practice_type) }}</text>
            </view>
            <text class="mini-score">{{ item.total_score }}分</text>
          </view>
          <text v-if="!rows.length" class="card-footnote">暂无最近训练</text>
        </view>
      </view>
      <view v-else class="empty">
        <text class="empty-title">成长从第一次开始</text>
        <text class="empty-desc">
          {{ ieltsCount
            ? `雅思口语的 band 不走这里的百分制趋势，可在「历史记录」里查看那 ${ieltsCount} 次。`
            : '完成训练后，这里会显示趋势和薄弱点' }}
        </text>
      </view>
    </view>
  </view>
</template>

<style lang="scss" scoped>
.page {
  min-height: 100vh;
  background: $bg-page;
  padding: 22rpx 28rpx 60rpx;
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
  color: $ink-700;
  width: 60rpx;
  line-height: 1;
}
.topbar-title {
  font-size: 32rpx;
  font-weight: 800;
  color: $ink-900;
}
.topbar-space {
  width: 60rpx;
}
.tabs {
  display: flex;
  gap: 8rpx;
  background: $paper-100;
  border-radius: $r-2;
  padding: 6rpx;
  margin-bottom: 22rpx;
}
.tab {
  flex: 1;
  text-align: center;
  padding: 16rpx 0;
  font-size: 25rpx;
  color: $ink-700;
  border-radius: $r-1;
  font-weight: 600;
}
.tab.active {
  background: #fff;
  color: $ink-900;
  font-weight: 800;
  box-shadow: $shadow-card;
}
.filters {
  display: flex;
  gap: 12rpx;
  margin-bottom: 20rpx;
}
.filter-chip {
  padding: 12rpx 24rpx;
  border-radius: $r-0;
  background: #fff;
  border: 1rpx solid $paper-200;
  font-size: 22rpx;
  color: $ink-700;
}
.filter-chip.active {
  background: $accent-600;
  border-color: $accent-600;
  color: $paper-050;
  font-weight: 700;
}
.record-list {
  display: flex;
  flex-direction: column;
  gap: 16rpx;
}
.record {
  display: flex;
  align-items: center;
  background: #fff;
  border: 1rpx solid $paper-100;
  border-radius: $r-0;
  padding: 22rpx 22rpx;
}
.record-body {
  flex: 1;
}
.record-type {
  display: block;
  font-size: 19rpx;
  color: $accent-600;
  font-weight: 700;
}
.record-title {
  display: block;
  font-size: 26rpx;
  font-weight: 700;
  color: $ink-900;
  line-height: 1.5;
  margin-top: 8rpx;
}
.record-meta {
  display: block;
  font-size: 20rpx;
  color: $ink-500;
  margin-top: 8rpx;
}
.record-tags {
  display: flex;
  gap: 8rpx;
  margin-top: 10rpx;
}
.record-tag {
  font-size: 18rpx;
  color: $ink-600;
  background: $paper-050;
  border-radius: $r-1;
  padding: 5rpx 10rpx;
}
.record-score {
  width: 92rpx;
  height: 92rpx;
  border-radius: 50%;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
}
.record-score.high {
  background: $paper-100;
}
.record-score.mid {
  background: $paper-100;
}
.record-score.low {
  background: $paper-050;
}
.score-num {
  font-size: 32rpx;
  font-weight: 800;
  color: $ink-700;
  line-height: 1;
}
.record-score.mid .score-num {
  color: $accent-600;
}
.record-score.low .score-num {
  color: $accent-600;
}
.score-unit {
  font-size: 17rpx;
  color: $ink-600;
  margin-top: 3rpx;
}
.stat-grid {
  display: flex;
  gap: 16rpx;
  margin-bottom: 20rpx;
}
.stat-card {
  flex: 1;
  background: #fff;
  border: 1rpx solid $paper-100;
  border-radius: $r-2;
  padding: 24rpx 0;
  display: flex;
  flex-direction: column;
  align-items: center;
}
.stat-card.highlight {
  background: $paper-050;
  border-color: $paper-200;
}
.stat-num {
  font-size: 42rpx;
  font-weight: 800;
  color: $accent-600;
  line-height: 1;
}
.stat-name {
  font-size: 20rpx;
  color: $ink-600;
  margin-top: 10rpx;
}
.card {
  background: #fff;
  border: 1rpx solid $paper-100;
  border-radius: $r-0;
  padding: 24rpx;
  margin-bottom: 18rpx;
}
.card-head {
  display: flex;
  justify-content: space-between;
  align-items: baseline;
}
.card-label {
  display: block;
  font-size: 21rpx;
  color: $ink-500;
  font-weight: 700;
}
.card-hint {
  font-size: 19rpx;
  color: $ink-500;
}
.chart {
  display: flex;
  align-items: flex-end;
  gap: 10rpx;
  height: 260rpx;
  margin-top: 22rpx;
  padding-bottom: 4rpx;
}
.chart-col {
  flex: 1;
  display: flex;
  flex-direction: column;
  align-items: center;
  height: 100%;
}
.chart-value {
  font-size: 16rpx;
  color: $ink-600;
  margin-bottom: 6rpx;
}
.chart-bar-wrap {
  flex: 1;
  width: 100%;
  display: flex;
  align-items: flex-end;
}
.chart-bar {
  width: 100%;
  background: $accent-600;
  border-radius: $r-1 8rpx 0 0;
  min-height: 8rpx;
}
.chart-date {
  font-size: 15rpx;
  color: $ink-500;
  margin-top: 8rpx;
}
.keyword-row {
  display: flex;
  flex-wrap: wrap;
  gap: 10rpx;
  margin-top: 16rpx;
}
.keyword {
  display: flex;
  align-items: center;
  gap: 8rpx;
  background: $paper-050;
  border-radius: $r-1;
  padding: 10rpx 16rpx;
}
.keyword-text {
  font-size: 21rpx;
  color: $ink-600;
}
.keyword-count {
  font-size: 17rpx;
  color: $accent-600;
  font-weight: 700;
}
.card-footnote {
  display: block;
  font-size: 18rpx;
  color: $ink-500;
  margin-top: 14rpx;
  line-height: 1.6;
}
.mini-record {
  display: flex;
  align-items: center;
  padding: 16rpx 0;
  border-bottom: 1rpx solid $paper-100;
}
.mini-record:last-child {
  border-bottom: 0;
}
.mini-body {
  flex: 1;
}
.mini-title {
  display: block;
  font-size: 23rpx;
  color: $ink-900;
  font-weight: 600;
}
.mini-meta {
  display: block;
  font-size: 19rpx;
  color: $ink-500;
  margin-top: 6rpx;
}
.mini-score {
  font-size: 23rpx;
  color: $accent-600;
  font-weight: 800;
}
.empty {
  padding: 140rpx 0;
  display: flex;
  flex-direction: column;
  align-items: center;
}
.empty-title {
  font-size: 27rpx;
  color: $ink-700;
  font-weight: 700;
}
.empty-desc {
  font-size: 21rpx;
  color: $ink-500;
  margin-top: 12rpx;
}
</style>
