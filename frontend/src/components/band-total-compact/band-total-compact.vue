<script setup lang="ts">
/**
 * band-total-compact · 首页分数对照块（附录 C.11）
 *
 * 与报告页 band-total 同一符号（双规则线），信息量减半。
 * **零朱砂**：首页不是批改场景，「目标高于当前」在这里只是普通差值陈述，
 * 不是「评分未达标标记」——白名单第 3 项限定在评分刻度上，首页用它就是装饰性强调。
 * 所以刻度是 BandBar 的无游标变体：4rpx 墨色填充 + paper-400 目标虚线。
 */
import { computed } from 'vue'

const props = withDefaults(
  defineProps<{
    band?: number | null
    target?: number | null
    /** label 行右端：距考试 12 天 / 考 2025-06-14 */
    headMeta?: string
    /** 双规则线下方的等宽说明：差 0.5 · 上次 2025-03-14 21:08 */
    note?: string
    emptyTitle?: string
    emptyHint?: string
  }>(),
  {
    band: null,
    target: null,
    headMeta: '',
    note: '',
    emptyTitle: '尚未测过',
    emptyHint: '先做一次，拿到你的第一份成绩单',
  },
)

const clamp = (b: number) => Math.min(9, Math.max(1, b))
const pos = (b: number) => ((clamp(b) - 1) / 8) * 100

const isEmpty = computed(() => props.band == null)
const bandText = computed(() => (props.band == null ? '' : Number(props.band).toFixed(1)))
const targetText = computed(() => (props.target == null ? '' : Number(props.target).toFixed(1)))
const fillPos = computed(() => (props.band == null ? 0 : pos(props.band)))
const goalPos = computed(() => (props.target == null ? -1 : pos(props.target)))
</script>

<template>
  <view class="btc">
    <view class="btc__head">
      <text class="btc__label">ESTIMATED BAND</text>
      <text v-if="headMeta" class="btc__meta">{{ headMeta }}</text>
    </view>

    <!-- 无记录：分数位保留（双规则线标记的是「这里是分数位」，不是「这里有分数」） -->
    <view v-if="isEmpty" class="btc__empty">
      <text class="btc__empty-title">{{ emptyTitle }}</text>
      <text class="btc__empty-hint">{{ emptyHint }}</text>
    </view>

    <view v-else class="btc__value">
      <text class="btc__num">{{ bandText }}</text>
      <text v-if="targetText" class="btc__arrow">→</text>
      <text v-if="targetText" class="btc__target">{{ targetText }}</text>
    </view>

    <view v-if="!isEmpty" class="btc__scale" aria-hidden="true">
      <view class="btc__baseline" />
      <view class="btc__fill" :style="{ width: fillPos + '%' }" />
      <view class="btc__ticks">
        <view v-for="i in 9" :key="i" class="btc__tick" />
      </view>
      <view v-if="goalPos >= 0" class="btc__goal" :style="{ left: goalPos + '%' }">
        <view v-for="i in 3" :key="i" class="btc__dash" />
      </view>
    </view>

    <score-rule />

    <text v-if="note" class="btc__note">{{ note }}</text>
  </view>
</template>

<style lang="scss" scoped>
.btc {
  padding: $sp-7 0 $sp-6;
}

.btc__head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  margin-bottom: $sp-3;
}

.btc__label {
  @include label;
  flex: 1;
  @include ellipsis;
}

.btc__meta {
  @include meta;
  flex-shrink: 0;
  margin-left: $sp-4;
}

.btc__value {
  display: flex;
  align-items: baseline;
}

.btc__num {
  @include num($fs-display, $fw-light);
  line-height: $lh-display;
}

.btc__arrow {
  margin: 0 $sp-3;
  font-family: $font-cn; /* 箭头/分隔符用中文栈，等宽箭头字形在安卓上会变丑 */
  font-size: $fs-body-sm;
  color: $ink-500;
}

.btc__target {
  font-family: $font-en;
  font-size: $fs-body-sm;
  font-weight: $fw-medium;
  letter-spacing: $ls-wide;
  font-variant-numeric: tabular-nums;
  color: $ink-600;
}

.btc__empty {
  padding-bottom: $sp-2;
}

.btc__empty-title {
  display: block;
  font-family: $font-cn;
  font-size: $fs-h3;
  font-weight: $fw-semibold;
  color: $ink-900;
}

.btc__empty-hint {
  display: block;
  margin-top: $sp-2;
  font-family: $font-cn;
  font-size: $fs-body-sm;
  line-height: $lh-body;
  color: $ink-600;
}

.btc__scale {
  position: relative;
  height: 22rpx;
  margin: $sp-5 0 $sp-2;
}

.btc__baseline {
  @include hairline($paper-300);
  position: absolute;
  left: 0;
  right: 0;
  top: 9rpx;
}

.btc__fill {
  position: absolute;
  left: 0;
  top: 3rpx;
  height: 4rpx;
  min-width: 4rpx;
  background-color: $ink-900;
}

.btc__ticks {
  position: absolute;
  left: 0;
  right: 0;
  top: 3rpx;
  height: 6rpx;
  display: flex;
  justify-content: space-between;
}

.btc__tick {
  @include hairline-v($paper-400, 6rpx);
}

.btc__goal {
  position: absolute;
  top: 0;
  height: 12rpx;
  display: flex;
  /* 按自身布局宽度居中：盒宽随 hairline-v 的 1px 变化，写死 rpx 会偏 */
  transform: translateX(-50%);
}

.btc__dash {
  @include hairline-v($ink-600, 12rpx);
  margin-right: 3rpx;
}

.btc__dash:last-child {
  margin-right: 0;
}

.btc__note {
  display: block;
  @include meta;
  font-variant-numeric: tabular-nums;
  line-height: 1.6;
}
</style>
