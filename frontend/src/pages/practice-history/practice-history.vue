<script setup lang="ts">
import { ref } from 'vue'
import { onShow } from '@dcloudio/uni-app'
import { practiceApi } from '../../services/practice-api'
import { ieltsApi, fmtClock } from '../../services/ielts-api'
import { handleActivationError } from '../../services/http'
import { guardEntry } from '../../services/activation-guard'
import { detectOpenMode } from '../../services/open-mode'
import { CHINESE_CONTENT_ENABLED } from '../../config/features'
import AppBottomNav from '../../components/app-bottom-nav/app-bottom-nav.vue'

/**
 * 记录列表默认只展示雅思口语（中文训练内容已下架，见 config/features.ts）。
 * 开关打开时才把中文训练（朗读 / 自由表达，五维百分制）合并进来。
 *
 * 两张表的量纲不同（100 分 vs 9 分档），**绝不能混算平均分**，
 * 所以统一成一个 Row 只用于列表展示，分数各自带单位（分 / BAND）。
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

const filter = ref<'all' | 'ielts' | 'reading' | 'free'>('all')
const rows = ref<Row[]>([])
const loading = ref(false)

const filters: { key: 'all' | 'ielts' | 'reading' | 'free'; label: string }[] = [
  { key: 'all', label: '全部' },
  { key: 'ielts', label: '雅思口语' },
  { key: 'reading', label: '朗读训练' },
  { key: 'free', label: '自由表达' },
]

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

  // 雅思记录是当前唯一的产品线，拉不到就空列表，不弹错误
  try {
    const data = await ieltsApi.records(30)
    collected.push(...(data.items || []).map(toIeltsRow))
  } catch {
    /* 未登录 / 接口异常时保持空列表 */
  }

  // 中文记录：开关关闭时既不发请求，也不合并
  if (CHINESE_CONTENT_ENABLED && filter.value !== 'ielts') {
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

const switchFilter = (key: 'all' | 'ielts' | 'reading' | 'free') => {
  filter.value = key
  void loadHistory()
}

const openRecord = (item: Row) => {
  if (item.kind === 'ielts') {
    uni.navigateTo({ url: `/pages/report/report?record_id=${item.id}` })
    return
  }
  // 中文训练报告的入口随中文内容一起下架
  if (!CHINESE_CONTENT_ENABLED) return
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

onShow(async () => {
  // 开放模式（验证期免账号）不保存训练记录，记录页没有内容可看：直接送回首页。
  if (await detectOpenMode()) {
    uni.reLaunch({ url: '/pages/index/index' })
    return
  }
  if (!(await guardEntry())) return
  loadHistory()
})
</script>

<template>
  <view class="page">
    <!-- 中文内容下架后只剩雅思一条产品线，没有可切换的对象就一个 chip 都不摆：
         摆一个点不动的「雅思口语」标签，用户会当成失效按钮去点。 -->
    <view v-if="CHINESE_CONTENT_ENABLED" class="filters">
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
    <app-bottom-nav active="records" />
  </view>
</template>

<style lang="scss" scoped>
.page {
  min-height: 100vh;
  background: $bg-page;
  padding: 22rpx 28rpx calc(150rpx + env(safe-area-inset-bottom));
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
/* 只剩雅思一条产品线时没有筛选项，列表直接从顶部开始 */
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
