<script setup lang="ts">
/**
 * 首页 · 口语训练中心（2026-12 UI 升级）
 *
 * 视觉：从「纸墨封面」换成「国际化语言学习平台」——
 * 浅灰蓝底 + 雅思蓝主色 + 四张浅色模式卡 + 一张学习状态卡 + 每日挑战。
 * 局部换肤，配色集中在 tokens.scss §15（$cover-*），不影响报告页 / 考试页。
 *
 * 功能一行没动（仍是最初的 IA）：
 * - 四个模式入口 → HOME_MODES，点击走 activation-guard 的 promptActivation 再跳转
 * - 考试日期 / 目标分 ← /ielts/prefs（本地缓存先渲染，后端异步覆盖）
 * - 当前分 / 累计天数 ← /ielts/records（只有已激活才读，未激活必然 403）
 *
 * 数字纪律：拿不到就显示 0，不编分数。唯一允许的默认值是「目标分 6.5」，
 * 因为它是需求指定的产品默认目标，不是用户成绩。
 */
import { computed, ref } from 'vue'
import { onLoad, onShow } from '@dcloudio/uni-app'
import { HOME_MODES, type HomeMode } from '../../config/features'
import { promptActivation } from '../../services/activation-guard'
import {
  daysToExam,
  ieltsApi,
  isPreviewRequest,
  loadPrefs,
  savePrefs,
  syncPrefs,
  type QuotaSnapshot,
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
const quotaSnapshot = ref<QuotaSnapshot | null>(null)
/** 累计练习天数：按成绩单 created_at 的日期去重 */
const daysPracticed = ref(0)

/** 产品默认目标分（用户没设过目标时用它，需求指定 6.5） */
const DEFAULT_TARGET = 6.5

const examDays = computed(() => daysToExam(examDate.value))

const targetLabel = computed(() => (targetBand.value ?? DEFAULT_TARGET).toFixed(1))

/** 学习进度：雅思 5.0 是多数考生的起点，按「起点 → 目标」的完成度折算，0–100 */
const progressPct = computed(() => {
  const target = targetBand.value ?? DEFAULT_TARGET
  if (currentBand.value == null) return 0
  if (target <= 5) return 100
  const pct = Math.round(((currentBand.value - 5) / (target - 5)) * 100)
  return Math.max(0, Math.min(100, pct))
})

const stats = computed(() => [
  { label: 'TARGET', value: targetLabel.value },
  { label: 'DAYS PRACTICED', value: String(daysPracticed.value) },
  { label: 'PROGRESS', value: `${progressPct.value}%` },
])

/** 每日挑战：后端按日期轮换给一套题；没激活 / 请求失败就用静态示例 */
type DailyTopic = { part: 1 | 2 | 3; question: string; scriptId: string }
const FALLBACK_DAILY: DailyTopic = {
  part: 2,
  question: 'Describe a place you would like to visit.',
  scriptId: '',
}
const daily = ref<DailyTopic>({ ...FALLBACK_DAILY })

/**
 * 页脚提示：未激活时把「现在能用什么」说清楚。
 *
 * 2026-12-02 起没有任何免费试用，所以这里不再报「还剩几次」，
 * 只有两种状态：已激活（不打扰）/ 未激活（一句话说明怎么才能用）。
 * 措辞刻意避开「购买 / 价格」——个人主体不能站内收费，出现这类字会被驳回。
 */
const footText = computed(() => {
  if (preview.value) return '示例数据，非真实成绩。'
  const snap = quotaSnapshot.value
  if (!snap) return '成绩仅用于练习参考，非官方考试成绩'
  if (snap.activated || snap.unlimited) return '成绩仅用于练习参考，非官方考试成绩'
  return '未激活 · 输入激活码后解锁全部训练。成绩仅用于练习参考'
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
  return '考试日期已过'
})

const load = async () => {
  // 先用本地缓存渲染，首屏不等网络
  const cached = loadPrefs()
  examDate.value = cached.exam_date || ''
  targetBand.value = cached.target_band ?? null

  // 偏好用后端覆盖本地缓存；不阻塞首屏（缓存已经渲染出来了）
  void syncPrefs().then((prefs) => {
    examDate.value = prefs.exam_date || ''
    targetBand.value = prefs.target_band ?? null
  })

  // 额度快照决定首页的两种状态（已激活 / 未激活），必须先拿到再决定要不要读记录：
  // 未激活读 /ielts/records 一定 403，那是一次必然失败的请求。
  try {
    quotaSnapshot.value = await ieltsApi.quota()
  } catch {
    /* 未登录/网络问题：首页照常显示，不弹错误 */
    quotaSnapshot.value = null
  }

  if (quotaSnapshot.value?.activated) {
    try {
      // 一次拿 50 条：既要最近一次分数，也要算累计练习天数（按日期去重）
      const res = await ieltsApi.records(50)
      const items = res.items || []
      currentBand.value = items[0]?.band ?? null
      const days = new Set(
        items.map((item) => String(item.created_at || '').slice(0, 10)).filter(Boolean),
      )
      daysPracticed.value = days.size
    } catch {
      currentBand.value = null
      daysPracticed.value = 0
    }

    try {
      const script = await ieltsApi.script({ mode: 'drill_p2' })
      const question = String(script.title || script.topic || '').trim()
      if (question) {
        daily.value = { part: 2, question, scriptId: script.script_id || '' }
      }
    } catch {
      daily.value = { ...FALLBACK_DAILY }
    }
  } else {
    currentBand.value = null
    daysPracticed.value = 0
    daily.value = { ...FALLBACK_DAILY }
  }

  if (__ENABLE_PREVIEW__ && preview.value) {
    // 仅视觉自检：示例数据，页面上有明确标记。
    // __ENABLE_PREVIEW__ 是构建期字面量，默认构建下整块被摇掉
    currentBand.value = 6.0
    targetBand.value = 6.5
    daysPracticed.value = 12
  }
}

const onPickDate = (e: any) => {
  const value = (e?.detail?.value as string) || ''
  if (!value) return
  examDate.value = value
  void savePrefs({ exam_date: value })
}

const goExam = (query: Record<string, string>) => {
  const qs = Object.entries(query)
    .map(([key, value]) => `${key}=${encodeURIComponent(value)}`)
    .join('&')
  uni.navigateTo({ url: qs ? `/pages/exam/exam?${qs}` : '/pages/exam/exam' })
}

/**
 * 模式入口：这里是全站唯一的「开始练」入口，也是激活闸的第一道。
 * 未激活 → 弹「需要激活」并引导去输激活码，**不跳转**；
 * 卡片本身仍然可见可点（点下去是提示，不是静默失效——静默失效用户会以为坏了）。
 * query 只拼有内容的键，没有 query 就不挂问号。
 */
const openMode = async (mode: HomeMode) => {
  if (!(await promptActivation())) return
  const query = Object.entries(mode.query || {})
    .map(([key, value]) => `${key}=${encodeURIComponent(value)}`)
    .join('&')
  uni.navigateTo({ url: query ? `${mode.url}?${query}` : mode.url })
}

/** 每日挑战：带上 script_id，进去就是这道题，不会被后端重新轮换掉 */
const openDaily = async () => {
  if (!(await promptActivation())) return
  goExam(daily.value.scriptId ? { mode: 'drill_p2', script: daily.value.scriptId } : { mode: 'drill_p2' })
}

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

      <!-- 品牌行：左边品牌，右边考试倒计时（没设日期时是设定入口） -->
      <view class="brand">
        <view class="brand__left">
          <view class="brand__dot" />
          <text class="brand__name">IELTS SPEAKING</text>
        </view>
        <view v-if="headMeta" class="brand__pill">
          <text class="brand__pill-text">{{ headMeta }}</text>
        </view>
        <picker v-else mode="date" :value="pickerValue" @change="onPickDate">
          <view class="brand__pill brand__pill--ghost">
            <text class="brand__pill-text">设定考试日期</text>
          </view>
        </picker>
      </view>

      <!-- 标题区 -->
      <view class="hero">
        <text class="hero__title">口语训练中心</text>
        <text class="hero__sub">Practice makes progress.</text>
      </view>

      <!-- 学习状态卡 -->
      <view class="ready">
        <view class="ready__top">
          <view class="ready__copy">
            <text class="ready__en">Ready to speak?</text>
            <text class="ready__sub">Your journey to IELTS {{ targetLabel }} starts here.</text>
          </view>

          <!-- 右侧插画：Band 徽标 + 声波。纯 view 拼，不引图片资源 -->
          <view class="art">
            <view class="art__circle">
              <text class="art__band">{{ targetLabel }}</text>
              <text class="art__cap">BAND</text>
            </view>
            <view class="art__waves">
              <view class="art__wave art__wave--1" />
              <view class="art__wave art__wave--2" />
              <view class="art__wave art__wave--3" />
            </view>
          </view>
        </view>

        <view class="ready__stats">
          <view
            v-for="(item, index) in stats"
            :key="item.label"
            class="stat"
            :class="{ 'stat--div': index > 0 }"
          >
            <text class="stat__label">{{ item.label }}</text>
            <text class="stat__value">{{ item.value }}</text>
          </view>
        </view>

        <view class="ready__bar">
          <view class="ready__bar-fill" :style="{ width: `${progressPct}%` }" />
        </view>
      </view>

      <!-- 模式入口 -->
      <view class="section-head">
        <view class="section-head__left">
          <text class="section-head__en">PRACTICE MODE</text>
          <text class="section-head__cn">四种练法，都在练英语</text>
        </view>
        <text class="section-head__hint">选一个开始</text>
      </view>

      <view class="modes">
        <view
          v-for="mode in HOME_MODES"
          :key="mode.key"
          class="mode"
          :class="`mode--${mode.theme}`"
          hover-class="mode--pressed"
          :hover-stay-time="80"
          @click="openMode(mode)"
        >
          <view class="mode__icon">
            <!-- 麦克风 -->
            <view v-if="mode.icon === 'mic'" class="ico">
              <view class="mic__body" />
              <view class="mic__arc" />
              <view class="mic__stem" />
              <view class="mic__base" />
            </view>
            <!-- 问答气泡：气泡里一个问号 -->
            <view v-else-if="mode.icon === 'qa'" class="ico">
              <view class="qa__bubble">
                <text class="qa__mark">?</text>
              </view>
              <view class="qa__tail" />
            </view>
            <!-- 聊天气泡 -->
            <view v-else-if="mode.icon === 'chat'" class="ico">
              <view class="chat__bubble">
                <view class="chat__dot" />
                <view class="chat__dot" />
                <view class="chat__dot" />
              </view>
            </view>
            <!-- 耳机 -->
            <view v-else class="ico">
              <view class="hp__band" />
              <view class="hp__pad hp__pad--l" />
              <view class="hp__pad hp__pad--r" />
            </view>
          </view>

          <text class="mode__label">{{ mode.label }}</text>
          <text class="mode__en">{{ mode.en }}</text>
          <text class="mode__desc">{{ mode.desc }}</text>

          <view class="mode__go">
            <text class="mode__go-text">开始练习</text>
            <view class="mode__go-arrow">
              <text class="mode__go-glyph">→</text>
            </view>
          </view>
        </view>
      </view>

      <!-- 每日挑战 -->
      <view class="section-head section-head--daily">
        <view class="section-head__left">
          <text class="section-head__en">DAILY CHALLENGE</text>
          <text class="section-head__cn">每日口语挑战</text>
        </view>
        <text class="section-head__hint">一天一道</text>
      </view>

      <view class="daily" hover-class="daily--pressed" :hover-stay-time="80" @click="openDaily">
        <view class="daily__body">
          <view class="daily__meta">
            <text class="daily__meta-text">IELTS SPEAKING</text>
            <view class="daily__sep" />
            <view class="daily__part">
              <text class="daily__part-text">PART {{ daily.part }}</text>
            </view>
          </view>
          <text class="daily__eyebrow">Today's Speaking Topic</text>
          <text class="daily__q">{{ daily.question }}</text>
        </view>

        <view class="daily__side">
          <!-- 题卡插画：一张淡蓝小卡 + 三条提示线 -->
          <view class="daily__cardart">
            <view class="daily__line daily__line--1" />
            <view class="daily__line daily__line--2" />
            <view class="daily__line daily__line--3" />
          </view>
          <view class="daily__go">
            <text class="daily__go-glyph">→</text>
          </view>
        </view>
      </view>

      <text class="foot">{{ footText }}</text>
    </view>

    <app-bottom-nav active="train" />
  </view>
</template>

<style lang="scss" scoped>
/* ============================================================
   首页换肤（局部）。颜色全部来自 tokens.scss §15 的 $cover-*。
   这里不再出现 $accent-*（朱砂）——首页不是批改场景。
   ============================================================ */
.cover {
  min-height: 100vh;
  background: $cover-bg;
  box-sizing: border-box;
  font-family: $font-cn;
  color: $cover-text;
  padding-bottom: calc(220rpx + env(safe-area-inset-bottom));
}

.cover__inner {
  padding: $page-top $page-x 0;
}

.cover__preview {
  display: block;
  padding: $sp-2 $sp-4;
  margin-bottom: $sp-4;
  border-radius: $r-1;
  background: rgba(40, 105, 165, 0.08);
  font-family: $font-meta;
  font-size: $fs-meta;
  letter-spacing: $ls-meta;
  color: $cover-blue;
}

/* ---- 品牌行 ---- */
.brand {
  display: flex;
  align-items: center;
  justify-content: space-between;
  min-height: 48rpx;
}

.brand__left {
  display: flex;
  align-items: center;
}

.brand__dot {
  width: 12rpx;
  height: 12rpx;
  border-radius: $r-full;
  background: $cover-blue;
  margin-right: $sp-2;
}

.brand__name {
  font-family: $font-en;
  font-size: $fs-label;
  font-weight: $fw-semibold;
  letter-spacing: 2rpx;
  color: $cover-text-2;
}

.brand__pill {
  display: flex;
  align-items: center;
  height: 44rpx;
  padding: 0 $sp-4;
  border-radius: $r-full;
  background: rgba(40, 105, 165, 0.08);
}

.brand__pill--ghost {
  background: transparent;
  border: 1px solid $cover-blue-line;
}

.brand__pill-text {
  font-family: $font-cn;
  font-size: $fs-caption;
  line-height: 1;
  color: $cover-blue;
}

/* ---- 标题区 ---- */
.hero {
  margin-top: $sp-6;
}

.hero__title {
  display: block;
  font-family: $font-cn;
  font-size: $fs-h1;
  font-weight: $fw-semibold;
  line-height: $lh-h1;
  letter-spacing: $ls-wide;
  color: $cover-text;
}

.hero__sub {
  display: block;
  margin-top: $sp-2;
  font-family: $font-en;
  font-size: $fs-body-sm;
  font-weight: $fw-regular;
  line-height: 1.5;
  letter-spacing: 0.2rpx;
  color: $cover-text-3;
}

/* ---- 学习状态卡 ---- */
.ready {
  margin-top: $sp-6;
  padding: $sp-6;
  border-radius: $cover-r-card;
  background: $cover-blue-soft;
  border: 1px solid rgba(40, 105, 165, 0.1);
}

.ready__top {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
}

.ready__copy {
  flex: 1;
  min-width: 0;
  padding-right: $sp-4;
}

.ready__en {
  display: block;
  font-family: $font-en;
  font-size: $fs-h2;
  font-weight: $fw-semibold;
  line-height: 1.25;
  letter-spacing: $ls-tight;
  color: $cover-text;
}

.ready__sub {
  display: block;
  margin-top: $sp-2;
  font-family: $font-en;
  font-size: $fs-caption;
  line-height: 1.6;
  color: $cover-text-2;
}

/* 插画：Band 徽标 + 三根声波 */
.art {
  position: relative;
  flex-shrink: 0;
  width: 148rpx;
  height: 148rpx;
}

.art__circle {
  position: absolute;
  right: 0;
  top: 0;
  width: 124rpx;
  height: 124rpx;
  border-radius: $r-full;
  background: $cover-white-72;
  border: 1px solid rgba(40, 105, 165, 0.14);
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
}

.art__band {
  font-family: $font-en;
  font-size: 40rpx;
  font-weight: $fw-semibold;
  line-height: 1.1;
  font-variant-numeric: tabular-nums;
  color: $cover-blue-deep;
}

.art__cap {
  margin-top: 2rpx;
  font-family: $font-en;
  font-size: $fs-label;
  font-weight: $fw-medium;
  line-height: 1;
  letter-spacing: 1.4rpx;
  color: $cover-text-3;
}

.art__waves {
  position: absolute;
  left: 0;
  bottom: 4rpx;
  height: 64rpx;
  display: flex;
  align-items: flex-end;
}

.art__wave {
  width: 8rpx;
  border-radius: $r-full;
  background: rgba(40, 105, 165, 0.42);
}

.art__wave + .art__wave {
  margin-left: 8rpx;
}

.art__wave--1 {
  height: 40%;
}

.art__wave--2 {
  height: 100%;
  background: rgba(40, 105, 165, 0.6);
}

.art__wave--3 {
  height: 66%;
}

/* 三项读数 */
.ready__stats {
  display: flex;
  align-items: stretch;
  margin-top: $sp-6;
}

.stat {
  flex: 1;
  min-width: 0;
}

.stat--div {
  border-left: 1px solid $cover-blue-line;
  padding-left: $sp-4;
}

.stat__label {
  display: block;
  font-family: $font-en;
  font-size: $fs-label;
  font-weight: $fw-medium;
  line-height: 1.3;
  letter-spacing: 0.6rpx;
  color: rgba(32, 54, 75, 0.45);
  white-space: nowrap;
}

.stat__value {
  display: block;
  margin-top: $sp-2;
  font-family: $font-en;
  font-size: $fs-h2;
  font-weight: $fw-semibold;
  line-height: 1.1;
  font-variant-numeric: tabular-nums;
  letter-spacing: $ls-tight;
  color: $cover-text;
}

.ready__bar {
  margin-top: $sp-5;
  height: 8rpx;
  border-radius: $r-full;
  background: rgba(40, 105, 165, 0.14);
  overflow: hidden;
}

.ready__bar-fill {
  height: 100%;
  border-radius: $r-full;
  background: $cover-blue;
  transition: width $dur-slow $ease-out;
}

/* ---- 分区标题 ---- */
.section-head {
  display: flex;
  align-items: flex-end;
  justify-content: space-between;
  margin-top: $sp-8;
  margin-bottom: $sp-5;
}

.section-head--daily {
  margin-top: $sp-8;
}

.section-head__en {
  display: block;
  font-family: $font-en;
  font-size: $fs-label;
  font-weight: $fw-semibold;
  line-height: 1.3;
  letter-spacing: 1.6rpx;
  color: $cover-text-3;
}

.section-head__cn {
  display: block;
  margin-top: $sp-1;
  font-family: $font-cn;
  font-size: $fs-body;
  font-weight: $fw-semibold;
  line-height: 1.4;
  color: $cover-text;
}

.section-head__hint {
  font-family: $font-cn;
  font-size: $fs-caption;
  color: $cover-text-3;
}

/* ---- 模式卡（两列） ---- */
.modes {
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
}

.mode {
  width: calc(50% - 16rpx);
  margin-bottom: $sp-6;
  padding: $sp-5;
  border-radius: $cover-r-card;
  border: 1px solid transparent;
  box-shadow: $cover-shadow;
  display: flex;
  flex-direction: column;
  transition: transform $dur-fast $ease-out, box-shadow $dur-fast $ease-out;
}

.mode--blue {
  background: $cover-tint-blue;
  border-color: rgba(40, 105, 165, 0.1);
}

.mode--orange {
  background: $cover-tint-orange;
  border-color: rgba(196, 110, 59, 0.12);
}

.mode--green {
  background: $cover-tint-green;
  border-color: rgba(54, 131, 101, 0.12);
}

.mode--purple {
  background: $cover-tint-purple;
  border-color: rgba(128, 100, 179, 0.12);
}

.mode--pressed {
  transform: translateY(2rpx) scale(0.99);
  box-shadow: 0 4rpx 12rpx rgba(32, 54, 75, 0.06);
}

.mode__icon {
  width: 72rpx;
  height: 72rpx;
  border-radius: $cover-r-tile;
  background: $cover-white-72;
  display: flex;
  align-items: center;
  justify-content: center;
}

.mode--blue .mode__icon { color: $cover-ink-blue; }
.mode--orange .mode__icon { color: $cover-ink-orange; }
.mode--green .mode__icon { color: $cover-ink-green; }
.mode--purple .mode__icon { color: $cover-ink-purple; }

.mode__label {
  display: block;
  margin-top: $sp-4;
  font-family: $font-cn;
  font-size: $fs-body;
  font-weight: $fw-semibold;
  line-height: 1.35;
  color: $cover-text;
}

.mode--blue .mode__en { color: $cover-ink-blue; }
.mode--orange .mode__en { color: $cover-ink-orange; }
.mode--green .mode__en { color: $cover-ink-green; }
.mode--purple .mode__en { color: $cover-ink-purple; }

.mode__en {
  display: block;
  margin-top: $sp-1;
  font-family: $font-en;
  font-size: $fs-label;
  font-weight: $fw-semibold;
  line-height: 1.4;
  letter-spacing: 0.8rpx;
}

.mode__desc {
  display: block;
  margin-top: $sp-3;
  font-family: $font-cn;
  font-size: $fs-caption;
  line-height: 1.7;
  color: $cover-text-2;
}

.mode__go {
  margin-top: auto;
  padding-top: $sp-5;
  display: flex;
  align-items: center;
  justify-content: space-between;
}

.mode__go-text {
  font-family: $font-cn;
  font-size: $fs-caption;
  color: $cover-text-2;
}

.mode__go-arrow {
  width: 44rpx;
  height: 44rpx;
  border-radius: $r-full;
  display: flex;
  align-items: center;
  justify-content: center;
  background: rgba(255, 255, 255, 0.85);
}

.mode__go-glyph {
  font-family: $font-en;
  font-size: $fs-body-sm;
  line-height: 1;
  color: currentColor;
}

.mode--blue .mode__go-glyph { color: $cover-ink-blue; }
.mode--orange .mode__go-glyph { color: $cover-ink-orange; }
.mode--green .mode__go-glyph { color: $cover-ink-green; }
.mode--purple .mode__go-glyph { color: $cover-ink-purple; }

/* ---- 图标（纯 view 拼，几何风格；几何用百分比，桌面档只改 .ico 尺寸与描边） ---- */
.ico {
  position: relative;
  width: 44rpx;
  height: 44rpx;
}

/* 麦克风：胶囊 + U 形弧 + 立杆 + 底座 */
.mic__body {
  position: absolute;
  left: 50%;
  top: 6%;
  width: 26%;
  height: 48%;
  margin-left: -13%;
  border-radius: $r-full;
  background: currentColor;
}

.mic__arc {
  position: absolute;
  left: 21%;
  top: 42%;
  width: 58%;
  height: 32%;
  border: 3rpx solid currentColor;
  border-top-color: transparent;
  border-radius: 0 0 50% 50% / 0 0 60% 60%;
  box-sizing: border-box;
}

.mic__stem {
  position: absolute;
  left: 50%;
  top: 74%;
  width: 3rpx;
  height: 16%;
  margin-left: -1.5rpx;
  background: currentColor;
}

.mic__base {
  position: absolute;
  left: 36%;
  bottom: 2%;
  width: 28%;
  height: 3rpx;
  border-radius: $r-full;
  background: currentColor;
}

/* 问答：一个带尾巴的气泡 + 问号（问号是文字节点，比画两笔更清楚） */
.qa__bubble {
  position: absolute;
  left: 3%;
  top: 6%;
  width: 94%;
  height: 64%;
  border: 3rpx solid currentColor;
  border-radius: 8rpx;
  box-sizing: border-box;
  display: flex;
  align-items: center;
  justify-content: center;
}

.qa__mark {
  font-family: $font-en;
  font-size: 22rpx;
  font-weight: $fw-semibold;
  line-height: 1;
  color: currentColor;
}

/* 尾巴：一个只留两条边的旋转方块，看起来就是气泡左下角的尖角 */
.qa__tail {
  position: absolute;
  left: 20%;
  bottom: 20%;
  width: 14%;
  height: 14%;
  border-left: 3rpx solid currentColor;
  border-bottom: 3rpx solid currentColor;
  transform: rotate(45deg);
}

/* 聊天：圆角气泡 + 三个点 */
.chat__bubble {
  position: absolute;
  left: 3%;
  top: 11%;
  width: 94%;
  height: 64%;
  border: 3rpx solid currentColor;
  border-radius: 20%;
  box-sizing: border-box;
  display: flex;
  align-items: center;
  justify-content: center;
}

.chat__dot {
  width: 6rpx;
  height: 6rpx;
  border-radius: $r-full;
  background: currentColor;
}

.chat__dot + .chat__dot {
  margin-left: 5rpx;
}

/* 耳机：头梁 + 两个耳罩 */
.hp__band {
  position: absolute;
  left: 9%;
  top: 6%;
  width: 82%;
  height: 50%;
  border: 3rpx solid currentColor;
  border-bottom: none;
  border-radius: 50% 50% 0 0 / 100% 100% 0 0;
  box-sizing: border-box;
}

.hp__pad {
  position: absolute;
  bottom: 5%;
  width: 17%;
  height: 36%;
  border-radius: $r-full;
  background: currentColor;
}

.hp__pad--l { left: 1%; }
.hp__pad--r { right: 1%; }

/* ---- 每日挑战 ---- */
.daily {
  display: flex;
  align-items: stretch;
  padding: $sp-6;
  border-radius: $cover-r-card;
  background: $paper-000;
  border: 1px solid $cover-line;
  box-shadow: $cover-shadow;
  transition: transform $dur-fast $ease-out, box-shadow $dur-fast $ease-out;
}

.daily--pressed {
  transform: translateY(2rpx);
  box-shadow: 0 4rpx 12rpx rgba(32, 54, 75, 0.06);
}

.daily__body {
  flex: 1;
  min-width: 0;
}

.daily__meta {
  display: flex;
  align-items: center;
}

.daily__meta-text {
  font-family: $font-en;
  font-size: $fs-label;
  font-weight: $fw-medium;
  letter-spacing: 0.8rpx;
  color: $cover-text-3;
}

.daily__sep {
  width: 6rpx;
  height: 6rpx;
  border-radius: $r-full;
  background: $cover-line;
  margin: 0 $sp-2;
}

.daily__part {
  padding: 0 $sp-2;
  height: 32rpx;
  border-radius: $r-1;
  background: $cover-blue-soft;
  display: flex;
  align-items: center;
}

.daily__part-text {
  font-family: $font-en;
  font-size: $fs-label;
  font-weight: $fw-semibold;
  line-height: 1;
  letter-spacing: 0.6rpx;
  color: $cover-blue;
}

.daily__eyebrow {
  display: block;
  margin-top: $sp-4;
  font-family: $font-cn;
  font-size: $fs-caption;
  line-height: 1.4;
  color: $cover-text-2;
}

.daily__q {
  display: block;
  margin-top: $sp-2;
  font-family: $font-en;
  font-size: $fs-h3;
  font-weight: $fw-semibold;
  line-height: 1.45;
  letter-spacing: $ls-tight;
  color: $cover-text;
}

.daily__side {
  flex-shrink: 0;
  margin-left: $sp-4;
  display: flex;
  flex-direction: column;
  align-items: flex-end;
  justify-content: space-between;
}

/* 题卡插画 */
.daily__cardart {
  width: 92rpx;
  height: 108rpx;
  padding: $sp-3 $sp-2;
  border-radius: $r-2;
  background: $cover-blue-soft;
  border: 1px solid rgba(40, 105, 165, 0.12);
  box-sizing: border-box;
  transform: rotate(-4deg);
}

.daily__line {
  height: 6rpx;
  border-radius: $r-full;
  background: rgba(40, 105, 165, 0.26);
}

.daily__line--1 { width: 100%; }
.daily__line--2 { width: 66%; margin-top: 10rpx; }
.daily__line--3 { width: 84%; margin-top: 10rpx; }

.daily__go {
  width: 52rpx;
  height: 52rpx;
  border-radius: $r-full;
  background: $cover-blue;
  display: flex;
  align-items: center;
  justify-content: center;
}

.daily__go-glyph {
  font-family: $font-en;
  font-size: $fs-body-sm;
  line-height: 1;
  color: #FFFFFF;
}

/* ---- 页脚 ---- */
.foot {
  display: block;
  margin-top: $sp-6;
  font-family: $font-cn;
  font-size: $fs-caption;
  line-height: $lh-tight;
  color: $cover-text-3;
}

/* ---- 桌面档（H5）----
   rpx 在 H5 按视口宽度换算，1440 宽下 1rpx≈1.92px，直接用会把整页吹大。
   这里把内容区限到 1200px，并把字号/间距/图标统一换成 px。
   小程序端视口永远 < 900px，整块不会被命中。 */
@media (min-width: 680px) {
  .cover {
    padding-bottom: 130px;
  }

  .cover__inner {
    max-width: 1200px;
    margin: 0 auto;
    padding: 40px 48px 0;
  }

  .brand__name {
    font-size: 13px;
    letter-spacing: 2.4px;
  }

  .brand__dot {
    width: 8px;
    height: 8px;
    margin-right: 8px;
  }

  .brand__pill {
    height: 32px;
    padding: 0 14px;
  }

  .brand__pill-text {
    font-size: 13px;
  }

  .hero {
    margin-top: 30px;
  }

  .hero__title {
    font-size: 40px;
    line-height: 1.25;
  }

  .hero__sub {
    margin-top: 8px;
    font-size: 16px;
  }

  .ready {
    margin-top: 26px;
    padding: 30px 34px;
    border-radius: 20px;
  }

  .ready__en {
    font-size: 30px;
  }

  .ready__sub {
    margin-top: 8px;
    font-size: 14px;
  }

  .ready__copy {
    padding-right: 24px;
  }

  .art {
    width: 112px;
    height: 112px;
  }

  .art__circle {
    width: 96px;
    height: 96px;
  }

  .art__band {
    font-size: 30px;
  }

  .art__cap {
    font-size: 10px;
    letter-spacing: 2px;
  }

  .art__waves {
    height: 50px;
    bottom: 2px;
  }

  .art__wave {
    width: 6px;
  }

  .art__wave + .art__wave {
    margin-left: 6px;
  }

  .ready__stats {
    margin-top: 26px;
  }

  .stat--div {
    padding-left: 24px;
  }

  .stat__label {
    font-size: 10px;
    letter-spacing: 1px;
  }

  .stat__value {
    margin-top: 6px;
    font-size: 28px;
  }

  .ready__bar {
    margin-top: 18px;
    height: 6px;
  }

  .section-head {
    margin-top: 46px;
    margin-bottom: 18px;
  }

  .section-head__en {
    font-size: 11px;
    letter-spacing: 2.4px;
  }

  .section-head__cn {
    margin-top: 4px;
    font-size: 18px;
  }

  .section-head__hint {
    font-size: 13px;
  }

  .mode {
    width: calc(50% - 10px);
    margin-bottom: 20px;
    padding: 24px;
    border-radius: 18px;
    /* 桌面卡片变宽后，竖排会让下半张卡空着，改成「图标在左、文字在右」的横向结构 */
    display: grid;
    grid-template-columns: 52px minmax(0, 1fr);
    grid-template-areas:
      "icon label"
      "icon en"
      "desc desc"
      "go go";
    align-items: center;
    column-gap: 16px;
    row-gap: 0;
  }

  .mode__icon {
    grid-area: icon;
    width: 52px;
    height: 52px;
    border-radius: 14px;
  }

  .ico {
    width: 28px;
    height: 28px;
  }

  .mic__arc,
  .qa__bubble,
  .chat__bubble,
  .hp__band {
    border-width: 2px;
  }

  .mic__stem {
    width: 2px;
    margin-left: -1px;
  }

  .mic__base {
    height: 2px;
  }

  .qa__tail {
    border-width: 2px;
  }

  .qa__mark {
    font-size: 14px;
  }

  .chat__dot {
    width: 4px;
    height: 4px;
  }

  .chat__dot + .chat__dot {
    margin-left: 3px;
  }

  .mode__label {
    grid-area: label;
    align-self: end;
    margin-top: 0;
    font-size: 19px;
  }

  .mode__en {
    grid-area: en;
    align-self: start;
    margin-top: 2px;
    font-size: 10px;
    letter-spacing: 1.2px;
  }

  .mode__desc {
    grid-area: desc;
    margin-top: 16px;
    font-size: 13px;
    line-height: 1.65;
  }

  .mode__go {
    grid-area: go;
    padding-top: 18px;
    /* 桌面卡片很宽，space-between 会把「开始练习」甩到左边、箭头留在右边，
       两者读不成一个入口，所以贴在一起放 */
    justify-content: flex-start;
  }

  .mode__go-text {
    font-size: 13px;
  }

  .mode__go-arrow {
    width: 30px;
    height: 30px;
    margin-left: 8px;
  }

  .mode__go-glyph {
    font-size: 15px;
  }

  .daily {
    padding: 26px 28px;
    border-radius: 18px;
  }

  .daily__meta-text,
  .daily__part-text {
    font-size: 10px;
  }

  .daily__part {
    height: 20px;
    padding: 0 6px;
    border-radius: 4px;
  }

  .daily__sep {
    width: 4px;
    height: 4px;
    margin: 0 8px;
  }

  .daily__eyebrow {
    margin-top: 14px;
    font-size: 13px;
  }

  .daily__q {
    margin-top: 6px;
    font-size: 22px;
  }

  .daily__side {
    margin-left: 24px;
  }

  .daily__cardart {
    width: 62px;
    height: 74px;
    padding: 10px 8px;
    border-radius: 8px;
  }

  .daily__line {
    height: 4px;
  }

  .daily__line--2,
  .daily__line--3 {
    margin-top: 8px;
  }

  .daily__go {
    width: 36px;
    height: 36px;
  }

  .daily__go-glyph {
    font-size: 15px;
  }

  .foot {
    margin-top: 24px;
    font-size: 12px;
  }
}

/* 悬停：只在真正支持 hover 的设备上生效（H5 桌面），小程序端不命中 */
@media (hover: hover) and (min-width: 680px) {
  .mode:hover {
    transform: translateY(-4px);
    box-shadow: $cover-shadow-hover;
  }

  .daily:hover {
    transform: translateY(-3px);
    box-shadow: $cover-shadow-hover;
  }
}
</style>
