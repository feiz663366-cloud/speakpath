<script setup lang="ts">
/**
 * yl-section · 分节（替代「卡片」的核心结构，附录 C.2）
 *
 * 结构：1rpx 分隔线 → 32rpx → 标题行 → 32rpx → 内容
 * 上线与标题之间 32rpx、与上一节之间 56rpx —— 上大下小，印刷排版的默认节奏。
 * 不使用卡片、不使用阴影：纸面上不存在悬浮。
 *
 * `source` 承载「标题里的来源词」（如 RHYTHM · 实测）：
 * 只有当**该节内全部读数同源**时才可传，混源必须拆成两节。
 * 中文、20rpx、ink-500，不重复英文（英文只在紧贴数值的标签上出现）。
 */
withDefaults(
  defineProps<{
    /** 英文栏目标签，全大写（组件内自动 uppercase） */
    label?: string
    /** 右端等宽 metadata，如「3 项」「共 7 处」 */
    meta?: string
    /** 标题里的来源词，只传中文，如「实测」 */
    source?: string
    /** 页面第一个分节传 true：不画上线、不留 56rpx 上间距 */
    first?: boolean
  }>(),
  { label: '', meta: '', source: '', first: false },
)
</script>

<template>
  <view class="sec" :class="{ 'sec--first': first }">
    <view v-if="!first" class="sec__rule" />
    <view v-if="label || meta" class="sec__head">
      <view class="sec__title">
        <text class="sec__label">{{ label }}</text>
        <text v-if="source" class="sec__src">· {{ source }}</text>
      </view>
      <text v-if="meta" class="sec__meta">{{ meta }}</text>
    </view>
    <view class="sec__body"><slot /></view>
  </view>
</template>

<style lang="scss" scoped>
.sec {
  margin-top: $sp-8; /* 56rpx */
}

.sec--first {
  margin-top: 0;
}

.sec__rule {
  @include hairline($border-hairline);
}

.sec__head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  padding-top: $sp-6; /* 线上方 56rpx、线下方 32rpx */
  margin-bottom: $sp-6;
}

.sec--first .sec__head {
  padding-top: 0;
}

.sec__title {
  display: flex;
  align-items: baseline;
  flex: 1;
  min-width: 0;
}

.sec__label {
  @include label;
  flex-shrink: 0;
  max-width: 100%;
  @include ellipsis;
}

.sec__src {
  @include src-in-title;
  flex-shrink: 0;
  margin-left: $sp-2;
}

.sec__meta {
  @include meta;
  flex-shrink: 0;
  margin-left: $sp-4;
}
</style>
