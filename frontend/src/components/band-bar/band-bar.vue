<script setup lang="ts">
/**
 * band-bar · 单项分数刻度尺（附录 C.12）
 *
 * 语义是「位置」：我站在 1–9 的哪一格，不是「完成了百分之几」。
 * 所以它不是圆环、不是进度条：发丝基线（hairline）+ 3rpx 朱砂游标 + 3 段短竖线目标标记。
 *
 * 坐标映射（v1.2 修正，唯一正确写法）：pos(b) = (b - 1) / 8 * 100
 * band 1 → 0%，band 5 → 50%，band 9 → 100%。写成 b/9 会让 9 分停在 89%。
 *
 * 强制配套：本组件自带 yl-quote 评语位。「任何 BandBar 下方不允许为空」是硬规则，
 * 所以 comment 为空时页面不应渲染本组件。
 */
import { computed } from 'vue'

const props = withDefaults(
  defineProps<{
    labelEn?: string
    labelCn?: string
    band?: number | null
    target?: number | null
    /** AI 评语，走引文块 */
    comment?: string
    /** 该维度的原文引文（后端已逐条校验过确实出自本次转写） */
    evidence?: string[]
  }>(),
  { labelEn: '', labelCn: '', band: null, target: null, comment: '', evidence: () => [] },
)

const evidenceList = computed(() => (props.evidence || []).map((q) => String(q).trim()).filter(Boolean))

/** 点引文 → 交给报告页在「转写全文」里定位这一句（B2）。组件自己不知道全文在哪。 */
const emit = defineEmits<{ (e: 'locate', quote: string): void }>()

const clamp = (b: number) => Math.min(9, Math.max(1, b))
const pos = (b: number) => ((clamp(b) - 1) / 8) * 100

const scoreText = computed(() => (props.band == null ? '—' : Number(props.band).toFixed(1)))
const fillPos = computed(() => (props.band == null ? 0 : pos(props.band)))
const goalPos = computed(() => (props.target == null ? -1 : pos(props.target)))
const ariaText = computed(() => {
  const cn = props.labelCn || props.labelEn
  if (props.band == null) return `${cn} 暂无评分`
  const gap = props.target != null && props.target > props.band ? '，未达标' : ''
  return `${cn} ${Number(props.band).toFixed(1)} 分${props.target != null ? `，目标 ${Number(props.target).toFixed(1)} 分` : ''}${gap}`
})
</script>

<template>
  <view class="bb">
    <!-- label + 读数：共用一条基线，四格才能读成一条栏 -->
    <view class="bb__head">
      <text class="bb__label">{{ labelEn }}</text>
      <text class="bb__score">{{ scoreText }}</text>
    </view>
    <text class="bb__cn">{{ labelCn }}</text>

    <!-- 刻度尺本身是纯图形，读屏交给下面的隐藏等价文本 -->
    <view class="bb__scale" aria-hidden="true">
      <view class="bb__baseline" />
      <view class="bb__fill" :style="{ width: fillPos + '%' }" />
      <view class="bb__ticks">
        <view v-for="i in 9" :key="i" class="bb__tick" />
      </view>
      <view v-if="goalPos >= 0" class="bb__goal" :style="{ left: goalPos + '%' }">
        <view v-for="i in 3" :key="i" class="bb__dash" />
      </view>
      <view v-if="band != null" class="bb__mark" :style="{ left: fillPos + '%' }">
        <view class="bb__tri" />
        <view class="bb__cursor" />
      </view>
    </view>

    <!-- 图形承载信息 → 等价文字必须在 DOM 里（v1.3 硬规则 6）。容器上的 aria-label 小程序不可靠 -->
    <text class="sr-only">{{ ariaText }}</text>

    <view v-if="comment" class="bb__comment">
      <yl-quote :text="comment" />
    </view>

    <!-- 证据：AI 评语说的是「你的哪句话」。引文是英文原文，所以走英文栈 + 细线，
         与上面中文评语的 3rpx 墨色竖线区分开（这里是引文，不是评语） -->
    <view v-if="evidenceList.length" class="bb__ev">
      <text
        v-for="(q, i) in evidenceList"
        :key="i"
        class="bb__ev-txt"
        @tap="emit('locate', q)"
      >“{{ q }}”</text>
    </view>
  </view>
</template>

<style lang="scss" scoped>
.bb {
  margin-bottom: $sp-8;
}

.bb:last-child {
  margin-bottom: 0;
}

.bb__head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
}

.bb__label {
  @include label;
  flex: 1;
  @include ellipsis;
}

.bb__score {
  @include num($fs-h3, $fw-medium);
  flex-shrink: 0;
  margin-left: $sp-4;
}

.bb__cn {
  display: block;
  margin-top: $sp-1;
  font-family: $font-cn;
  font-size: $fs-label;
  color: $ink-600;
}

.bb__scale {
  position: relative;
  height: 40rpx;
  margin-top: $sp-3;
}

.bb__baseline {
  @include hairline($paper-300);
  position: absolute;
  left: 0;
  right: 0;
  top: 18rpx;
}

.bb__ticks {
  position: absolute;
  left: 0;
  right: 0;
  top: 12rpx;
  height: 6rpx;
  display: flex;
  justify-content: space-between;
}

.bb__tick {
  @include hairline-v($paper-400, 6rpx);
}

.bb__fill {
  position: absolute;
  left: 0;
  top: 8rpx;
  height: 4rpx;
  min-width: 4rpx; /* band 1 时宽度为 0，兜底避免填充完全消失 */
  background-color: $ink-900;
}

.bb__goal {
  position: absolute;
  top: 6rpx;
  height: 6rpx;
  display: flex;
  /* 按自身布局宽度居中：三段的盒宽随 hairline-v 的 1px 变化，写死 rpx 会偏 */
  transform: translateX(-50%);
}

.bb__dash {
  @include hairline-v($ink-600, 6rpx);
  margin-right: 3rpx;
}

.bb__dash:last-child {
  margin-right: 0;
}

.bb__mark {
  position: absolute;
  top: 0;
  width: 3rpx;
  height: 24rpx;
  /* 居中补偿。−1.5rpx（游标宽 3rpx 的一半）与 −50% 等价，两种写法都合法；
     具名豁免清单见 docs/DESIGN_SYSTEM.md v1.7.3 C.0 ⑤ @ 2a63cc8。
     注意位移必须写在 scaleX 左侧，否则会被缩放吃掉。 */
  transform: translateX(-1.5rpx);
}

.bb__tri {
  position: absolute;
  top: 0;
  left: 50%;
  margin-left: -5rpx;
  width: 0;
  height: 0;
  border-left: 5rpx solid transparent;
  border-right: 5rpx solid transparent;
  border-top: 6rpx solid $accent-500;
}

.bb__cursor {
  position: absolute;
  top: 6rpx;
  left: 0;
  width: 3rpx;
  height: 18rpx;
  background-color: $accent-500;
}

.bb__comment {
  margin-top: $sp-4;
}

/* 证据引文：1px 描边 + 英文栈。不用 quote-block 的 3rpx 墨线，
   是因为那条线在本页的含义是「这是 AI 写的」，而这里是考生自己说过的原话。 */
.bb__ev {
  margin-top: $sp-3;
  padding-left: $sp-5;
  border-left: 1px solid $paper-300;
}

.bb__ev-txt {
  display: block;
  font-family: $font-en;
  font-size: $fs-caption;
  line-height: $lh-body;
  color: $ink-600;
}

.bb__ev-txt + .bb__ev-txt {
  margin-top: $sp-2;
}

.sr-only {
  @include sr-only;
}
</style>
