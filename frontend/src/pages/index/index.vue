<script setup lang="ts">
/**
 * 首页 · 口语训练中心（2026-12 视觉重构，对齐设计参考图）
 *
 * 视觉：浅灰蓝底 + 雅思蓝主色 + 插画（麦克风 / 气泡 / 耳机 / 书本 / 题卡）。
 * 插画是 PNG（`static/illustrations/`），源文件在 `docs/art/build_illustrations.mjs`，
 * 因为微信小程序 <image> 对 SVG 支持不稳，统一在构建前渲染成 3 倍图。
 *
 * 功能一行没动（仍是最初的信息架构）：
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
  return '考试已过'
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
    <view class="glow" />

    <view class="cover__inner">
      <text v-if="preview" class="note">PREVIEW · 示例数据，非真实成绩</text>

      <!-- 品牌行：左边品牌，右边考试倒计时（没设日期时是设定入口） -->
      <view class="brand">
        <view class="brand__left">
          <view class="brand__dot" />
          <text class="brand__name">IELTS SPEAKING</text>
        </view>
        <view v-if="headMeta" class="pill">
          <image class="pill__ico" src="/static/illustrations/icon-calendar.png" mode="aspectFit" />
          <text class="pill__t">{{ headMeta }}</text>
        </view>
        <picker v-else mode="date" :value="pickerValue" @change="onPickDate">
          <view class="pill">
            <image class="pill__ico" src="/static/illustrations/icon-calendar.png" mode="aspectFit" />
            <text class="pill__t">设置考试日期</text>
          </view>
        </picker>
      </view>

      <!-- 标题区 -->
      <text class="page-title">口语训练中心</text>
      <text class="page-sub">Practice makes progress.</text>

      <!-- 学习状态卡 -->
      <view class="hero">
        <view class="hero__main">
          <text class="hero__title">Ready to speak!</text>
          <text class="hero__sub">Your journey to IELTS {{ targetLabel }} starts here.</text>

          <view class="hero__stats">
            <view
              v-for="(item, index) in stats"
              :key="item.label"
              class="stat"
              :class="{ 'stat--div': index > 0 }"
            >
              <text class="stat__k">{{ item.label }}</text>
              <text class="stat__v">{{ item.value }}</text>
            </view>
          </view>

          <view class="hero__bar">
            <view class="hero__bar-fill" :style="{ width: `${progressPct}%` }" />
          </view>
        </view>

        <view class="hero__visual">
          <view class="band">
            <image class="band__ring" src="/static/illustrations/band-ring.png" mode="aspectFit" />
            <view class="band__txt">
              <text class="band__k">IELTS</text>
              <text class="band__k2">Band Score</text>
              <text class="band__v">{{ targetLabel }}</text>
            </view>
          </view>
          <image class="hero__art" src="/static/illustrations/hero-art.png" mode="widthFix" />
        </view>
      </view>

      <!-- 四种练习模式 -->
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
          <image class="mode__art" :src="mode.art" mode="aspectFit" />
          <view class="mode__txt">
            <text class="mode__title">{{ mode.label }}</text>
            <text class="mode__en">{{ mode.en }}</text>
            <text class="mode__desc">{{ mode.desc }}</text>
          </view>
          <view class="mode__arrow">
            <text class="mode__arrow-g">→</text>
          </view>
        </view>
      </view>

      <!-- 每日口语挑战 -->
      <view class="daily">
        <view class="daily__tab">
          <text class="daily__tab-t">DAILY CHALLENGE</text>
        </view>

        <view class="daily__card" hover-class="daily--pressed" :hover-stay-time="80" @click="openDaily">
          <view class="daily__main">
            <view class="daily__tags">
              <view class="tag">
                <text class="tag__t">IELTS SPEAKING</text>
              </view>
              <view class="tag tag--blue">
                <text class="tag__t tag__t--blue">PART {{ daily.part }}</text>
              </view>
            </view>
            <text class="daily__q">{{ daily.question }}</text>
            <text class="daily__meta">Today's Speaking Topic · Part {{ daily.part }}</text>
          </view>

          <image class="daily__art" src="/static/illustrations/daily-art.png" mode="aspectFit" />

          <view class="daily__cta">
            <text class="daily__cta-t">开始练习</text>
            <text class="daily__cta-a">→</text>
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
   这里不出现 $accent-*（朱砂）——首页不是批改场景。
   移动档用 rpx，≥680px 的桌面档用 px 覆盖（H5 的 rpx 按视口换算，
   1440 宽下 1rpx≈1.92px，不覆盖会把整页吹大两倍）。
   ============================================================ */
.cover {
  position: relative;
  min-height: 100vh;
  background: $cover-bg;
  box-sizing: border-box;
  font-family: $font-cn;
  color: $cover-text;
  padding-bottom: calc(200rpx + env(safe-area-inset-bottom));
  overflow: hidden;
}

/* 右上角柔光：参考图里那块大圆，纯装饰，不参与布局 */
.glow {
  position: absolute;
  top: -260rpx;
  right: -220rpx;
  width: 900rpx;
  height: 900rpx;
  border-radius: $r-full;
  background: radial-gradient(circle at 50% 50%, rgba(196, 222, 250, 0.55), rgba(244, 247, 250, 0) 68%);
  pointer-events: none;
}

.cover__inner {
  position: relative;
  padding: $page-top $page-x 0;
}

.note {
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
  width: 14rpx;
  height: 14rpx;
  border-radius: $r-full;
  background: $cover-blue;
  margin-right: $sp-2;
}

.brand__name {
  font-family: $font-en;
  font-size: $fs-label;
  font-weight: $fw-semibold;
  letter-spacing: 2rpx;
  color: #587690;
}

.pill {
  display: flex;
  align-items: center;
  height: 46rpx;
  padding: 0 $sp-3;
  border-radius: $r-full;
  background: rgba(226, 235, 245, 0.75);
}

.pill__ico {
  width: 24rpx;
  height: 24rpx;
  margin-right: 6rpx;
}

.pill__t {
  font-family: $font-cn;
  font-size: $fs-caption;
  line-height: 1;
  color: #5B7183;
}

/* ---- 标题区 ---- */
.page-title {
  display: block;
  margin-top: $sp-4;
  font-family: $font-cn;
  font-size: 46rpx;
  font-weight: $fw-semibold;
  line-height: 1.22;
  letter-spacing: $ls-wide;
  color: $cover-text;
}

.page-sub {
  display: block;
  margin-top: 4rpx;
  font-family: $font-en;
  font-size: $fs-body-sm;
  line-height: 1.4;
  color: $cover-text-2;
}

/* ---- 学习状态卡 ---- */
.hero {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-start;
  margin-top: $sp-4;
  padding: $sp-5 $sp-5 $sp-4;
  border-radius: $cover-r-card;
  background: $cover-grad-hero;
  overflow: hidden;
}

.hero__main {
  flex: 1 1 100%;
  width: 100%;
  min-width: 0;
}

.hero__title {
  display: block;
  font-family: $font-en;
  font-size: 42rpx;
  font-weight: $fw-semibold;
  line-height: 1.2;
  letter-spacing: $ls-tight;
  color: $cover-text;
}

.hero__sub {
  display: block;
  margin-top: 4rpx;
  font-family: $font-en;
  font-size: $fs-caption;
  line-height: 1.5;
  color: $cover-text-2;
}

.hero__stats {
  display: flex;
  align-items: stretch;
  margin-top: $sp-4;
}

.stat {
  flex: 1;
  min-width: 0;
}

.stat--div {
  border-left: 1px solid rgba(40, 105, 165, 0.18);
  padding-left: $sp-4;
  margin-left: $sp-4;
}

.stat__k {
  display: block;
  font-family: $font-en;
  font-size: $fs-label;
  font-weight: $fw-medium;
  line-height: 1.3;
  letter-spacing: 0.8rpx;
  color: #7D93A8;
  white-space: nowrap;
}

.stat__v {
  display: block;
  margin-top: 2rpx;
  font-family: $font-en;
  font-size: 36rpx;
  font-weight: $fw-semibold;
  line-height: 1.1;
  font-variant-numeric: tabular-nums;
  letter-spacing: $ls-tight;
  color: $cover-text;
}

.hero__bar {
  margin-top: $sp-4;
  height: 10rpx;
  border-radius: $r-full;
  background: rgba(40, 105, 165, 0.16);
  overflow: hidden;
}

.hero__bar-fill {
  height: 100%;
  border-radius: $r-full;
  background: $cover-blue;
  transition: width $dur-slow $ease-out;
}

/* 右侧：Band 圆环 + 主插画 */
/* 手机上「环 + 插画」整体换到第二行、靠右；桌面档再浮到右上 */
.hero__visual {
  flex: 0 0 100%;
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-top: $sp-3;
}

.band {
  position: relative;
  width: 140rpx;
  height: 140rpx;
  margin-right: $sp-4;
}

.band__ring {
  width: 140rpx;
  height: 140rpx;
}

.band__txt {
  position: absolute;
  left: 0;
  top: 0;
  width: 140rpx;
  height: 140rpx;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
}

.band__k {
  font-family: $font-en;
  font-size: 21rpx;
  font-weight: $fw-semibold;
  line-height: 1.1;
  color: $cover-text;
}

.band__k2 {
  font-family: $font-en;
  font-size: 15rpx;
  line-height: 1.2;
  color: $cover-text-2;
}

.band__v {
  font-family: $font-en;
  font-size: 42rpx;
  font-weight: $fw-semibold;
  line-height: 1.05;
  font-variant-numeric: tabular-nums;
  letter-spacing: $ls-tight;
  color: $cover-blue-deep;
}

.hero__art {
  width: 230rpx;
  margin-right: -$sp-5;
}

/* ---- 模式卡 ---- */
.modes {
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  margin-top: $sp-5;
}

.mode {
  width: 100%;
  margin-bottom: $sp-4;
  padding: $sp-3 $sp-4 $sp-3 $sp-3;
  border-radius: $cover-r-card;
  box-shadow: $cover-shadow;
  display: flex;
  align-items: center;
  transition: transform $dur-fast $ease-out, box-shadow $dur-fast $ease-out;
}

.mode--blue { background: $cover-grad-blue; }
.mode--orange { background: $cover-grad-orange; }
.mode--green { background: $cover-grad-green; }
.mode--purple { background: $cover-grad-purple; }

.mode--pressed {
  transform: translateY(2rpx) scale(0.995);
  box-shadow: 0 4rpx 12rpx rgba(31, 58, 90, 0.06);
}

.mode__art {
  flex-shrink: 0;
  width: 158rpx;
  height: 132rpx;
}

.mode__txt {
  flex: 1;
  min-width: 0;
  padding-left: $sp-2;
}

.mode__title {
  display: block;
  font-family: $font-cn;
  font-size: 32rpx;
  font-weight: $fw-semibold;
  line-height: 1.3;
  color: $cover-text;
}

.mode__en {
  display: block;
  margin-top: 2rpx;
  font-family: $font-en;
  font-size: $fs-label;
  font-weight: $fw-semibold;
  line-height: 1.3;
  letter-spacing: 0.6rpx;
}

.mode--blue .mode__en { color: $cover-ink-blue; }
.mode--orange .mode__en { color: $cover-ink-orange; }
.mode--green .mode__en { color: $cover-ink-green; }
.mode--purple .mode__en { color: $cover-ink-purple; }

.mode__desc {
  display: block;
  margin-top: 6rpx;
  font-family: $font-cn;
  font-size: $fs-body-sm;
  line-height: 1.45;
  color: #4C6377;
}

.mode__arrow {
  flex-shrink: 0;
  width: 60rpx;
  height: 60rpx;
  border-radius: $r-full;
  background: rgba(255, 255, 255, 0.9);
  display: flex;
  align-items: center;
  justify-content: center;
}

.mode__arrow-g {
  font-family: $font-en;
  font-size: $fs-body;
  line-height: 1;
}

.mode--blue .mode__arrow-g { color: $cover-ink-blue; }
.mode--orange .mode__arrow-g { color: $cover-ink-orange; }
.mode--green .mode__arrow-g { color: $cover-ink-green; }
.mode--purple .mode__arrow-g { color: $cover-ink-purple; }

/* ---- 每日挑战 ---- */
.daily {
  position: relative;
  margin-top: $sp-8;
}

.daily__tab {
  position: absolute;
  left: 0;
  top: -46rpx;
  height: 46rpx;
  padding: 0 $sp-4;
  border-radius: 12rpx 12rpx 0 0;
  background: $cover-blue;
  display: flex;
  align-items: center;
}

.daily__tab-t {
  font-family: $font-en;
  font-size: $fs-label;
  font-weight: $fw-semibold;
  line-height: 1;
  letter-spacing: 1.4rpx;
  color: #FFFFFF;
}

.daily__card {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  padding: $sp-4 $sp-5 $sp-5;
  border-radius: $cover-r-card;
  background: $paper-000;
  box-shadow: $cover-shadow;
  transition: transform $dur-fast $ease-out, box-shadow $dur-fast $ease-out;
}

.daily--pressed {
  transform: translateY(2rpx);
  box-shadow: 0 4rpx 12rpx rgba(31, 58, 90, 0.06);
}

.daily__main {
  flex: 1;
  min-width: 0;
}

.daily__tags {
  display: flex;
  align-items: center;
}

.tag {
  height: 38rpx;
  padding: 0 $sp-3;
  border-radius: $r-full;
  background: #F1F5FA;
  display: flex;
  align-items: center;
}

.tag + .tag {
  margin-left: $sp-2;
}

.tag--blue {
  background: #DCEBFB;
}

.tag__t {
  font-family: $font-en;
  font-size: $fs-label;
  font-weight: $fw-medium;
  line-height: 1;
  letter-spacing: 0.5rpx;
  color: #64798D;
}

.tag__t--blue {
  color: $cover-blue;
  font-weight: $fw-semibold;
}

.daily__q {
  display: block;
  margin-top: $sp-3;
  font-family: $font-en;
  font-size: 32rpx;
  font-weight: $fw-semibold;
  line-height: 1.35;
  letter-spacing: $ls-tight;
  color: $cover-text;
}

.daily__meta {
  display: block;
  margin-top: 4rpx;
  font-family: $font-cn;
  font-size: $fs-caption;
  line-height: 1.4;
  color: $cover-text-3;
}

.daily__art {
  flex-shrink: 0;
  width: 148rpx;
  height: 92rpx;
  margin-left: $sp-2;
}

.daily__cta {
  flex: 0 0 100%;
  margin-top: $sp-4;
  height: 72rpx;
  padding: 0 $sp-4;
  border-radius: $r-full;
  background: $cover-blue;
  display: flex;
  align-items: center;
  justify-content: center;
}

.daily__cta-t {
  font-family: $font-cn;
  font-size: $fs-body-sm;
  font-weight: $fw-semibold;
  line-height: 1;
  color: #FFFFFF;
}

.daily__cta-a {
  margin-left: 6rpx;
  font-family: $font-en;
  font-size: $fs-body-sm;
  line-height: 1;
  color: #FFFFFF;
}

/* ---- 页脚 ---- */
.foot {
  display: block;
  margin-top: $sp-5;
  font-family: $font-cn;
  font-size: $fs-caption;
  line-height: $lh-tight;
  color: $cover-text-3;
}

/* ============================================================
   桌面档（H5 / 平板）。小程序端视口 < 680px，整块不命中。
   ============================================================ */
@media (min-width: 680px) {
  .cover {
    padding-bottom: 72px;
  }

  .cover__inner {
    max-width: 1120px;
    margin: 0 auto;
    padding: 12px 28px 0;
  }

  .glow {
    top: -260px;
    right: -160px;
    width: 720px;
    height: 720px;
  }

  .brand {
    min-height: 18px;
  }

  .brand__dot {
    width: 8px;
    height: 8px;
    margin-right: 8px;
  }

  .brand__name {
    font-size: 12px;
    letter-spacing: 2px;
  }

  .pill {
    height: 28px;
    padding: 0 12px;
  }

  .pill__ico {
    width: 14px;
    height: 14px;
    margin-right: 6px;
  }

  .pill__t {
    font-size: 12px;
  }

  .page-title {
    margin-top: 2px;
    font-size: 30px;
    line-height: 1.12;
  }

  .page-sub {
    margin-top: 2px;
    font-size: 12px;
  }

  .hero {
    position: relative;
    display: block;
    margin-top: 8px;
    padding: 20px 0 42px 32px;
    border-radius: 18px;
    overflow: hidden;
  }

  /* 右侧环 + 插画脱离文字流，插画贴住卡片底边（参考图里书本压着底边） */
  .hero__main {
    padding-right: 320px;
  }

  .hero__title {
    font-size: 26px;
  }

  .hero__sub {
    margin-top: 3px;
    font-size: 12px;
  }

  .hero__stats {
    margin-top: 12px;
    max-width: 470px;
  }

  .stat--div {
    padding-left: 22px;
    margin-left: 22px;
  }

  .stat__k {
    font-size: 10px;
    letter-spacing: 0.6px;
  }

  .stat__v {
    margin-top: 3px;
    font-size: 22px;
  }

  .hero__bar {
    position: absolute;
    left: 32px;
    right: 96px;
    bottom: 16px;
    margin-top: 0;
    height: 8px;
    max-width: none;
  }

  .hero__visual {
    position: absolute;
    right: 0;
    top: 0;
    bottom: 0;
    flex: none;
    margin: 0;
    align-items: flex-end;
    justify-content: flex-end;
  }

  .band {
    width: 104px;
    height: 104px;
    margin-right: 6px;
    margin-bottom: 0;
    align-self: flex-start;
  }

  .band__ring,
  .band__txt {
    width: 104px;
    height: 104px;
  }

  .band__k {
    font-size: 12px;
  }

  .band__k2 {
    font-size: 10px;
  }

  .band__v {
    font-size: 26px;
  }

  .hero__art {
    width: 196px;
    margin-right: -4px;
    margin-bottom: 0;
  }

  .modes {
    margin-top: 22px;
    margin-bottom: -18px;
  }

  .mode {
    width: calc(50% - 10px);
    height: 100px;
    margin-bottom: 18px;
    padding: 0 18px 0 6px;
    border-radius: 16px;
  }

  .mode__art {
    width: 148px;
    height: 96px;
  }

  .mode__txt {
    padding-left: 4px;
  }

  .mode__title {
    font-size: 16px;
  }

  .mode__en {
    margin-top: 1px;
    font-size: 10px;
    letter-spacing: 0.8px;
  }

  .mode__desc {
    margin-top: 4px;
    font-size: 11.5px;
    line-height: 1.5;
  }

  .mode__arrow {
    width: 30px;
    height: 30px;
  }

  .mode__arrow-g {
    font-size: 15px;
  }

  .daily {
    margin-top: 46px;
  }

  .daily__tab {
    top: -26px;
    height: 26px;
    padding: 0 16px;
    border-radius: 8px 8px 0 0;
  }

  .daily__tab-t {
    font-size: 11px;
    letter-spacing: 1.6px;
  }

  .daily__card {
    padding: 10px 14px 10px 18px;
    border-radius: 16px;
  }

  .tag {
    height: 22px;
    padding: 0 10px;
  }

  .tag__t {
    font-size: 10px;
  }

  .daily__q {
    margin-top: 8px;
    font-size: 18px;
  }

  .daily__meta {
    margin-top: 4px;
    font-size: 11px;
  }

  .daily__art {
    width: 152px;
    height: 94px;
    margin-left: 10px;
    margin-right: 6px;
  }

  .daily__cta {
    flex: 0 0 auto;
    margin-top: 0;
    height: 38px;
    padding: 0 16px;
  }

  .daily__cta-t,
  .daily__cta-a {
    font-size: 13px;
  }

  .foot {
    margin-top: 16px;
    font-size: 11px;
  }
}

/* 悬停：只在真正支持 hover 的设备上生效（H5 桌面），小程序端不命中 */
@media (hover: hover) and (min-width: 680px) {
  .mode:hover {
    transform: translateY(-3px);
    box-shadow: $cover-shadow-hover;
  }

  .mode:hover .mode__arrow {
    background: #FFFFFF;
  }

  .daily__card:hover {
    transform: translateY(-2px);
    box-shadow: $cover-shadow-hover;
  }
}
</style>
