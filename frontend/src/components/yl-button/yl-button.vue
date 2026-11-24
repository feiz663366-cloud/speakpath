<script setup lang="ts">
/**
 * yl-button · 全站按钮
 *
 * 四种形态（DESIGN_SYSTEM §5.2 / 附录 C.5）：
 *   primary   墨色实心，纸白文字（一屏最多一个）
 *   secondary 透明底 + 1px 墨色描边
 *   text      无底无边，墨色文字 + 1px 下划线
 *   danger    1px 朱砂描边 + 朱砂文字（不用红底）
 *
 * 硬规则：按下只换背景色（120ms $ease-out），不缩放、不位移、不加阴影。
 * 小程序端 :active 不可靠，统一走 hover-class。
 */
type Kind = 'primary' | 'secondary' | 'text' | 'danger'

const props = withDefaults(
  defineProps<{
    kind?: Kind
    label?: string
    disabled?: boolean
    /** 是否撑满一行（默认 true；底部固定条里由父级 flex:1 控制时传 false） */
    block?: boolean
  }>(),
  { kind: 'primary', label: '', disabled: false, block: true },
)

const emit = defineEmits<{ (e: 'press'): void }>()

/**
 * 为什么事件名叫 press 而不是 tap：
 * 小程序里自定义组件的原生 tap 会冒泡到组件标签上的 bindtap，
 * 而 $emit('tap') 又会 triggerEvent('tap') —— 两路都会命中，导致一次点击触发两次。
 * 换成非原生事件名（press）后，只有 emit 这一路，小程序与 H5 都不会重复触发。
 */
const onTap = () => {
  if (props.disabled) return
  emit('press')
}
</script>

<template>
  <text
    v-if="kind === 'text'"
    class="yl-btn-text"
    :class="{ 'yl-btn-text--disabled': disabled }"
    @click="onTap"
  >
    <slot>{{ label }}</slot>
  </text>

  <button
    v-else
    class="yl-btn"
    :class="[`yl-btn--${kind}`, { 'yl-btn--block': block, 'yl-btn--disabled': disabled }]"
    :hover-class="disabled ? 'none' : `yl-btn--${kind}-pressed`"
    :hover-stay-time="80"
    :disabled="disabled"
    @click="onTap"
  >
    <text class="yl-btn__txt"><slot>{{ label }}</slot></text>
  </button>
</template>

<style lang="scss" scoped>
.yl-btn {
  display: flex;
  align-items: center;
  justify-content: center;
  height: $btn-h; /* 96rpx，触控区 ≥ 88rpx */
  margin: 0;
  padding: 0 $sp-6;
  border: none;
  border-radius: $r-2; /* 8rpx，全站唯一「非直角」的块级元素 */
  line-height: normal;
  font-family: $font-cn;
  font-size: $fs-body;
  font-weight: $fw-semibold; /* 中文只用 400 / 600 */
  letter-spacing: $ls-wide;
  transition: background-color $dur-fast $ease-out; /* 只动背景色，不用 transition 全属性 */
}

.yl-btn--block {
  width: 100%;
}

.yl-btn__txt {
  line-height: 1;
}

/* 主按钮：墨色实心 */
.yl-btn--primary {
  background-color: $ink-900;
  color: $paper-050;
}

.yl-btn--primary-pressed {
  background-color: $ink-000;
}

/* 次按钮：透明底 + 1px 墨色描边（控件描边不缩放） */
.yl-btn--secondary {
  background-color: transparent;
  border: 1px solid $ink-900;
  color: $ink-900;
}

.yl-btn--secondary-pressed {
  background-color: $paper-200;
}

/* 危险按钮：朱砂描边 + 朱砂文字，不用红底 */
.yl-btn--danger {
  background-color: transparent;
  border: 1px solid $accent-500;
  color: $accent-500;
}

.yl-btn--danger-pressed {
  background-color: $accent-100;
}

/* 禁用态：换色，不降透明度（opacity 会让文字一起变浅，对比度失控） */
.yl-btn--disabled {
  background-color: $paper-200;
  border-color: $paper-300;
  color: $ink-500;
}

/* 文字按钮 */
.yl-btn-text {
  display: inline-block;
  font-family: $font-cn;
  font-size: $fs-body-sm;
  color: $ink-900;
  text-decoration: underline;
  text-underline-offset: 6rpx;
  text-decoration-thickness: 1px;
}

.yl-btn-text--disabled {
  color: $ink-500;
  text-decoration-color: $ink-500;
}
</style>
