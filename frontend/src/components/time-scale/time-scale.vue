<script setup lang="ts">
/**
 * time-scale · 时长尺 0–2:00（附录 C.9）
 *
 * 与 BandBar 是两台不同的仪器，代码层不复用游标样式：
 *   BandBar  = 分数尺，语义是「位置」，主体发丝基线 + 3rpx 朱砂游标
 *   TimeScale= 时长尺，语义是「长度」，主体 4rpx 从 0 生长的填充条，**无朱砂**
 *
 * 目标 2:00 线用 ink-600，永不用朱砂：时长不足属「内容未完成」，不是「评分未达标」。
 * 静默标记叠在轨道下方（top:8rpx），不叠在墨色填充上，否则会被读成游标。
 */
import { computed } from 'vue'

const props = withDefaults(
  defineProps<{
    durationSec?: number
    targetSec?: number
    /** 静默位置（秒），从录音起点算 */
    silences?: number[]
    leftLabel?: string
    rightLabel?: string
  }>(),
  {
    durationSec: 0,
    targetSec: 120,
    silences: () => [],
    leftLabel: '0:00',
    rightLabel: '2:00',
  },
)

const durPct = computed(() => {
  const target = props.targetSec || 120
  return Math.min(100, Math.max(0, (props.durationSec / target) * 100))
})

const silencePos = computed(() => {
  const target = props.targetSec || 120
  return (props.silences || [])
    .filter((s) => s >= 0 && s <= target)
    .map((s) => (s / target) * 100)
})

/**
 * 图形承载信息 → 等价文字必须把关键量说全（v1.3 硬规则 6）：
 * 「差 48 秒」必须读出来，不能只读刻度。
 */
const srText = computed(() => {
  const target = props.targetSec || 120
  const said = Math.max(0, Math.round(props.durationSec || 0))
  const diff = Math.round(target - said)
  const fmt = (sec: number) => {
    const m = Math.floor(sec / 60)
    const s = sec % 60
    return m > 0 ? `${m} 分 ${s} 秒` : `${s} 秒`
  }
  const base = `独白时长 ${fmt(said)}，目标 ${fmt(target)}`
  const gap = diff > 0 ? `，差 ${diff} 秒` : diff === 0 ? '，刚好说满' : `，超出 ${-diff} 秒`
  const silent = props.silences?.length ? `，有 ${props.silences.length} 处超过 2 秒的停顿` : ''
  return `${base}${gap}${silent}`
})
</script>

<template>
  <view class="ts">
    <view class="ts__rail" aria-hidden="true">
      <view class="ts__track" />
      <view class="ts__fill" :style="{ width: durPct + '%' }" />
      <view class="ts__target" />
      <view
        v-for="(p, i) in silencePos"
        :key="i"
        class="ts__silence"
        :style="{ left: p + '%' }"
      />
    </view>
    <view class="ts__axis" aria-hidden="true">
      <text class="ts__ax">{{ leftLabel }}</text>
      <text class="ts__ax">{{ rightLabel }}</text>
    </view>
    <text class="sr-only">{{ srText }}</text>
  </view>
</template>

<style lang="scss" scoped>
.ts__rail {
  position: relative;
  height: 16rpx;
}

.ts__track {
  position: absolute;
  left: 0;
  right: 0;
  top: 0;
  height: 4rpx;
  background-color: $paper-200;
}

.ts__fill {
  position: absolute;
  left: 0;
  top: 0;
  height: 4rpx;
  background-color: $ink-900;
}

.ts__target {
  position: absolute;
  right: 0;
  top: -6rpx;
  width: 1px;
  height: 16rpx;
  background-color: $ink-600;
  transform: scaleX(0.5);
  transform-origin: 50% 50%;
}

.ts__silence {
  position: absolute;
  top: 8rpx; /* 在 0–4rpx 填充条下方，不重叠 */
  width: 1px;
  height: 8rpx;
  background-color: $paper-400;
  /* 先按 1px 盒宽缩放，再左移半个盒宽（-50% 解析的是元素自身宽度），
     视觉中心正好落在 left: N% 上。顺序不能反。 */
  transform: translateX(-50%) scaleX(0.5);
  transform-origin: 50% 50%;
}

.ts__axis {
  display: flex;
  justify-content: space-between;
  margin-top: $sp-2;
}

.ts__ax {
  @include meta;
}

.sr-only {
  @include sr-only;
}
</style>
