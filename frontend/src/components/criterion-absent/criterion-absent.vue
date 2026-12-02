<script setup lang="ts">
/**
 * criterion-absent · 无读数格（发音 · 暂不评分，附录 C.13）
 *
 * 核心原则：没有读数，就不能画刻度尺。一条 1–9 的尺 + 一枚游标，
 * 即使标着「暂不评分」，也已经在暗示「这里有一个位置」，用户会自己脑补一个数。
 * 所以刻度尺的位置换成一条 1rpx 虚线 —— 「公文里没填的字段」。
 *
 * 也不藏起来：留在原位、形态明显不同，才是诚实。四格只对齐节奏
 * （左边缘 / label 基线 / 中文名基线 / 下边距），不对齐高度。
 */
import { ref } from 'vue'

type Measure = { k: string; v: string }

withDefaults(
  defineProps<{
    labelEn?: string
    labelCn?: string
    statusText?: string
    measures?: Measure[]
    note?: string
    linkText?: string
  }>(),
  {
    labelEn: 'PRONUNCIATION',
    labelCn: '发音',
    statusText: '暂不评分',
    measures: () => [],
    note: '这些是录音的客观测量，不代表发音水平。',
    linkText: '为什么没有发音分 →',
  },
)

const open = ref(false)
</script>

<template>
  <view class="ca">
    <!-- 与三维之间完全相同的 1rpx 分隔线，不加重：这一格信息量最少，
         用更重的线去框它会让视觉权重与信息权重反向 -->
    <view class="ca__rule" aria-hidden="true" />
    <view class="ca__head">
      <text class="ca__label">{{ labelEn }}</text>
      <text class="ca__na">{{ statusText }}</text>
    </view>
    <text class="ca__cn">{{ labelCn }}</text>

    <!-- 空字段虚线：纯装饰，读屏跳过（「没有分」这个事实由文字承载） -->
    <view class="ca__blank" aria-hidden="true" />

    <view v-if="measures.length" class="ca__rows">
      <view
        v-for="m in measures"
        :key="m.k"
        class="ca__row"
      >
        <text class="ca__k">{{ m.k }}</text>
        <text class="ca__v">{{ m.v }}</text>
      </view>
      <!-- v1.3：来源标签紧跟值列、右对齐，与值列同一条右竖轴；不上标题行 -->
      <view class="ca__srcrow">
        <text class="ca__src">实测 MEASURED</text>
      </view>
    </view>

    <text v-if="note" class="ca__note">{{ note }}</text>

    <text v-if="linkText" class="ca__link" @click="open = !open">{{ linkText }}</text>

    <view v-if="open" class="ca__explain">
      <text class="ca__explain-txt">
        发音分需要音素级评测（逐音节比对标准发音），当前没有接入该能力，所以不出分。
      </text>
      <text class="ca__explain-txt">
        接入第三方发音评测后可开放，届时总分改为四项平均。
      </text>
    </view>
  </view>
</template>

<style lang="scss" scoped>
.ca {
  margin-top: $sp-5;
  padding: $sp-6;
  background: $paper-000;
  border-radius: $r-0;
  box-shadow: $shadow-card;
}

/* 晴页蓝卡片化：这一格与相邻卡片之间由卡边界 + 24rpx 间距分隔，
   原来作为「节顶上线」的 1rpx 线留在卡内会变成悬空横线，故不再绘制。
   ⚠ 只隐藏线，不删除节点：.ca__blank 的「空字段虚线」语义与之无关，保持原样。 */
.ca__rule {
  display: none;
}

.ca__head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
}

.ca__label {
  @include label;
  flex: 1;
  @include ellipsis;
}

.ca__na {
  @include meta;
  flex-shrink: 0;
  margin-left: $sp-4;
}

.ca__cn {
  display: block;
  margin-top: $sp-1;
  font-family: $font-cn;
  font-size: $fs-label;
  color: $ink-600;
}

.ca__blank {
  @include blank-field;
  margin: $sp-5 0;
}

.ca__rows {
  display: block;
}

.ca__row {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  height: 44rpx;
}

.ca__k {
  font-family: $font-cn;
  font-size: $fs-body-sm;
  color: $ink-600;
}

.ca__v {
  font-family: $font-meta;
  font-size: $fs-body-sm;
  letter-spacing: $ls-meta;
  font-variant-numeric: tabular-nums;
  color: $ink-900;
}

.ca__srcrow {
  display: flex;
  justify-content: flex-end;
  margin-top: $sp-3;
}

.ca__src {
  @include src-tag;
}

.ca__note {
  display: block;
  margin-top: $sp-5;
  font-family: $font-cn;
  font-size: $fs-caption;
  line-height: $lh-tight;
  color: $ink-500;
  max-width: $prose-max;
}

.ca__link {
  display: inline-block;
  margin-top: $sp-4;
  font-family: $font-cn;
  font-size: $fs-caption;
  color: $ink-900;
  text-decoration: underline;
  text-underline-offset: 6rpx;
  text-decoration-thickness: 1px;
}

.ca__explain {
  margin-top: $sp-4;
}

.ca__explain-txt {
  display: block;
  font-family: $font-cn;
  font-size: $fs-caption;
  line-height: $lh-body;
  color: $ink-600;
}

.ca__explain-txt + .ca__explain-txt {
  margin-top: $sp-2;
}
</style>
