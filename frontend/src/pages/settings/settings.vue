<script setup lang="ts">
/**
 * 设置 · 目标分与考试日期。
 *
 * 这两项只影响**展示口径**，不影响评分标准：
 * - 目标分决定首页「差 0.5」这个数字，也带动报告的差距提示；
 * - 考试日期决定「距考试 N 天」，用来给临考用户换更激进的练习建议。
 * 所以它们必须和成绩分开理解，页面上要写清楚，否则用户会以为「设了 7 分就按 7 分给我打分」。
 *
 * 存储：后端 /ielts/prefs 为权威，本地缓存做首屏。
 * 未登录或未激活时后端会失败，此时只写本地——不阻塞设置，下次进入再同步。
 */
import { computed, ref } from 'vue'
import { onShow } from '@dcloudio/uni-app'
import { daysToExam, loadPrefs, savePrefs, syncPrefs } from '../../services/ielts-api'

/** 1.0–9.0，0.5 步进。雅思只承认这 17 个档位 */
const BAND_OPTIONS: number[] = Array.from({ length: 17 }, (_, index) => 1 + index * 0.5)

const examDate = ref('')
const targetBand = ref<number | null>(null)
const saving = ref(false)
const savedTip = ref('')

const bandLabels = BAND_OPTIONS.map((band) => band.toFixed(1))
const bandIndex = computed(() => {
  const found = BAND_OPTIONS.findIndex((band) => band === targetBand.value)
  return found >= 0 ? found : BAND_OPTIONS.indexOf(7)
})
const bandLabel = computed(() => (targetBand.value == null ? '未设置' : targetBand.value.toFixed(1)))

const pickerValue = computed(() => {
  if (examDate.value) return examDate.value
  const now = new Date()
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}`
})

const examDays = computed(() => daysToExam(examDate.value))
const examMeta = computed(() => {
  if (examDays.value == null) return '设置后首页会显示距考试天数'
  if (examDays.value > 0) return `距考试 ${examDays.value} 天`
  if (examDays.value === 0) return '就是今天'
  return '考试日期已过，可以改成下一次'
})

const onBandChange = (event: { detail: { value: string | number } }) => {
  const index = Number(event.detail.value)
  targetBand.value = BAND_OPTIONS[index] ?? null
  savedTip.value = ''
}

const onDateChange = (event: { detail: { value: string } }) => {
  examDate.value = event.detail.value || ''
  savedTip.value = ''
}

const onClearDate = () => {
  examDate.value = ''
  savedTip.value = ''
}

const save = async () => {
  if (saving.value) return
  saving.value = true
  savedTip.value = ''
  try {
    await savePrefs({
      exam_date: examDate.value || '',
      target_band: targetBand.value ?? undefined,
    })
    savedTip.value = '已保存'
  } catch {
    savedTip.value = '已保存到本机，联网后会自动同步'
  } finally {
    saving.value = false
  }
}

const load = async () => {
  const cached = loadPrefs()
  examDate.value = cached.exam_date || ''
  targetBand.value = cached.target_band ?? null
  const remote = await syncPrefs()
  examDate.value = remote.exam_date || examDate.value
  targetBand.value = remote.target_band ?? targetBand.value
}

onShow(() => void load())
</script>

<template>
  <view class="settings">
    <view class="intro">
      <text class="intro__label">PREFERENCES</text>
      <text class="intro__title">设置</text>
      <text class="intro__body">目标分和考试日期只影响页面提示，不改变评分标准。</text>
    </view>

    <!-- 目标分 -->
    <view class="card">
      <view class="card__head">
        <text class="card__title">目标分</text>
        <text class="card__note">首页据此显示「差多少」</text>
      </view>
      <picker mode="selector" :range="bandLabels" :value="bandIndex" @change="onBandChange">
        <view class="field" hover-class="field--pressed" :hover-stay-time="80">
          <text class="field__label">目标 band</text>
          <view class="field__right">
            <text class="field__value">{{ bandLabel }}</text>
            <view class="field__chevron" />
          </view>
        </view>
      </picker>
      <text class="card__hint">评分按官方 band descriptor，不会因为目标分高低而放宽或收紧。</text>
    </view>

    <!-- 考试日期 -->
    <view class="card">
      <view class="card__head">
        <text class="card__title">考试日期</text>
        <text class="card__note">{{ examMeta }}</text>
      </view>
      <picker mode="date" :value="pickerValue" @change="onDateChange">
        <view class="field" hover-class="field--pressed" :hover-stay-time="80">
          <text class="field__label">日期</text>
          <view class="field__right">
            <text class="field__value">{{ examDate || '未设置' }}</text>
            <view class="field__chevron" />
          </view>
        </view>
      </picker>
      <view
        v-if="examDate"
        class="card__action"
        hover-class="card__action--pressed"
        :hover-stay-time="80"
        @click="onClearDate"
      >
        <text class="card__action-text">清除日期</text>
      </view>
    </view>

    <view class="save">
      <view
        class="save__btn"
        :class="{ 'save__btn--busy': saving }"
        hover-class="save__btn--pressed"
        :hover-stay-time="80"
        @click="save"
      >
        <text class="save__text">{{ saving ? '保存中…' : '保存' }}</text>
      </view>
      <text v-if="savedTip" class="save__tip">{{ savedTip }}</text>
    </view>
  </view>
</template>

<style lang="scss" scoped>
.settings {
  @include page-shell;
  padding: $page-top $page-x 120rpx;
}

/* ---- 页头 ---- */
.intro {
  display: block;
  margin-bottom: $sp-6;
}

.intro__label {
  display: block;
  @include label;
}

.intro__title {
  display: block;
  margin-top: $sp-3;
  font-family: $font-cn;
  font-size: $fs-h1;
  font-weight: $fw-semibold;
  line-height: $lh-h1;
  letter-spacing: $ls-wide;
  color: $ink-900;
}

.intro__body {
  display: block;
  margin-top: $sp-3;
  font-family: $font-cn;
  font-size: $fs-body-sm;
  line-height: $lh-body;
  color: $ink-600;
}

/* ---- 卡片 ---- */
.card {
  display: block;
  margin-bottom: $sp-5;
  padding: $sp-5;
  background: $paper-000;
  border-radius: $r-0;
  box-shadow: $shadow-card;
}

.card__head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  margin-bottom: $sp-4;
}

.card__title {
  font-family: $font-cn;
  font-size: $fs-h3;
  font-weight: $fw-semibold;
  color: $ink-900;
}

.card__note {
  @include meta;
}

.card__hint {
  display: block;
  margin-top: $sp-4;
  font-family: $font-cn;
  font-size: $fs-caption;
  line-height: $lh-tight;
  color: $ink-500;
}

.card__action {
  margin-top: $sp-3;
}

.card__action--pressed {
  opacity: 0.6;
}

.card__action-text {
  font-family: $font-cn;
  font-size: $fs-caption;
  color: $ink-600;
  text-decoration: underline;
  text-underline-offset: 6rpx;
  text-decoration-thickness: 1px;
}

/* ---- 可点行 ---- */
.field {
  display: flex;
  align-items: center;
  justify-content: space-between;
  min-height: 88rpx;
  padding: 0 $sp-4;
  background: $paper-050;
  border-radius: $r-2;
}

.field--pressed {
  background: $paper-200;
}

.field__label {
  font-family: $font-cn;
  font-size: $fs-body-sm;
  color: $ink-700;
}

.field__right {
  display: flex;
  align-items: center;
}

.field__value {
  font-family: $font-en;
  font-size: $fs-body-sm;
  font-weight: $fw-medium;
  font-variant-numeric: tabular-nums;
  color: $ink-900;
}

.field__chevron {
  width: 14rpx;
  height: 14rpx;
  margin-left: $sp-3;
  border-right: 1px solid $paper-400;
  border-bottom: 1px solid $paper-400;
  transform: rotate(-45deg); /* 只有右+下描边、-45° 才是 V 形 */
}

/* ---- 保存 ---- */
.save {
  margin-top: $sp-7;
}

.save__btn {
  display: flex;
  align-items: center;
  justify-content: center;
  min-height: 96rpx;
  background: $accent-500;
  border-radius: $r-2;
  box-shadow: $shadow-card-lg;
}

.save__btn--pressed {
  background: $accent-600;
}

.save__btn--busy {
  background: $accent-300;
}

.save__text {
  font-family: $font-cn;
  font-size: $fs-body;
  font-weight: $fw-semibold;
  color: $paper-000;
}

.save__tip {
  display: block;
  margin-top: $sp-3;
  text-align: center;
  font-family: $font-cn;
  font-size: $fs-caption;
  color: $ink-600;
}
</style>
