<script setup lang="ts">
/**
 * yl-section · 分节（晴页蓝：白卡形态）
 *
 * 结构：白卡（$r-0 + $shadow-card-lg + $sp-6 内边距）→ 标题行 → $sp-5 → 内容
 * 节与节之间靠卡边界 + 24rpx 间距分隔，不再画节顶发丝线。
 *
 * 历史：v1「纸面」形态下这里是一道 1rpx 分隔线、无卡片无阴影（纸面上不存在悬浮）。
 * 「晴页蓝」定案后改为白卡，`.sec__rule` 节点保留但不再绘制，便于回退。
 * ⚠ 本组件当前唯一消费者是 `pages/report/report.vue`；若将来有页面要「纸面分节」，
 *   应新增变体而不是把这里的卡片改回去。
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
  margin-top: $sp-5; /* 24rpx：卡与卡之间的蓝底留白 */
  padding: $sp-6;
  background: $paper-000;
  border-radius: $r-0;
  box-shadow: $shadow-card-lg;
}

.sec--first {
  margin-top: 0;
}

/* 卡边界已经承担节间分隔：节顶那道发丝线留在卡内会变成贴着内边距的悬空横线。
   节点与 hairline mixin 都保留（只是不绘制），需要回退纸面形态时删掉这一行即可。 */
.sec__rule {
  display: none;
}

.sec__head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  margin-bottom: $sp-5;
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
