<script setup lang="ts">
/**
 * timer · 沉浸页计时器（附录 C.18，唯一口径）
 *
 * 四条红线，改任何一条都会退回已被否决的方案：
 *   1. font-weight 恒 400 —— 否决「30 秒加字重」（字重必改字面宽度）
 *   2. color 恒 $ink-900 —— 否决「30 秒变红」（朱砂白名单无此用途）
 *   3. 容器高度恒 139rpx，caption 用 visibility 而不是 v-if/display
 *      —— 否决「改布局做强调」，跳动的成本和变色同质
 *   4. caption 文案等长（「还剩 30 秒」↔「还剩 10 秒」）
 *
 * 为什么 caption 不能 v-if：它出现的那一帧块高从 108rpx 变 139rpx，
 * 整页会往下推一次 —— 恰好违反我们否决变色时给出的理由。
 *
 * 格式恒为 mm:ss 两位补零，保证 9 分钟内字宽完全一致。
 * 显示哪个数字由页面决定（朝上计时的已用秒 / Part 2 准备的剩余秒）。
 */
import { computed } from 'vue'

const props = withDefaults(
  defineProps<{
    /** 要显示的秒数，页面决定是「已用」还是「剩余」 */
    seconds?: number
    /** 空字符串 = 不显示。非空即常驻，不闪 */
    caption?: string
  }>(),
  { seconds: 0, caption: '' },
)

const text = computed(() => {
  const total = Math.max(0, Math.floor(props.seconds || 0))
  const m = Math.floor(total / 60)
  const s = total % 60
  return `${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}`
})
</script>

<template>
  <view class="tm">
    <text class="tm__num">{{ text }}</text>
    <!-- 隐藏时仍占位：visibility 不退出布局，也不被读屏朗读 -->
    <text class="tm__cap" :class="{ 'tm__cap--on': !!caption }">{{ caption }}</text>
  </view>
</template>

<style lang="scss" scoped>
.tm {
  display: flex;
  flex-direction: column;
  align-items: center;
  height: 139rpx; /* 96 + 12 + 31，恒定，caption 出现时不推挤任何东西 */
}

.tm__num {
  font-family: $font-en;
  font-size: $fs-display; /* 96rpx */
  font-weight: $fw-regular; /* 恒 400，不随状态变化 */
  line-height: 1;
  letter-spacing: $ls-tight;
  font-variant-numeric: tabular-nums; /* 必开：秒数跳动时整行不位移 */
  font-feature-settings: 'tnum' 1;
  color: $ink-900; /* 恒墨色，不随状态变化 */
}

.tm__cap {
  display: block;
  box-sizing: border-box;
  height: 31rpx;
  margin-top: $sp-3; /* 12rpx */
  line-height: 31rpx;
  font-family: $font-cn;
  font-size: $fs-caption; /* 22rpx */
  font-weight: $fw-regular; /* 不加字重 */
  color: $ink-600; /* 不用朱砂 */
  visibility: hidden; /* 占位但不可见 */
}

.tm__cap--on {
  visibility: visible;
}
</style>
