<script setup lang="ts">
import { computed, ref } from 'vue'
import { onShow } from '@dcloudio/uni-app'
import { activationApi, formatExpireCn, type MemberStatus } from '../../services/activation-api'
import { clearActivationCache, promptActivation } from '../../services/activation-guard'
import { practiceApi, type GrowthStats } from '../../services/practice-api'
import { ieltsApi } from '../../services/ielts-api'
import { CHINESE_CONTENT_ENABLED } from '../../config/features'
import { detectOpenMode, isOpenMode } from '../../services/open-mode'

const status = ref<MemberStatus | null>(null)
const stats = ref<GrowthStats | null>(null)
const loading = ref(true)
/** 网页版验证期开放模式：免账号，隐藏会员与记录入口，文案说明记录不保存 */
const openMode = ref(isOpenMode())
/** 雅思练习的最近一次 band 与累计数据。band 与百分制不能混算，所以单列 */
const ieltsCount = ref(0)
const ieltsMinutes = ref(0)
const latestBand = ref<number | null>(null)

const activated = computed(() => !!status.value?.activated)

const memberTitle = computed(() => {
  if (!status.value) return '正在读取…'
  if (!status.value.activated) return '未激活'
  return status.value.is_permanent ? '永久会员' : '已激活'
})

const PART_CN: Record<string, string> = { p1: 'Part 1', p2: 'Part 2', p3: 'Part 3' }

/**
 * 会员范围文案。
 *
 * SKU 化之后不能再一律写「全部训练已解锁」——只买了 Part 2 的人看到那句话，
 * 回头在题库里撞见 Part 1 是锁的，就会认为产品坏了。
 */
const memberSub = computed(() => {
  const s = status.value
  if (!s) return ''
  if (!s.activated) return '输入激活码即可解锁训练'
  const parts = (s.scope ?? ['p1', 'p2', 'p3']).map((p) => PART_CN[p]).filter(Boolean)
  const head = parts.length >= 3 ? '全部训练已解锁' : parts.length ? `已解锁 ${parts.join('、')}` : '已激活'
  return s.is_permanent ? `${head} · 永久有效` : `${head} · 有效期至 ${formatExpireCn(s.vip_expire_at)}`
})

/** 累计训练 = 中文训练次数（开关打开时才计入）+ 雅思次数 */
const totalCount = computed(
  () =>
    (CHINESE_CONTENT_ENABLED && activated.value ? (stats.value?.total_count ?? 0) : 0) + ieltsCount.value,
)
/** 最近 band 是这条产品的主指标；中文内容还在时，没有雅思记录才退回中文训练的平均分 */
const headlineScore = computed(() => {
  if (latestBand.value != null) return latestBand.value.toFixed(1)
  if (CHINESE_CONTENT_ENABLED && activated.value && stats.value?.avg_score) return String(stats.value.avg_score)
  return '—'
})
const headlineLabel = computed(() =>
  latestBand.value == null && CHINESE_CONTENT_ENABLED ? '平均分' : '最近 band',
)
const totalMinutes = computed(
  () =>
    (CHINESE_CONTENT_ENABLED && activated.value
      ? Math.round((stats.value?.total_duration_sec ?? 0) / 60)
      : 0) + ieltsMinutes.value,
)

const load = async () => {
  loading.value = true
  try {
    status.value = await activationApi.me()
  } catch {
    status.value = null
  }
  // 中文训练统计需要激活权限，未激活会 403；中文内容下架后整段不请求
  if (CHINESE_CONTENT_ENABLED && activated.value) {
    try {
      stats.value = await practiceApi.stats('all')
    } catch {
      stats.value = null
    }
  }
  // 雅思记录要求已激活（未激活一律 403 NEED_ACTIVATION），所以先判状态再请求，
  // 否则每次进「我的」都要吃一次 403、还会被 handleActivationError 弹去激活页。
  if (activated.value && !openMode.value) {
    try {
      const data = await ieltsApi.records(50)
      const items = data.items || []
      ieltsCount.value = items.length
      ieltsMinutes.value = Math.round(
        items.reduce((sum, item) => sum + (item.duration_sec || 0), 0) / 60,
      )
      latestBand.value = items.find((item) => item.band != null)?.band ?? null
    } catch {
      ieltsCount.value = 0
      ieltsMinutes.value = 0
      latestBand.value = null
    }
  } else {
    ieltsCount.value = 0
    ieltsMinutes.value = 0
    latestBand.value = null
  }
  loading.value = false
}

const goActivate = () => uni.navigateTo({ url: '/pages/activate/activate' })
/** 训练记录：训练功能，未激活先过闸 */
const goHistory = async (tab: 'history' | 'growth') => {
  if (!(await promptActivation())) return
  uni.navigateTo({
    url: CHINESE_CONTENT_ENABLED
      ? `/pages/practice-history/practice-history?tab=${tab}`
      : '/pages/practice-history/practice-history',
  })
}
/** 首页是训练中枢（雅思 / 朗读 / 英语），旧的中文训练枢纽页已下线，不要再跳 /pages/practice/practice */
const goPractice = () => uni.reLaunch({ url: '/pages/index/index' })
/** 题库属训练内容，未激活先过闸 */
const goTopics = async () => {
  if (!(await promptActivation())) return
  uni.navigateTo({ url: '/pages/topics/topics' })
}
/** 场景词汇同样是训练内容：词表也是付费内容的一部分 */
const goVocab = async () => {
  if (!(await promptActivation())) return
  uni.navigateTo({ url: '/pages/vocab/vocab' })
}
const goSettings = () => uni.navigateTo({ url: '/pages/settings/settings' })

onShow(() => {
  // 从激活页回来要立刻反映新状态，不能吃 60 秒缓存
  clearActivationCache()
  openMode.value = isOpenMode()
  void detectOpenMode().then((value) => {
    openMode.value = value
  })
  load()
})
</script>

<template>
  <view class="page">
    <view class="page-head"><text class="page-title">我的</text></view>
    <view class="identity">
      <view class="identity__avatar">♙</view>
      <view class="identity__body">
        <text class="identity__name">{{ openMode ? '访客' : '雅思考生' }}</text>
        <text class="identity__sub">{{ openMode ? '网页版验证期 · 免登录，练习记录不保存' : 'Speakpath 言练 练习账户' }}</text>
      </view>
    </view>
    <!-- 会员状态卡：验证期开放模式没有账号，整块隐藏 -->
    <view v-if="!openMode" class="member-card" :class="{ active: activated }" @click="goActivate">
      <view class="member-top">
        <text class="member-badge" :class="{ on: activated }">{{ memberTitle }}</text>
        <text class="member-arrow">›</text>
      </view>
      <text class="member-sub">{{ memberSub }}</text>
      <view v-if="activated && status && !status.is_permanent" class="member-meter">
        <view class="meter-track">
          <view class="meter-fill" :style="{ width: `${Math.min(100, (status.days_left / 365) * 100)}%` }" />
        </view>
        <text class="meter-text">剩余 {{ status.days_left }} 天</text>
      </view>
    </view>

    <!-- 训练数据：开放模式不保存记录，整块隐藏避免显示一堆 0 -->
    <view v-if="!openMode" class="stats-row">
      <view class="stat-item">
        <text class="stat-value">{{ totalCount }}</text>
        <text class="stat-label">累计训练</text>
      </view>
      <view class="stat-divider" />
      <view class="stat-item">
        <text class="stat-value">{{ headlineScore }}</text>
        <text class="stat-label">{{ headlineLabel }}</text>
      </view>
      <view class="stat-divider" />
      <view class="stat-item">
        <text class="stat-value">{{ totalMinutes }}</text>
        <text class="stat-label">累计分钟</text>
      </view>
    </view>

    <!-- 功能入口 -->
    <view class="menu">
      <view class="menu-item" @click="goPractice">
        <text class="menu-label">开始训练</text>
        <text class="menu-arrow">›</text>
      </view>
      <view v-if="!openMode" class="menu-item" @click="goHistory('history')">
        <text class="menu-label">训练记录</text>
        <text class="menu-arrow">›</text>
      </view>
      <view class="menu-item" v-if="CHINESE_CONTENT_ENABLED && !openMode" @click="goHistory('growth')">
        <text class="menu-label">成长记录</text>
        <text class="menu-arrow">›</text>
      </view>
      <view class="menu-item" @click="goTopics">
        <text class="menu-label">题库</text>
        <text class="menu-arrow">›</text>
      </view>
      <view class="menu-item" @click="goVocab">
        <text class="menu-label">场景词汇</text>
        <text class="menu-arrow">›</text>
      </view>
      <view class="menu-item" v-if="!openMode" :class="{ highlight: !activated }" @click="goActivate">
        <text class="menu-label">{{ activated ? '激活码 · 续期' : '输入激活码' }}</text>
        <text class="menu-arrow">›</text>
      </view>
      <view class="menu-item" @click="goSettings">
        <text class="menu-label">设置 · 目标分与考试日期</text>
        <text class="menu-arrow">›</text>
      </view>
    </view>

    <view class="about">
      <text class="about-title">ABOUT</text>
      <text class="about-text">
        Speakpath 言练 是一款口语练习工具。提供跟读朗读与自由表达两类练习，录音可回放对比，练习结果自动存档，方便回顾自己的进步。
      </text>
      <text class="about-text">
        练习录音仅用于本次识别与评分，{{ openMode ? '验证期不保存训练记录，也不在其他场景使用。' : '评分完成后保存在你的训练记录中，不在其他场景使用。' }}
      </text>
      <text class="version">版本 v0.4.0</text>
    </view>

    <text v-if="loading && !status" class="loading">正在加载…</text>
    <app-bottom-nav active="mine" />
  </view>
</template>

<style lang="scss" scoped>
/* 我的 · 纸面成绩单
   分区靠「线与留白」，不靠卡片与阴影（DESIGN_SYSTEM §5.1）。
   圆角只有 $r-1 / $r-2 / $r-full 三档，禁 22–30rpx。 */
.page {
  @include page-shell;
  padding: $sp-9 $page-x 160rpx;
}

.page-head {
  text-align: center;
  margin-bottom: $sp-8;
}

.page-title {
  font-family: $font-cn;
  font-size: $fs-h1;
  font-weight: $fw-semibold;
  line-height: $lh-h1;
  letter-spacing: $ls-wide;
  color: $ink-900;
}

/* ---- 身份行 ---- */
.identity {
  display: flex;
  align-items: center;
  padding: $sp-5 0;
  border-top: $border-default;
  border-bottom: $border-default;
}

.identity__avatar {
  flex-shrink: 0;
  width: 88rpx;
  height: 88rpx;
  display: flex;
  align-items: center;
  justify-content: center;
  margin-right: $sp-5;
  border-radius: 50%;
  background: $paper-200;
  color: $ink-600;
  font-family: Arial, sans-serif;
  font-size: $fs-h1;
  line-height: 1;
}

.identity__body {
  flex: 1;
  min-width: 0;
}

.identity__name,
.identity__sub {
  display: block;
}

.identity__name {
  font-family: $font-cn;
  font-size: $fs-h3;
  font-weight: $fw-semibold;
  color: $ink-900;
}

.identity__sub {
  margin-top: $sp-2;
  font-family: $font-cn;
  font-size: $fs-caption;
  color: $ink-500;
}

/* ---- 会员卡：纸白 + 1px 描边，直角，无阴影 ---- */
.member-card {
  margin-top: $sp-5;
  padding: $sp-6;
  background: $paper-000;
  border: $border-default;
  border-radius: $r-0;
}

/* 已激活 = 边框加重（「好 = 更黑」，不用绿） */
.member-card.active {
  background: $paper-050;
  border-color: $ink-600;
}

.member-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
}

.member-badge {
  padding: 8rpx 18rpx;
  border-radius: $r-1;
  background: $paper-200;
  font-family: $font-cn;
  font-size: $fs-caption;
  font-weight: $fw-semibold;
  color: $ink-600;
}

.member-badge.on {
  background: $ink-900;
  color: $paper-050;
}

.member-arrow {
  font-family: $font-en;
  font-size: $fs-h3;
  color: $ink-500;
}

.member-sub {
  display: block;
  margin-top: $sp-4;
  font-family: $font-cn;
  font-size: $fs-body-sm;
  line-height: $lh-body;
  color: $ink-600;
}

.member-meter {
  display: flex;
  align-items: center;
  gap: $sp-3;
  margin-top: $sp-4;
}

/* 有效期的进度条是「面」，4rpx 直角，不套 hairline */
.meter-track {
  flex: 1;
  height: 4rpx;
  background: $paper-200;
}

.meter-fill {
  height: 100%;
  background: $ink-900;
}

.meter-text {
  flex-shrink: 0;
  @include meta;
  font-variant-numeric: tabular-nums;
}

/* ---- 训练数据：三格，竖发丝线分隔 ---- */
.stats-row {
  display: flex;
  align-items: center;
  margin-top: $sp-5;
  padding: $sp-6 0;
  border-top: $border-default;
  border-bottom: $border-default;
}

.stat-item {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: $sp-2;
}

.stat-value {
  @include num($fs-h2, $fw-semibold);
}

.stat-label {
  font-family: $font-cn;
  font-size: $fs-label;
  color: $ink-500;
}

.stat-divider {
  @include hairline-v($border-hairline, 48rpx);
}

/* ---- 功能入口：文字行 + 发丝分隔 ---- */
.menu {
  margin-top: $sp-5;
  border-top: $border-default;
}

.menu-item {
  display: flex;
  align-items: center;
  justify-content: space-between;
  min-height: $row-min-h;
  padding: $sp-5 0;
}

.menu-item + .menu-item {
  border-top: 1px solid $border-subtle;
}

.menu-label {
  font-family: $font-cn;
  font-size: $fs-body-sm;
  color: $ink-900;
}

/* 未激活时用「下划线 + 更重字重」提请注意，不引入朱砂 */
.menu-item.highlight .menu-label {
  font-weight: $fw-semibold;
  text-decoration: underline;
  text-underline-offset: 6rpx;
  text-decoration-thickness: 1px;
}

.menu-arrow {
  font-family: $font-en;
  font-size: $fs-h3;
  color: $ink-500;
}

/* ---- 关于 ---- */
.about {
  margin-top: $sp-8;
  padding-top: $sp-5;
  border-top: $border-default;
}

.about-title {
  display: block;
  @include label;
  margin-bottom: $sp-3;
}

.about-text {
  display: block;
  font-family: $font-cn;
  font-size: $fs-caption;
  line-height: $lh-loose;
  color: $ink-600;
  margin-bottom: $sp-2;
  max-width: $prose-max;
}

.version {
  display: block;
  @include meta;
  margin-top: $sp-4;
}

.loading {
  display: block;
  @include meta;
  text-align: center;
  margin-top: $sp-6;
}
</style>
