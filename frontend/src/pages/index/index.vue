<script setup lang="ts">
/**
 * 首页 · Cover 骨架（IA §7.1）
 *
 * 一屏只有一个实心墨色块：底部固定主按钮。目录列表是文字行，不是按钮。
 * 全屏只有一处双规则线（分数对照块），且**零朱砂**——首页不是批改场景。
 *
 * 数据现状：后端还没有 band 分数（B1/B2 未排期），所以「当前分」拿不到就不显示数字，
 * 走「尚未测过」空状态（IA §7.3）。带 `?preview=1` 时载入显式示例数据，仅用于视觉自检。
 */
import { computed, ref } from 'vue'
import { onLoad, onShow } from '@dcloudio/uni-app'
import { activationApi } from '../../services/activation-api'
import { practiceApi } from '../../services/practice-api'
import {
  daysToExam,
  fmtClock,
  isPreviewRequest,
  loadPrefs,
  quotaFromUsed,
  savePrefs,
  type DrillMode,
} from '../../services/ielts-api'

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
const usedCount = ref(0)
const needActivation = ref(false)
const recordsCount = ref<number | null>(null)
const lastAt = ref('')
const lastDur = ref('')

const examDays = computed(() => daysToExam(examDate.value))
const quota = computed(() => quotaFromUsed(usedCount.value))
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

const noteText = computed(() => {
  if (currentBand.value == null) return ''
  const gap = targetBand.value != null ? `差 ${(targetBand.value - currentBand.value).toFixed(1)}` : ''
  return gap
})

// TODO(backend): B5/B6 今日建议要由「最近最弱维度 + 未练过话题」生成；
// 现在只能给出默认脚本 + 本机最近一次练习时间作为依据。
const todayTitle = computed(() => '今天练 Part 2')
const todayReason = computed(() => {
  if (lastAt.value) return `上次练习 ${lastAt.value}${lastDur.value ? ` · ${lastDur.value}` : ''}`
  return '先做一次快练，约 4 分钟'
})

const showQuota = computed(() => needActivation.value || preview.value)
const quotaCaption = computed(() =>
  quota.value.left <= 1 ? '这是最后一次体验练习。' : `本次为体验练习 · 还剩 ${quota.value.left} 次`,
)

const load = async () => {
  const prefs = loadPrefs()
  examDate.value = prefs.exam_date || ''
  targetBand.value = prefs.target_band ?? 7.0 // TODO(settings-page): 目标分由设置页写入，先给 7.0 作展示默认值

  try {
    const status = await activationApi.me()
    needActivation.value = !!status.activation_required
  } catch {
    // 静默：未登录/网络失败时首页仍可用，不弹错误（首页不该被鉴权噪音打断）
    needActivation.value = false
  }

  try {
    const res = await practiceApi.records('all')
    const items = res.items || []
    recordsCount.value = items.length
    usedCount.value = items.length
    if (items[0]) {
      lastAt.value = (items[0].created_at || '').slice(5, 10)
      lastDur.value = fmtClock(items[0].duration_sec)
    }
  } catch {
    // 未激活时 records 会 403 —— 这是预期行为，不当错误处理
    recordsCount.value = null
  }

  if (__ENABLE_PREVIEW__ && preview.value) {
    // 仅视觉自检：示例数据，页面上有明确标记。
    // __ENABLE_PREVIEW__ 是构建期字面量，默认构建下整块被摇掉
    currentBand.value = 6.5
    targetBand.value = 7.0
    usedCount.value = 1
    needActivation.value = true
    recordsCount.value = 17
    lastAt.value = '03-14'
    lastDur.value = '3:52'
  }
}

const onPickDate = (e: any) => {
  const value = (e?.detail?.value as string) || ''
  if (!value) return
  examDate.value = value
  savePrefs({ exam_date: value })
}

/**
 * 模考与快练都进同一个页面，由 mode 驱动阶段脚本（IA §5.1「同一状态机」）。
 * 不再经过 seedPracticeTask：那是中文口才训练的任务落地，与雅思题面无关。
 */
const startPractice = (mode: DrillMode) => {
  uni.navigateTo({ url: `/pages/exam/exam?mode=${mode}` })
}

/** 朗读打分（0–100 连续量，与雅思 band 是两套量纲，不给来源标签） */
const startReading = () => uni.navigateTo({ url: '/pages/reading/reading' })

const goRecords = () => uni.navigateTo({ url: '/pages/practice-history/practice-history' })
const goTopics = () =>
  uni.showToast({ title: '题库将在下一批开放', icon: 'none' }) // TODO(next-batch): /pages/topics/topics

onLoad((options: any) => {
  // 构建开关 + 显式参数双条件，缺一不可（见 ielts-api.ts 的 PREVIEW_ENABLED 说明）
  preview.value = isPreviewRequest(options)
})
onShow(() => load())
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

      <view class="focus-card" @click="startPractice('drill_p2')">
        <text class="focus-card__eyebrow">TODAY · 4 MIN</text>
        <text class="focus-card__title">今天，只练一件事</text>
        <text class="focus-card__body">把一个想法讲完整，比追求更多更有效。</text>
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
        <view class="row" hover-class="row--pressed" :hover-stay-time="80" @click="goTopics">
          <text class="row__title">自由表达</text>
          <text class="row__value">AI</text>
          <view class="row__chevron" />
        </view>
      </view>

      <text class="foot">成绩仅用于练习参考，非官方考试成绩</text>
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
/* 晴页：蓝灰底 + 橙色动作点 + 编辑式分栏 */
.cover { background: #EAF2F7; color: #243447; padding-bottom: calc(300rpx + env(safe-area-inset-bottom)); }
.cover__inner { padding-top: 72rpx; }
.top__label, .today__label { color: #F28B62; }
.top__meta, .top__link, .lede, .today__reason, .foot { color: #6E8293; }
.h1, .today__title, .row__title { color: #243447; }
.rows__rule, .row__rule { background: #D9E4EA; }
.row__value { color: #6E8293; }
.row--pressed { background: #DCE9F0; }
.row__chevron { border-color: #6E8293; }
.bar { bottom: calc(112rpx + env(safe-area-inset-bottom)); padding: 22rpx 40rpx; background: #EAF2F7; }
.bar__cap { color: #6E8293; }
.focus-card { position: relative; min-height: 178rpx; margin-top: 44rpx; padding: 42rpx 44rpx 34rpx; border-radius: 8rpx 30rpx 8rpx 30rpx; background: #FFFFFF; box-shadow: 18rpx 18rpx 0 #F4D58D; }
.focus-card__eyebrow { display: block; font-family: $font-en; font-size: 20rpx; letter-spacing: 2rpx; color: #F28B62; }
.focus-card__title { display: block; max-width: 430rpx; margin-top: 22rpx; font-family: $font-cn; font-size: 40rpx; line-height: 1.25; font-weight: $fw-semibold; color: #243447; }
.focus-card__body { display: block; max-width: 430rpx; margin-top: 18rpx; font-family: $font-cn; font-size: 24rpx; line-height: 1.65; color: #6E8293; }
.focus-card__action { display: block; margin-top: 22rpx; text-align: right; font-family: $font-cn; font-size: 25rpx; font-weight: $fw-semibold; color: #F28B62; }
.menu-head { display: flex; align-items: center; justify-content: space-between; margin: 50rpx 0 12rpx; }
.menu-head__title { font-family: $font-cn; font-size: 32rpx; font-weight: $fw-semibold; color: #243447; }
.menu-head__index { font-family: $font-en; font-size: 21rpx; letter-spacing: 1rpx; color: #6E8293; }
.rows { background: #FFFFFF; border-left: 4rpx solid #8CC6E8; padding: 0 28rpx; }
.row { min-height: 100rpx; padding: 24rpx 0; }
.row__title { font-size: 28rpx; }
.row__value { font-size: 20rpx; }
.row__rule { background: #D9E4EA; }
.foot { margin-top: 48rpx; text-align: center; }
</style>
