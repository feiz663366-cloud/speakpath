<script setup lang="ts">
/**
 * 首页 · 口语训练中心（2026-12 移动端重构，对齐手机端设计稿）
 *
 * 这一版是**手机优先**：全部尺寸用 rpx，布局按 393pt 竖屏稿量出来；
 * 底部导航固定 + safe-area，页面纵向滚动，桌面上也只是把这一列居中显示
 * （见 App.vue 里 H5 的根字号锁定），不做宽屏排版。
 *
 * 插画是 PNG（`static/illustrations/`），源文件在 `docs/art/build_illustrations.mjs`，
 * 因为微信小程序 <image> 对 SVG 支持不稳，统一在构建前渲染成 3/4 倍图。
 *
 * 功能入口：
 * - 四个模式入口 → HOME_MODES，点击走 activation-guard 的 promptActivation 再跳转
 * - 考试日期 / 目标分 ← /ielts/prefs（本地缓存先渲染，后端异步覆盖）
 * - 当前分 / 累计天数 ← /ielts/stats（只有已激活才读，未激活必然 403）
 *
 * 数字纪律：拿不到就显示 0，不编分数。唯一允许的默认值是「目标分 6.5」，
 * 因为它是需求指定的产品默认目标，不是用户成绩。
 */
import { computed, ref } from 'vue'
import { capsuleSpacing, dailyTopic } from '../../services/home-state'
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

/**
 * 微信小程序右上角有原生胶囊按钮（··· ◎），位置盖在状态栏下方约 32px 高的地方。
 * 设计稿没有这颗胶囊，如果按稿子把品牌行顶到状态栏下沿，「距考试 N 天」那一块
 * 会被胶囊压住、点不到。所以小程序端量一次胶囊底边，在状态栏下面再垫一块同样
 * 高度的空白，让内容和胶囊错开。H5 / App 端没有胶囊，这段整块不编译。
 */
const capsuleGap = ref(0)
// #ifdef MP-WEIXIN
capsuleGap.value = capsuleSpacing(sbHeight.value)
try {
  capsuleGap.value = capsuleSpacing(sbHeight.value, uni.getMenuButtonBoundingClientRect())
} catch {
  /* 旧基础库 / API 异常时仍留出原生导航栏高度 */
}
// #endif
const capsuleStyle = computed(() => ({ height: `${capsuleGap.value}px` }))

const preview = ref(false)
const examDate = ref('')
const targetBand = ref<number | null>(null)
const currentBand = ref<number | null>(null)
const quotaSnapshot = ref<QuotaSnapshot | null>(null)
/** 累计练习天数：后端全量记录按北京时间日期去重 */
const daysPracticed = ref(0)

/** 产品默认目标分（用户没设过目标时用它，需求指定 6.5） */
const DEFAULT_TARGET = 6.5

const examDays = computed(() => daysToExam(examDate.value))

const targetLabel = computed(() => (targetBand.value ?? DEFAULT_TARGET).toFixed(1))
const currentBandLabel = computed(() => currentBand.value == null ? '--' : currentBand.value.toFixed(1))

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
  { label: 'PROGRESS', value: currentBand.value == null ? '--' : `${progressPct.value}%` },
])

/** 每日挑战按日历日期轮换 Part；未激活只展示示例，点击仍过激活闸。 */
const daily = ref(dailyTopic())
const dailyExample = ref(true)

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
  daily.value = dailyTopic()
  dailyExample.value = true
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
  // 未激活读 /ielts/stats 一定 403，那是一次必然失败的请求。
  try {
    quotaSnapshot.value = await ieltsApi.quota()
  } catch {
    /* 未登录/网络问题：首页照常显示，不弹错误 */
    quotaSnapshot.value = null
  }

  if (quotaSnapshot.value?.activated) {
    try {
      const res = await ieltsApi.stats()
      currentBand.value = res.current_band
      daysPracticed.value = res.days_practiced
    } catch {
      currentBand.value = null
      daysPracticed.value = 0
    }

    try {
      const script = await ieltsApi.script({ mode: daily.value.mode })
      const question = String(script.questions?.[0] || script.title || script.topic || '').trim()
      if (question) {
        daily.value = { ...daily.value, question, scriptId: script.script_id || '' }
        dailyExample.value = false
      }
    } catch {
      daily.value = dailyTopic()
    }
  } else {
    currentBand.value = null
    daysPracticed.value = 0
    daily.value = dailyTopic()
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
const scopeList = computed<string[]>(() => quotaSnapshot.value?.scope ?? ['p1', 'p2', 'p3'])

/**
 * 只有「考官问答」这张卡属于支部内训练（drill_p1）；
 * 另外三个（自由对话 / 日常聊天 / 听力）不属于雅思 Part，所有 SKU 都含，见产品裁定 2026-12-14。
 */
const isModeLocked = (mode: HomeMode) => mode.key === 'qa' && !scopeList.value.includes('p1')

const promptScope = () => {
  uni.showModal({
    title: 'Part 1 未解锁',
    content: '当前会员范围不含 Part 1。触摸可浏览题库，激活后可练习与评分。',
    confirmText: '去激活',
    cancelText: '知道了',
    success: (res) => {
      if (res.confirm) uni.navigateTo({ url: '/pages/activate/activate' })
    },
  })
}

const openMode = async (mode: HomeMode) => {
  if (!(await promptActivation())) return
  if (isModeLocked(mode)) {
    promptScope()
    return
  }
  const query = Object.entries(mode.query || {})
    .map(([key, value]) => `${key}=${encodeURIComponent(value)}`)
    .join('&')
  uni.navigateTo({ url: query ? `${mode.url}?${query}` : mode.url })
}

/** 每日挑战：带上 script_id，进去就是这道题，不会被后端重新轮换掉 */
const openDaily = async () => {
  if (!(await promptActivation())) return
  goExam(daily.value.scriptId ? { mode: daily.value.mode, script: daily.value.scriptId } : { mode: daily.value.mode })
}

/** 完整模考跨 Part 1/2/3，缺任何一个都不给进——半套模考算出来的分数会失真 */
const mockLocked = computed(() => ['p1', 'p2', 'p3'].some((p) => !scopeList.value.includes(p)))

const openMock = async () => {
  if (!(await promptActivation())) return
  if (mockLocked.value) {
    uni.showModal({
      title: '完整模考未解锁',
      content: '完整模考需要 Part 1、2、3 全部范围。当前会员范围不足，激活后可参加。',
      confirmText: '去激活',
      cancelText: '知道了',
      success: (res) => {
        if (res.confirm) uni.navigateTo({ url: '/pages/activate/activate' })
      },
    })
    return
  }
  goExam({ mode: 'mock' })
}

onLoad((options: any) => {
  // 构建开关 + 显式参数双条件，缺一不可（见 ielts-api.ts 的 PREVIEW_ENABLED 说明）
  preview.value = isPreviewRequest(options)
})
onShow(() => void load())
</script>

<template>
  <view class="cover">
    <view class="glow" />

    <!-- 系统状态栏占位（小程序端取 statusBarHeight，H5 为 0） -->
    <view :style="sbStyle" />
    <!-- 小程序端再垫一层，躲开右上角原生胶囊按钮 -->
    <view :style="capsuleStyle" />

    <view class="cover__inner">
      <text v-if="preview" class="note">PREVIEW · 示例数据，非真实成绩</text>

      <!-- 品牌行：左边品牌，右边考试日期（设过日期就显示倒计时） -->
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

      <!-- 学习状态卡：右侧圆环 + 话筒插画，插画贴卡片下沿 -->
      <view class="hero">
        <image class="hero__art" src="/static/illustrations/hero-art.png" mode="aspectFit" />

        <view class="band">
          <image class="band__ring" src="/static/illustrations/band-ring.png" mode="aspectFit" />
          <view class="band__txt">
            <text class="band__k">最近成绩</text>
            <text class="band__k2">AI练习参考</text>
            <text class="band__v">{{ currentBandLabel }}</text>
          </view>
        </view>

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
      </view>

      <!-- 四种练习模式：两列网格 -->
      <view class="modes">
        <view
          v-for="mode in HOME_MODES"
          :key="mode.key"
          class="mode"
          :class="[`mode--${mode.theme}`, { 'mode--locked': isModeLocked(mode) }]"
          hover-class="mode--pressed"
          :hover-stay-time="80"
          @click="openMode(mode)"
        >
          <view v-if="mode.key === 'specialty'" class="mode__art mode__target" aria-hidden="true">
            <view class="mode__target-ring mode__target-ring--outer"><view class="mode__target-ring mode__target-ring--middle"><view class="mode__target-ring mode__target-ring--inner"><view class="mode__target-dot" /></view></view></view>
          </view>
          <image v-else class="mode__art" :src="mode.art" mode="aspectFit" />

          <view class="mode__arrow" :class="`mode__arrow--${mode.theme}`">
            <view class="arw">
              <view class="arw__bar" />
              <view class="arw__head" />
            </view>
          </view>

          <text class="mode__title">{{ mode.label }}</text>
          <text class="mode__en" :class="`mode__en--${mode.theme}`">{{ mode.en }}</text>
          <text class="mode__desc">{{ mode.desc }}</text>
          <text v-if="isModeLocked(mode)" class="mode__lock">未解锁 · 激活后可练</text>
        </view>
      </view>

      <view class="mock-entry" :class="{ 'mock-entry--locked': mockLocked }" hover-class="daily--pressed" @click="openMock">
        <view class="mock-entry__copy">
          <text class="mock-entry__eyebrow">FULL MOCK TEST</text>
          <text class="mock-entry__title">完整雅思口语模考</text>
          <text class="mock-entry__desc">模拟真实考试流程，完成 Part 1、2、3</text>
        </view>
        <view class="mock-entry__action"><text>{{ mockLocked ? '未解锁' : '开始模考' }}</text><text class="mock-entry__arrow">›</text></view>
      </view>

      <!-- 每日口语挑战 -->
      <view class="daily">
        <view class="daily__tab">
          <text class="daily__tab-t">DAILY CHALLENGE</text>
        </view>

        <view class="daily__card" hover-class="daily--pressed" :hover-stay-time="80" @click="openDaily">
          <image class="daily__art" src="/static/illustrations/daily-art.png" mode="aspectFit" />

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
            <text class="daily__meta">{{ dailyExample ? '示例题目' : '今日练习' }} · Part {{ daily.part }}</text>
          </view>

          <view class="daily__cta">
            <view class="arw arw--light">
              <view class="arw__bar" />
              <view class="arw__head" />
            </view>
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
   手机端视觉层（393pt 竖屏稿，rpx = pt × 1.908）。
   颜色全部来自 tokens.scss §15 的 $cover-*，页面内不出现色值字面量；
   这里不出现 $accent-*（朱砂）——首页不是批改场景。

   布局要点（和参考图一一对应）：
   · 页面左右留白 24rpx，两张卡各占一半、列间距 24rpx
   · 状态卡 252rpx 高，圆环压在卡片上沿外，话筒贴卡片下沿
   · 模式卡：插画在上（左对齐）、文字在下、箭头浮在右上角
   - 每日挑战：蓝色页签骑在上沿，右下角圆形箭头按钮
   ============================================================ */
.cover {
  position: relative;
  min-height: 100vh;
  background: $cover-bg;
  box-sizing: border-box;
  font-family: $font-cn;
  color: $cover-text;
  /* 给固定底栏留出空间：96rpx 导航 + 系统手势区 */
  padding-bottom: calc(150rpx + env(safe-area-inset-bottom));
  overflow-x: hidden;
}

/* 右上角柔光：参考图里那块大圆，纯装饰，不参与布局 */
.glow {
  position: absolute;
  top: -300rpx;
  right: -240rpx;
  width: 820rpx;
  height: 820rpx;
  border-radius: $r-full;
  background: radial-gradient(circle at 50% 50%, rgba(199, 224, 250, 0.95), rgba(242, 246, 252, 0) 72%);
  pointer-events: none;
}

.cover__inner {
  position: relative;
  padding: 0 24rpx;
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
  padding-top: 18rpx;
  min-height: 54rpx;
}

.brand__left {
  display: flex;
  align-items: center;
}

.brand__dot {
  width: 15rpx;
  height: 15rpx;
  border-radius: $r-full;
  background: #2F89D0;
  margin-right: 14rpx;
}

.brand__name {
  font-family: $font-en;
  font-size: $cover-fs-tag;
  font-weight: $fw-semibold;
  letter-spacing: 3rpx;
  color: #64798F;
}

.pill {
  display: flex;
  align-items: center;
  height: 54rpx;
  padding: 0 20rpx;
  border-radius: $r-full;
  background: rgba(226, 237, 249, 0.9);
}

.pill__ico {
  width: 26rpx;
  height: 26rpx;
  margin-right: 8rpx;
}

.pill__t {
  font-family: $font-cn;
  font-size: $cover-fs-label;
  line-height: 1;
  color: #5A7089;
}

/* ---- 标题区 ---- */
.page-title {
  display: block;
  margin-top: 18rpx;
  font-family: $font-cn;
  font-size: $cover-fs-hero;
  font-weight: $fw-bold;
  line-height: 1.2;
  letter-spacing: 0.5rpx;
  color: $cover-text;
}

.page-sub {
  display: block;
  margin-top: 6rpx;
  font-family: $font-en;
  font-size: $cover-fs-intro;
  line-height: 1.4;
  color: $cover-text-2;
}

/* ---- 学习状态卡 ---- */
.hero {
  position: relative;
  height: 252rpx;
  margin-top: 32rpx;
  border-radius: 34rpx;
  background: $cover-grad-hero;
  overflow: hidden;
}

/* 话筒插画：176×248rpx = 92×130pt，贴卡片下沿、靠右 */
.hero__art {
  position: absolute;
  right: 0;
  bottom: 0;
  width: 176rpx;
  height: 248rpx;
}

.hero__main {
  position: relative;
  /* 右边留给圆环 + 话筒：368rpx 卡宽里正文只占 224pt，和参考稿一致 */
  padding: 26rpx 250rpx 0 30rpx;
}

.hero__title {
  display: block;
  font-family: $font-en;
  font-size: $cover-fs-h1;
  font-weight: $fw-bold;
  line-height: 1.16;
  letter-spacing: $ls-tight;
  color: $cover-text;
}

.hero__sub {
  display: block;
  /* 参考稿在这里断成两行（…IELTS 6.5 / starts here.），不断就会被圆环压住 */
  max-width: 330rpx;
  margin-top: 8rpx;
  font-family: $font-en;
  font-size: $cover-fs-caption;
  line-height: 1.42;
  color: $cover-text-2;
}

.hero__stats {
  display: flex;
  align-items: stretch;
  margin-top: 20rpx;
}

.stat {
  /* 按内容宽度排，不做三等分：「DAYS PRACTICED」比另外两列宽得多，
     等分会把它挤到 next 列去（上一版就串行了） */
  flex: none;
}

.stat--div {
  border-left: 1px solid rgba(40, 105, 165, 0.16);
  padding-left: 24rpx;
  margin-left: 22rpx;
}

.stat__k {
  display: block;
  font-family: $font-en;
  font-size: $cover-fs-tiny;
  font-weight: $fw-medium;
  line-height: 1.25;
  letter-spacing: 0;
  color: #7C90A6;
  white-space: nowrap;
}

.stat__v {
  display: block;
  margin-top: 4rpx;
  font-family: $font-en;
  font-size: $cover-fs-num;
  font-weight: $fw-bold;
  line-height: 1.1;
  font-variant-numeric: tabular-nums;
  letter-spacing: $ls-tight;
  color: $cover-text;
}

.hero__bar {
  /* 进度条比统计行更宽一点（参考稿里它一直画到话筒左边），
     所以往右多吃 36rpx，靠负 margin 抵掉正文的右内边距 */
  margin-top: 18rpx;
  margin-right: -36rpx;
  height: 10rpx;
  border-radius: $r-full;
  background: rgba(40, 105, 165, 0.14);
  overflow: hidden;
}

.hero__bar-fill {
  height: 100%;
  border-radius: $r-full;
  background: #3E85D3;
  transition: width $dur-slow $ease-out;
}

/* Band 圆环：157rpx（82pt），压在卡片上沿、与话筒左侧相切 */
.band {
  position: absolute;
  right: 130rpx;
  top: -10rpx;
  width: 157rpx;
  height: 157rpx;
  z-index: 2;
}

.band__ring {
  width: 157rpx;
  height: 157rpx;
}

.band__txt {
  position: absolute;
  left: 0;
  top: 0;
  width: 157rpx;
  height: 157rpx;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
}

.band__k {
  font-family: $font-en;
  font-size: $cover-fs-label;
  font-weight: $fw-bold;
  line-height: 1.1;
  color: $cover-text;
}

.band__k2 {
  font-family: $font-en;
  font-size: $cover-fs-tiny;
  line-height: 1.2;
  color: $cover-text-2;
}

.band__v {
  font-family: $font-en;
  font-size: $cover-fs-band;
  font-weight: $fw-bold;
  line-height: 1.05;
  font-variant-numeric: tabular-nums;
  letter-spacing: $ls-tight;
  color: $cover-blue-deep;
}

/* ---- 模式卡：两列网格 ---- */
.modes {
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  margin-top: 30rpx;
}

.mode {
  position: relative;
  width: calc(50% - 12rpx);
  margin-bottom: 26rpx;
  padding: 12rpx 30rpx 24rpx;
  border-radius: 32rpx;
  box-shadow: $cover-shadow;
  transition: transform $dur-fast $ease-out, box-shadow $dur-fast $ease-out;
}

.mode--blue { background: $cover-grad-blue; }
.mode--orange { background: $cover-grad-orange; }
.mode--green { background: $cover-grad-green; }
.mode--purple { background: $cover-grad-purple; }

/* 会员范围不含这张卡对应的 Part：整卡降一档、藏起箭头，底部写清原因。
   仍可点击——点下去弹「去激活」，而不是静默失效（静默失效用户会以为坏了）。 */
.mode--locked {
  opacity: 0.55;
}

.mode--locked .mode__arrow {
  display: none;
}

.mode__lock {
  display: block;
  margin-top: 8rpx;
  font-family: $font-cn;
  font-size: 20rpx;
  line-height: 1.4;
  color: $cover-text-3;
}

.mode--pressed {
  transform: translateY(2rpx) scale(0.985);
  box-shadow: 0 4rpx 12rpx rgba(31, 58, 90, 0.06);
}

/* 插画：184×145rpx = 96×76pt，左对齐（和文字左边缘齐） */
.mode__art {
  display: block;
  /* 插画和文字块左边缘对齐（参考稿里插画左沿 = 卡片内边距，右侧留给箭头） */
  width: 174rpx;
  height: 138rpx;
}
.mode__target {
  display: flex;
  align-items: center;
  justify-content: center;
}
.mode__target-ring {
  display: flex;
  align-items: center;
  justify-content: center;
  border-radius: $r-full;
}
.mode__target-ring--outer { width: 112rpx; height: 112rpx; border: 8rpx solid rgba(62, 143, 109, 0.28); }
.mode__target-ring--middle { width: 78rpx; height: 78rpx; border: 8rpx solid rgba(62, 143, 109, 0.52); }
.mode__target-ring--inner { width: 44rpx; height: 44rpx; border: 8rpx solid #55A989; }
.mode__target-dot { width: 18rpx; height: 18rpx; border-radius: $r-full; background: #3E8F6D; }

/* 右上角圆形箭头：白色底托 + 纯 CSS 画的箭头（不用字符 →，字体不可控） */
.mode__arrow {
  position: absolute;
  right: 24rpx;
  top: 24rpx;
  width: 46rpx;
  height: 46rpx;
  border-radius: $r-full;
  background: rgba(255, 255, 255, 0.92);
  display: flex;
  align-items: center;
  justify-content: center;
}

.mode__arrow--blue { color: #2F7CC9; }
.mode__arrow--orange { color: #D2803F; }
.mode__arrow--green { color: #3E8F6D; }
.mode__arrow--purple { color: #7A63C0; }

/* 箭头：一根横杠 + 一个只有上/右边框的方块转 45°，两个节点拼出来。
   不用 ::after——项目约定（DESIGN_SYSTEM 附录 C.0 ③）不为装饰引入伪元素。 */
.arw {
  position: relative;
  width: 22rpx;
  height: 14rpx;
  margin-left: -4rpx;
  color: inherit;
}

.arw__bar {
  position: absolute;
  left: 0;
  top: 50%;
  width: 19rpx;
  height: 2.8rpx;
  margin-top: -1.4rpx;
  border-radius: 2rpx;
  background: currentColor;
}

.arw__head {
  position: absolute;
  right: 0;
  top: 50%;
  width: 9rpx;
  height: 9rpx;
  margin-top: -4.5rpx;
  border-top: 2.8rpx solid currentColor;
  border-right: 2.8rpx solid currentColor;
  border-radius: 1rpx;
  transform: rotate(45deg);
}

.mode__title {
  display: block;
  margin-top: 2rpx;
  font-family: $font-cn;
  font-size: $cover-fs-h2;
  font-weight: $fw-bold;
  line-height: 1.28;
  color: $cover-text;
}

.mode__en {
  display: block;
  margin-top: 6rpx;
  font-family: $font-en;
  font-size: $cover-fs-tiny;
  font-weight: $fw-semibold;
  line-height: 1.3;
  letter-spacing: 0.8rpx;
}

.mode__en--blue { color: #3C7CBE; }
.mode__en--orange { color: #CE8546; }
.mode__en--green { color: #3D8F6E; }
.mode__en--purple { color: #7B63BE; }

.mode__desc {
  display: block;
  margin-top: 10rpx;
  font-family: $font-cn;
  font-size: $cover-fs-small;
  line-height: 1.5;
  color: #4E6377;
}

/* ---- 每日挑战 ---- */
.daily {
  position: relative;
  margin-top: 30rpx;
}

.daily__tab {
  position: absolute;
  left: 4rpx;
  top: -24rpx;
  z-index: 2;
  height: 46rpx;
  padding: 0 22rpx;
  border-radius: 14rpx 14rpx 0 0;
  background: #2F7CC9;
  display: flex;
  align-items: center;
}

.daily__tab-t {
  font-family: $font-en;
  font-size: $cover-fs-tag;
  font-weight: $fw-bold;
  line-height: 1;
  letter-spacing: 1.2rpx;
  color: #FFFFFF;
}

.daily__card {
  position: relative;
  padding: 22rpx 130rpx 24rpx 30rpx;
  border-radius: 32rpx;
  background: $paper-000;
  box-shadow: $cover-shadow;
  overflow: hidden;
  transition: transform $dur-fast $ease-out, box-shadow $dur-fast $ease-out;
}

.daily--pressed {
  transform: translateY(2rpx);
  box-shadow: 0 4rpx 12rpx rgba(31, 58, 90, 0.06);
}

.daily__art {
  position: absolute;
  right: 4rpx;
  top: 6rpx;
  width: 138rpx;
  height: 149rpx;
}

.daily__main {
  position: relative;
  z-index: 1;
}

.daily__tags {
  display: flex;
  align-items: center;
}

.tag {
  height: 38rpx;
  padding: 0 16rpx;
  border-radius: $r-full;
  background: #F0F4F9;
  display: flex;
  align-items: center;
}

.tag + .tag {
  margin-left: 10rpx;
}

.tag--blue {
  background: #D8E8FA;
}

.tag__t {
  font-family: $font-en;
  font-size: $cover-fs-tag;
  font-weight: $fw-medium;
  line-height: 1;
  letter-spacing: 0.4rpx;
  color: #6C8095;
}

.tag__t--blue {
  color: #2F7CC9;
  font-weight: $fw-bold;
}

.daily__q {
  display: block;
  margin-top: 16rpx;
  font-family: $font-en;
  font-size: $cover-fs-body;
  font-weight: $fw-bold;
  line-height: 1.35;
  letter-spacing: $ls-tight;
  color: $cover-text;
}

.daily__meta {
  display: block;
  margin-top: 8rpx;
  font-family: $font-cn;
  font-size: $cover-fs-meta;
  line-height: 1.4;
  color: $cover-text-3;
}

/* 右下角圆形按钮：压着插画 */
.daily__cta {
  position: absolute;
  right: 16rpx;
  bottom: 14rpx;
  z-index: 2;
  width: 62rpx;
  height: 62rpx;
  border-radius: $r-full;
  background: #2F7CC9;
  display: flex;
  align-items: center;
  justify-content: center;
  box-shadow: 0 6rpx 14rpx rgba(47, 124, 201, 0.28);
}

.arw--light {
  color: #FFFFFF;
  width: 24rpx;
  height: 16rpx;
  margin-left: -2rpx;
}

.arw--light .arw__bar {
  width: 21rpx;
  height: 3rpx;
  margin-top: -1.5rpx;
}

.arw--light .arw__head {
  width: 10rpx;
  height: 10rpx;
  margin-top: -5rpx;
  border-top-width: 3rpx;
  border-right-width: 3rpx;
}

/* ---- 页脚 ---- */
.foot {
  display: block;
  margin-top: 26rpx;
  padding-bottom: 10rpx;
  font-family: $font-cn;
  font-size: $cover-fs-meta;
  line-height: $lh-tight;
  color: $cover-text-3;
}

/* ============================================================
   桌面 / 平板（H5 只是验收载体）：不重排，只把这一列居中。
   rpx 在 H5 里是按视口换算的 rem，App.vue 已经把根字号锁在
   393pt 设计稿的基准上，所以这里只需限制宽度，尺寸全部沿用。
   ============================================================ */
@media (min-width: 680px) {
  .cover {
    width: 750rpx;
    margin: 0 auto;
    box-shadow: 0 0 60rpx rgba(31, 58, 90, 0.08);
  }
}

/* 悬停：只在真正支持 hover 的设备上生效（H5 桌面），小程序端不命中 */
@media (hover: hover) and (min-width: 680px) {
  .mode:hover {
    transform: translateY(-3rpx);
    box-shadow: $cover-shadow-hover;
  }

  .daily__card:hover {
    transform: translateY(-2rpx);
    box-shadow: $cover-shadow-hover;
  }
}
.mock-entry {
  position: relative;
  display: flex;
  align-items: center;
  justify-content: space-between;
  min-height: 164rpx;
  margin-top: 2rpx;
  padding: 24rpx 30rpx;
  border-radius: $cover-r-tile;
  background: linear-gradient(112deg, #244D7D 0%, #397CB9 58%, #78AEE0 100%);
  box-shadow: $cover-shadow;
  overflow: hidden;
}
/* 范围不足时不能考完整模考：整块降一档，按钮文字改成「未解锁」 */
.mock-entry--locked {
  opacity: 0.55;
}

.mock-entry__copy {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  max-width: 72%;
}
.mock-entry__eyebrow {
  padding: 5rpx 14rpx;
  border-radius: $r-full;
  background: rgba(255, 255, 255, 0.2);
  font-family: $font-en;
  font-size: $cover-fs-tiny;
  font-weight: $fw-bold;
  letter-spacing: 0.8rpx;
  color: #FFFFFF;
}
.mock-entry__title {
  margin-top: 9rpx;
  font-size: $cover-fs-body;
  color: #FFFFFF;
  font-weight: $fw-bold;
}
.mock-entry__desc {
  margin-top: 6rpx;
  font-size: $cover-fs-meta;
  line-height: 1.4;
  color: rgba(255, 255, 255, 0.82);
}
.mock-entry__action {
  display: flex;
  align-items: center;
  gap: 8rpx;
  flex-shrink: 0;
  padding: 12rpx 16rpx;
  border-radius: $r-full;
  background: rgba(255, 255, 255, 0.17);
  font-size: $cover-fs-label;
  font-weight: $fw-semibold;
  color: #FFFFFF;
}
.mock-entry__arrow {
  font-size: 36rpx;
  line-height: 0.8;
}
</style>
