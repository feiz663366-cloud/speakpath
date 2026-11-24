<script setup lang="ts">
/**
 * score-rule · 双规则线（附录 C.3）
 *
 * 「这是一个测量结果」的专属符号，不是装饰、不是分隔线。
 * 全项目只允许两处引用：band-total（报告总分块）、band-total-compact（首页分数对照块）。
 * 同一屏只能出现一处，且该屏必须有 band 结果。
 * 审计方式：在 src/ 下统计 score-rule 标签的出现次数，结果必须是 2（本注释不算）。
 *
 * 结构固定两节点：容器画粗线 + 撑出 15rpx 总高，子节点画细线。
 * 细线必须走 hairline mixin（布局 1px / 绘制 0.5px），不能用容器的下边框写 1rpx——
 * 1rpx 在安卓会被舍入成 0，细线整条消失后这个符号就退化成「一条粗分隔线」。
 * 粗线 2rpx : 细线 0.5px = 2 : 1，比例成立符号才成立。
 *
 * 容器绝不加 transform: scaleY —— 会同时压掉 12rpx 净距和 2:1 比例。
 */
</script>

<template>
  <view class="score-rule" aria-hidden="true">
    <view class="score-rule__thin" />
  </view>
</template>

<style lang="scss" scoped>
.score-rule {
  position: relative;
  box-sizing: border-box;
  height: 15rpx; /* 2 + 12 + 1，符号的总高度写死 */
  border-top: 2rpx solid $ink-900; /* 粗线：3x 屏 = 3 物理像素，无舍入风险 */
  margin: $sp-3 0;
}

.score-rule__thin {
  position: absolute;
  left: 0;
  right: 0;
  bottom: 0;
  @include hairline($ink-900);
}
</style>
