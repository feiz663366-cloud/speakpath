<script setup lang="ts">
/**
 * 首页 · Cover 骨架（IA §7.1）
 *
 * 一屏只有一个实心墨色块：底部固定主按钮。目录列表是文字行，不是按钮。
 * 全屏只有一处双规则线（分数对照块），且**零朱砂**——首页不是批改场景。
 *
 * 数据来源（2026-11 已全部接真实后端）：
 * - 考试日期 / 目标分 ← /ielts/prefs（本地缓存先渲染，后端异步覆盖）
 * - 当前分与最近练习 ← /ielts/records
 * - 今日建议题面 ← /ielts/scripts（后端按「最近最弱维度 + 日期」挑题）
 * 拿不到就显示空状态，不编数字。
 */
import { computed, ref } from 'vue'
import { onLoad, onShow } from '@dcloudio/uni-app'
import {
  daysToExam,
  ieltsApi,
  isPreviewRequest,
  loadPrefs,
  quotaView,
  savePrefs,
  syncPrefs,
  type DimensionKey,
  type DrillMode,
  type QuotaSnapshot,
} from '../../services/ielts-api'

const DIMENSION_LABEL: Record<DimensionKey, string> = {
  fc: '流利连贯',
  lr: '词汇',
  gra: '语法',
}

const sbHeight = ref(0)
try {
  sbHeight.value = (uni.getSystemInfoSync() as { statusBarHeight?: number }).statusBarHeight || 0
} catch {
  sbHeight.value = 0
}
const sbStyle = computed(() => ({ height: `${sbHeight.value}px` }))

const preview = ref(false)
const examDate = ref('')
const targetBand = ref<number | null>(null)
const currentBand = ref<number | null>(null)
const quotaSnapshot = ref<QuotaSnapshot | null>(null)
const lastAt = ref('')
const todayTitle = ref('今天练 Part 2')
const todayReason = ref('先做一次快练，约 4 分钟')
const todayScriptId = ref<string | undefined>()
const topicCount = ref(0)

const examDays = computed(() => daysToExam(examDate.value))
const quota = computed(() => quotaView(quotaSnapshot.value, 'drill_p2'))

/**
 * 页脚提示：未激活时把「还剩几次体验」说清楚。
 * 这是转化激活码的关键信息，藏在别的页面就等于没说。
 * 措辞刻意避开「购买/升级/价格」——个人主体不能站内收费，出现这类字会被驳回。
 */
const footText = computed(() => {
  if (preview.value) return '示例数据，非真实成绩。'
  if (quota.value.unlimited) return '成绩仅用于练习参考，非官方考试成绩'
  const left = quota.value.left
  if (left <= 0) return '体验次数已用完。成绩仅用于练习参考，非官方考试成绩'
  return `体验练习 · 还剩 ${left} 次。成绩仅用于练习参考`
})

/** picker 需要一个合法默认值，空字符串在部分安卓机型上会取不到日期 */
const pickerValue = computed(() => {
  if (examDate.value) return examDate.value
  const d = new Date()
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`
})

const headMeta = computed(() => {
  if (examDays.value == null) return ''
  if (examDays.value >= 0) return `距考试 ${examDays.value} 天`
  return `考试日期已过`
})

/** 分数摘要：当前 / 目标 / 差距。三者缺一就不拼，不显示半截信息。 */
const scoreLine = computed(() => {
  if (currentBand.value == null) return ''
  const parts = [`当前 ${currentBand.value.toFixed(1)}`]
  if (targetBand.value != null) {
    parts.push(`目标 ${targetBand.value.toFixed(1)}`)
    const gap = Number((targetBand.value - currentBand.value).toFixed(1))
    parts.push(gap > 0 ? `差 ${gap.toFixed(1)}` : '已达目标')
  }
  return parts.join('  ·  ')
})

const load = async () => {
  // 先用本地缓存渲染，首屏不等网络
  const cached = loadPrefs()
  examDate.value = cached.exam_date || ''
  targetBand.value = cached.target_band ?? null

  // 偏好、额度、记录、今日脚本互不依赖，并行拉
  void syncPrefs().then((prefs) => {
    examDate.value = prefs.exam_date || ''
    targetBand.value = prefs.target_band ?? null
  })

  void ieltsApi
    .quota()
    .then((snapshot) => {
      quotaSnapshot.value = snapshot
    })
    .catch(() => {
      /* 未登录/未激活时拿不到额度，首页照常显示，不弹错误 */
    })

  // 题库数量：公开接口，顺便验证后端在线
  void ieltsApi
    .topics()
    .then((library) => {
      topicCount.value = library.families.reduce((sum, family) => sum + family.part2_count, 0)
    })
    .catch(() => {
      topicCount.value = 0
    })

  try {
    const res = await ieltsApi.records(1)
    const latest = res.items?.[0]
    if (latest) {
      currentBand.value = latest.band ?? null
      lastAt.value = (latest.created_at || '').slice(5, 10)
    }
  } catch {
    currentBand.value = null
  }

  try {
    const script = await ieltsApi.script({ mode: 'drill_p2' })
    todayTitle.value = script.title || script.topic || '今天练 Part 2'
    todayScriptId.value = script.script_id
    const weak = script.weak_dimension
    if (weak) {
      todayReason.value = `最近最弱是${DIMENSION_LABEL[weak]}${script.family_cn ? ` · ${script.family_cn}` : ''}`
    } else if (lastAt.value) {
      todayReason.value = `上次练习 ${lastAt.value}`
    }
  } catch {
    // 拿不到脚本就用默认文案，不影响开始练习
  }

  if (__ENABLE_PREVIEW__ && preview.value) {
    // 仅视觉自检：示例数据，页面上有明确标记。
    // __ENABLE_PREVIEW__ 是构建期字面量，默认构建下整块被摇掉
    currentBand.value = 6.5
    targetBand.value = 7.0
    lastAt.value = '03-14'
  }
}

const onPickDate = (e: any) => {
  const value = (e?.detail?.value as string) || ''
  if (!value) return
  examDate.value = value
  void savePrefs({ exam_date: value })
}

/**
 * 模考与快练都进同一个页面，由 mode 驱动阶段脚本（IA §5.1「同一状态机」）。
 * script 参数来自「今日建议」或题库页点选，带上它就是练指定的那道题。
 */
const startPractice = (mode: DrillMode, scriptId?: string) => {
  const query = [`mode=${mode}`]
  if (scriptId) query.push(`script=${encodeURIComponent(scriptId)}`)
  uni.navigateTo({ url: `/pages/exam/exam?${query.join('&')}` })
}

/** 朗读打分（0–100 连续量，与雅思 band 是两套量纲，不给来源标签） */
const startReading = () => uni.navigateTo({ url: '/pages/reading/reading' })

/** 英语口语（文字对话 + 实时通话两条入口都在 english 页里选） */
const startEnglish = () => uni.navigateTo({ url: '/pages/english/english' })

const goRecords = () => uni.navigateTo({ url: '/pages/practice-history/practice-history' })
const goTopics = () => uni.navigateTo({ url: '/pages/topics/topics' })

onLoad((options: any) => {
  // 构建开关 + 显式参数双条件，缺一不可（见 ielts-api.ts 的 PREVIEW_ENABLED 说明）
  preview.value = isPreviewRequest(options)
})
onShow(() => void load())

</script>

<template>
  <view class="cover">
    <view :style="sbStyle" />

    <view class="cover__inner">
      <text v-if="preview" class="cover__preview">PREVIEW · 示例数据，非真实成绩</text>

      <!-- 1. label 行：距考试天数 / 设定考试日期 -->
      <view class="top">
        <text class="top__label">IELTS SPEAKING</text>
        <text v-if="headMeta" class="top__meta">{{ headMeta }}</text>
        <picker v-else mode="date" :value="pickerValue" @change="onPickDate">
          <text class="top__link">设定考试日期</text>
        </picker>
      </view>

      <text class="h1">训练</text>
      <text v-if="scoreLine" class="cover__score">{{ scoreLine }}</text>

      <view class="focus-card" @click="startPractice('drill_p2', todayScriptId)">
        <text class="focus-card__eyebrow">TODAY · 4 MIN</text>
        <text class="focus-card__title">{{ todayTitle }}</text>
        <text class="focus-card__body">{{ todayReason }}</text>
        <text class="focus-card__action">开始 →</text>
      </view>

      <view class="menu-head">
        <text class="menu-head__title">练习菜单</text>
        <text class="menu-head__index">INDEX ↓</text>
      </view>

      <view class="rows">
        <view class="row" hover-class="row--pressed" :hover-stay-time="80" @click="startPractice('drill_p2')">
          <text class="row__title">单 Part 快练</text>
          <text class="row__value">PART 2</text>
          <view class="row__chevron" />
          <view class="row__rule" />
        </view>
        <view class="row" hover-class="row--pressed" :hover-stay-time="80" @click="startPractice('mock')">
          <text class="row__title">完整模考</text>
          <text class="row__value">12 MIN</text>
          <view class="row__chevron" />
          <view class="row__rule" />
        </view>
        <view class="row" hover-class="row--pressed" :hover-stay-time="80" @click="startReading">
          <text class="row__title">朗读打分</text>
          <text class="row__value">0–100</text>
          <view class="row__chevron" />
          <view class="row__rule" />
        </view>
        <view class="row" hover-class="row--pressed" :hover-stay-time="80" @click="startEnglish">
          <text class="row__title">英语口语</text>
          <text class="row__value">EN</text>
          <view class="row__chevron" />
          <view class="row__rule" />
        </view>
        <view class="row" hover-class="row--pressed" :hover-stay-time="80" @click="goTopics">
          <text class="row__title">题库</text>
          <text class="row__value">{{ topicCount ? `${topicCount} 题` : '—' }}</text>
          <view class="row__chevron" />
        </view>
      </view>

      <text class="foot">{{ footText }}</text>
    </view>

    <app-bottom-nav active="train" />
  </view>
</template>

<style lang="scss" scoped>
.cover {
  @include page-shell;
  padding-bottom: calc(200rpx + env(safe-area-inset-bottom));
}

.cover__inner {
  padding: $page-top $page-x 0;
}

/* 附录 C.20：浅底条而不是一行小字 —— 截图转发后也必须被看见。
   禁朱砂（不是错误/录音中/未达标）、禁 ink-900 反白条（调试标记不配最重的强调）。 */
.cover__preview {
  display: block;
  padding: $sp-2 $sp-4;
  background: $paper-200;
  margin-bottom: $sp-4;
  @include meta;
  color: $ink-600;
}

/* ---- label 行 ---- */
.top {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  min-height: 40rpx;
}

.top__label {
  @include label;
}

.top__meta {
  @include meta;
}

.top__link {
  font-family: $font-cn;
  font-size: $fs-caption;
  color: $ink-900;
  text-decoration: underline;
  text-underline-offset: 6rpx;
  text-decoration-thickness: 1px;
}

/* ---- 标题 ---- */
.h1 {
  display: block;
  margin-top: $sp-6;
  font-family: $font-cn;
  font-size: $fs-h1;
  font-weight: $fw-semibold;
  line-height: $lh-h1;
  letter-spacing: $ls-wide;
  color: $ink-900;
}

.lede {
  display: block;
  margin-top: $sp-3;
  font-family: $font-cn;
  font-size: $fs-body;
  line-height: $lh-body;
  color: $ink-600;
}

/* 分数摘要：当前 / 目标 / 差距。等宽数字对齐，避免刷新时数字跳动。 */
.cover__score {
  display: block;
  margin-top: $sp-3;
  @include meta;
  font-variant-numeric: tabular-nums;
  color: $ink-600;
}

/* ---- 今日建议 ---- */
.today {
  margin-top: $sp-2;
  padding-bottom: $sp-8;
}

.today__label {
  display: block;
  @include label;
  margin-bottom: $sp-3;
}

.today__title {
  display: block;
  font-family: $font-cn;
  font-size: $fs-h3;
  font-weight: $fw-semibold;
  line-height: $lh-h3;
  color: $ink-900;
}

.today__reason {
  display: block;
  margin-top: $sp-2;
  font-family: $font-cn;
  font-size: $fs-body-sm;
  line-height: $lh-body;
  color: $ink-600;
}

/* ---- 目录列表 ---- */
.rows__rule {
  @include hairline($border-hairline);
}

.rows {
  display: block;
}

.row {
  position: relative;
  display: flex;
  align-items: center;
  min-height: $row-min-h;
  padding: $sp-5 0;
}

.row--pressed {
  background-color: $paper-200;
}

.row__title {
  flex: 1;
  font-family: $font-cn;
  font-size: $fs-body;
  font-weight: $fw-regular;
  color: $ink-900;
  @include ellipsis;
}

.row__value {
  @include meta;
  flex-shrink: 0;
  margin-left: $sp-4;
  font-variant-numeric: tabular-nums;
}

.row__chevron {
  flex-shrink: 0;
  width: 16rpx;
  height: 16rpx;
  margin-left: $sp-3;
  border-right: 1px solid $ink-500;
  border-bottom: 1px solid $ink-500;
  transform: rotate(-45deg); /* 只有右+下描边、-45° 才是 V 形 */
}

.row__rule {
  @include hairline($border-subtle);
  position: absolute;
  left: 0;
  right: 0;
  bottom: 0;
}

/* ---- 页脚 ---- */
.foot {
  display: block;
  margin-top: $sp-8;
  font-family: $font-cn;
  font-size: $fs-caption;
  line-height: $lh-tight;
  color: $ink-500;
}

/* ---- 底部固定条 ---- */
.bar {
  position: fixed;
  left: 0;
  right: 0;
  bottom: 0;
  z-index: $z-bar;
  background-color: $bg-page;
  padding: $sp-5 $page-x;
  @include safe-bottom($sp-5);
}

.bar__cap {
  display: block;
  margin-top: $sp-3;
  text-align: center;
  font-family: $font-cn;
  font-size: $fs-caption;
  line-height: $lh-tight;
  color: $ink-600;
}
</style>

<style lang="scss" scoped>
/* 今日建议块：纸白 + 1px 描边，直角，无阴影（§5.1「可点击整块的卡片」）。
   首页零朱砂——这里只做「今天练什么」的引导，不是批改场景。 */
.focus-card {
  display: block;
  margin-top: $sp-7;
  padding: $sp-6;
  background: $paper-050;
  border: $border-default;
  border-radius: $r-0;
}

.focus-card__eyebrow {
  display: block;
  @include label;
}

.focus-card__title {
  display: block;
  margin-top: $sp-4;
  font-family: $font-cn;
  font-size: $fs-h3;
  font-weight: $fw-semibold;
  line-height: $lh-h3;
  color: $ink-900;
  max-width: $prose-max;
}

.focus-card__body {
  display: block;
  margin-top: $sp-3;
  font-family: $font-cn;
  font-size: $fs-body-sm;
  line-height: $lh-body;
  color: $ink-600;
  max-width: $prose-max;
}

.focus-card__action {
  display: block;
  margin-top: $sp-4;
  text-align: right;
  font-family: $font-cn;
  font-size: $fs-caption;
  font-weight: $fw-semibold;
  color: $ink-900;
}

/* ---- 菜单小标题 ---- */
.menu-head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  margin-top: $sp-8;
  margin-bottom: $sp-2;
}

.menu-head__title {
  font-family: $font-cn;
  font-size: $fs-h3;
  font-weight: $fw-semibold;
  color: $ink-900;
}

.menu-head__index {
  @include meta;
}

/* 练习清单顶部分节线（普通分区，不是双规则线） */
.rows {
  border-top: $border-default;
}
</style>
