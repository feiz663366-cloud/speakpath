<script setup lang="ts">
/**
 * 首页 · Cover 骨架（IA §7.1）
 *
 * 一屏只回答两件事：离考试还有多久 / 现在练什么。
 * 上半屏是分数头部（考试倒计时 + band 行），下半屏是四个英文模式入口。
 * 中文训练内容已整体下架（见 config/features.ts），首页只剩英语。
 * 全屏零暖色大块面，朱砂只做卡片左缘小面积标记——首页不是批改场景。
 *
 * 数据来源（2026-11 已全部接真实后端）：
 * - 考试日期 / 目标分 ← /ielts/prefs（本地缓存先渲染，后端异步覆盖）
 * - 当前分与最近练习 ← /ielts/records
 * 拿不到就显示空状态，不编数字。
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

const examDays = computed(() => daysToExam(examDate.value))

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
  // 拿不到状态时不提示（可能是网络问题），别对已激活用户报「未激活」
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
      const res = await ieltsApi.records(1)
      const latest = res.items?.[0]
      if (latest) {
        currentBand.value = latest.band ?? null
      }
    } catch {
      currentBand.value = null
    }
  } else {
    currentBand.value = null
  }

  if (__ENABLE_PREVIEW__ && preview.value) {
    // 仅视觉自检：示例数据，页面上有明确标记。
    // __ENABLE_PREVIEW__ 是构建期字面量，默认构建下整块被摇掉
    currentBand.value = 6.5
    targetBand.value = 7.0
  }
}

const onPickDate = (e: any) => {
  const value = (e?.detail?.value as string) || ''
  if (!value) return
  examDate.value = value
  void savePrefs({ exam_date: value })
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
      <text class="lede">四种练法都在练英语：开口说、按题答、随手聊、听清楚。</text>
      <text v-if="scoreLine" class="cover__score">{{ scoreLine }}</text>

      <view class="mode-head">
        <text class="mode-head__label">PRACTICE MODE</text>
        <text class="mode-head__hint">选一个开始</text>
      </view>

      <view class="modes">
        <view
          v-for="mode in HOME_MODES"
          :key="mode.key"
          class="mode"
          hover-class="mode--pressed"
          :hover-stay-time="80"
          @click="openMode(mode)"
        >
          <view class="mode__rule" />
          <text class="mode__mark">{{ mode.mark }}</text>
          <view class="mode__body">
            <text class="mode__label">{{ mode.label }}</text>
            <text class="mode__desc">{{ mode.desc }}</text>
          </view>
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
/* 模式卡：纸白 + 1px 描边，直角，无阴影。
   朱砂只出现在两处小面积：卡片左缘 2rpx 竖线 + 单字标记（不是整块填色）。 */
.mode-head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  margin-top: $sp-8;
  margin-bottom: $sp-5;
}

.mode-head__label {
  @include label;
}

.mode-head__hint {
  @include meta;
}

.modes {
  display: flex;
  flex-direction: column;
  gap: $sp-4;
}

.mode {
  position: relative;
  display: flex;
  align-items: flex-start;
  padding: $sp-5 $sp-6;
  background: $paper-000;
  border: $border-default;
  border-radius: $r-0;
}

.mode--pressed {
  background-color: $paper-200;
}

.mode__rule {
  position: absolute;
  left: 0;
  top: $sp-5;
  bottom: $sp-5;
  width: 2rpx;
  background: $accent-600;
}

.mode__mark {
  flex-shrink: 0;
  width: 64rpx;
  font-family: $font-cn;
  font-size: $fs-h3;
  font-weight: $fw-semibold;
  line-height: $lh-h3;
  color: $accent-600;
}

.mode__body {
  flex: 1;
  min-width: 0;
}

.mode__label {
  display: block;
  font-family: $font-cn;
  font-size: $fs-body;
  font-weight: $fw-semibold;
  line-height: $lh-h3;
  color: $ink-900;
}

.mode__desc {
  display: block;
  margin-top: $sp-2;
  font-family: $font-cn;
  font-size: $fs-body-sm;
  line-height: $lh-body;
  color: $ink-600;
  max-width: $prose-max;
}
</style>
