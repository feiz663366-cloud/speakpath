<script setup lang="ts">
/**
 * yl-meta · 等宽 metadata 行
 *
 * 只承载「机器读数」：日期 2025-03-14、时长 1:12、计数 4 次、差值 0.5、
 * 报告编号、题号 PART 2/3 ……
 * 禁止承载 AI 评语里的数字（评语里的数字必须用中文栈跟随正文流）。
 */
withDefaults(
  defineProps<{
    text?: string
    align?: 'left' | 'right' | 'between'
  }>(),
  { text: '', align: 'left' },
)
</script>

<template>
  <view class="yl-meta" :class="`yl-meta--${align}`">
    <text class="yl-meta__txt"><slot>{{ text }}</slot></text>
  </view>
</template>

<style lang="scss" scoped>
.yl-meta {
  display: flex;
  align-items: baseline;
}

.yl-meta--left {
  justify-content: flex-start;
}

.yl-meta--right {
  justify-content: flex-end;
}

.yl-meta--between {
  justify-content: space-between;
}

.yl-meta__txt {
  @include meta;
  display: block;
  font-variant-numeric: tabular-nums;
}
</style>
