<script setup lang="ts">
/**
 * band-total · 总分块（附录 C.10）
 *
 * 「分数结果」的专属符号：双规则线（2rpx + 12rpx + 1rpx）。全项目只有这里
 * 和 band-total-compact 用它，同屏最多一处。
 *
 * 口径硬要求：label 写 ESTIMATED BAND（不是 OVERALL BAND），
 * 且「3 项平均 · 不含发音」必须和分数在同一个视觉单元里，不能只写在折叠说明里。
 * 全屏来源标签只有两枚，这里挂的是「换算 DERIVED」。
 */
import { computed } from 'vue'

const props = withDefaults(
  defineProps<{
    label?: string
    band?: number | null
    /** 雅思官方 descriptor 词汇，由后端定档后下发 */
    descriptor?: string
    target?: number | null
    gap?: number | null
    dateText?: string
    durationText?: string
    /** 总分口径，必须与分数同块可读 */
    caliber?: string
    srcCn?: string
    srcEn?: string
  }>(),
  {
    label: 'ESTIMATED BAND',
    band: null,
    descriptor: '',
    target: null,
    gap: null,
    dateText: '',
    durationText: '',
    caliber: '3 项平均 · 不含发音',
    srcCn: '换算',
    srcEn: 'DERIVED',
  },
)

const bandText = computed(() => (props.band == null ? '—' : Number(props.band).toFixed(1)))

const metaText = computed(() => {
  const parts: string[] = []
  if (props.target != null) parts.push(`目标 ${Number(props.target).toFixed(1)}`)
  if (props.gap != null) parts.push(`差 ${Number(props.gap).toFixed(1)}`)
  if (props.dateText) parts.push(props.dateText)
  if (props.durationText) parts.push(props.durationText)
  if (props.caliber) parts.push(props.caliber)
  return parts.join(' · ')
})
</script>

<template>
  <view class="bt">
    <view class="bt__head">
      <text class="bt__label">{{ label }}</text>
    </view>

    <!-- 来源标签贴在读数行：标签必须落在读数值的同一视线落点上（IA §6.2 机制二）。
         放到上方 label 行等于图例位，离 96rpx 的数字约 110rpx，关联会丢。 -->
    <view class="bt__value">
      <text class="bt__num">{{ bandText }}</text>
      <text v-if="descriptor" class="bt__desc">{{ descriptor }}</text>
      <text class="bt__src">
        <text class="bt__src-cn">{{ srcCn }}</text>
        <text class="bt__src-en">{{ srcEn }}</text>
      </text>
    </view>

    <score-rule />

    <text class="bt__meta">{{ metaText }}</text>
  </view>
</template>

<style lang="scss" scoped>
.bt {
  padding: $sp-7 0 $sp-6;
}

.bt__head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  margin-bottom: $sp-3;
}

.bt__label {
  @include label;
  flex: 1;
  @include ellipsis;
}

.bt__src {
  flex-shrink: 0;
  margin-left: auto; /* 行内推右端：仍是数字那一行的基线，不再跑到 label 行 */
  padding-left: $sp-4;
}

.bt__src-cn {
  @include src-tag;
  font-family: $font-cn;
  font-size: $fs-label;
}

.bt__src-en {
  @include src-tag;
  margin-left: $sp-1;
}

.bt__value {
  display: flex;
  align-items: baseline; /* 96rpx 与 22rpx 混排必须按基线，不能用 flex-end */
}

.bt__num {
  @include num($fs-display, $fw-light);
  line-height: $lh-display;
}

.bt__desc {
  flex-shrink: 0;
  margin-left: $sp-4;
  font-family: $font-en;
  font-size: $fs-caption;
  font-weight: $fw-medium;
  letter-spacing: $ls-wide;
  color: $ink-600;
}

.bt__meta {
  display: block;
  @include meta;
  font-variant-numeric: tabular-nums;
  line-height: 1.6;
}
</style>
