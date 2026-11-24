<script setup lang="ts">
/**
 * yl-quote · 引文块（AI 评语的唯一形态，附录 C.14）
 *
 * 3rpx 墨色竖线（是墨色不是灰色）+ 24rpx 缩进 + 26rpx / 行高 1.9 / ink-700。
 * 报告页全部 AI 评语、逐句改写的原因、下次练习建议都走这里。
 *
 * 内部禁止：等宽字体、ink-500 以下的灰、任何数字套 .num。
 * 引文块本身就是「这是有人写的」的来源信号，不需要再加标签。
 */
withDefaults(defineProps<{ text?: string }>(), { text: '' })
</script>

<template>
  <view class="quote">
    <text class="quote__txt"><slot>{{ text }}</slot></text>
  </view>
</template>

<style lang="scss" scoped>
.quote {
  @include quote-block;
}

.quote__txt {
  display: block;
  font-family: $font-cn; /* 反向硬规则：评语里的数字也用中文栈 */
  font-size: $fs-body-sm;
  line-height: $lh-loose;
  color: $ink-700;
}
</style>
