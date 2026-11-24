<script setup lang="ts">
/**
 * score-rule · 双规则线（附录 C.3）
 *
 * 「这是一个测量结果」的专属符号，不是装饰、不是分隔线。
 * 全项目只允许两处引用：band-total（报告总分块）、band-total-compact（首页分数对照块）。
 * 同一屏只能出现一处，且该屏必须有 band 结果。
 * 审计方式：在 src/ 下统计 score-rule 标签的出现次数，结果必须是 2（本注释不算）。
 *
 * 比例固定 2rpx + 12rpx 净距 + 1rpx，不得为了凑高度改成 1rpx+1rpx 或加大空隙。
 * 符号只有保持不变才成为符号。
 */
</script>

<template>
  <view class="score-rule" aria-hidden="true" />
</template>

<style lang="scss" scoped>
.score-rule {
  box-sizing: border-box;
  height: 15rpx; /* 2 + 12 + 1 */
  border-top: 2rpx solid $ink-900;
  border-bottom: 1rpx solid $ink-900;
  margin: $sp-3 0;
}
</style>
