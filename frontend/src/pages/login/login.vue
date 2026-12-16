<script setup lang="ts">
/**
 * 网页版登录：激活码 + 口令。
 *
 * 三步状态机，对应客户的真实处境：
 *   1. code       —— 手上有码，先认这张码
 *   2. pin-new    —— 全新码，让他设一个 4–8 位口令（以后换手机就靠它）
 *   3. pin-login  —— 已设过口令，直接输
 *
 * 为什么先调 checkCode 而不是让用户猜：新客户不知道要不要设口令，
 * 老客户也不记得自己设过没有。先问后端一句，前端只显示该显示的那一步。
 *
 * 这一页只在网页版有意义。小程序端有微信登录，进来直接送走，不留死路。
 */
import { computed, ref } from 'vue'
import { onLoad } from '@dcloudio/uni-app'
import { clearActivationCache } from '../../services/activation-guard'
import {
  activateCode,
  checkCode,
  isWeb,
  loginWithCode,
} from '../../services/account'
import { detectOpenMode } from '../../services/open-mode'

type Step = 'code' | 'pin-new' | 'pin-login'

const step = ref<Step>('code')
const code = ref('')
const pin = ref('')
const pinConfirm = ref('')
const planName = ref('')
const loading = ref(false)
const errorText = ref('')

/** 把用户随手输入的内容还原成 YL-XXXX-XXXX-XXXX，边输边分组，减少手抄错误。 */
const normalize = (raw: string): string => {
  const cleaned = (raw || '').toUpperCase().replace(/[^0-9A-Z]/g, '')
  const body = cleaned.startsWith('YL') ? cleaned.slice(2) : cleaned
  const groups: string[] = []
  for (let i = 0; i < body.length && groups.length < 3; i += 4) {
    groups.push(body.slice(i, i + 4))
  }
  return body ? `YL-${groups.join('-')}` : ''
}

const onCodeInput = (event: { detail: { value: string } }) => {
  code.value = normalize(event.detail.value)
  errorText.value = ''
}

const onPinInput = (event: { detail: { value: string } }) => {
  pin.value = (event.detail.value || '').replace(/\D/g, '').slice(0, 8)
  errorText.value = ''
}

const onPinConfirmInput = (event: { detail: { value: string } }) => {
  pinConfirm.value = (event.detail.value || '').replace(/\D/g, '').slice(0, 8)
  errorText.value = ''
}

const codeReady = computed(() => normalize(code.value).replace(/[^0-9A-Z]/g, '').length === 14)
const pinReady = computed(() => pin.value.length >= 4)

const titleText = computed(() => {
  if (step.value === 'pin-new') return '设置一个口令'
  if (step.value === 'pin-login') return '输入口令'
  return '输入激活码'
})

const bodyText = computed(() => {
  if (step.value === 'pin-new') {
    return '4–8 位数字，好记就行。每个激活码最多可在 3 个不同浏览器上使用，换设备需联系卖家解绑旧浏览器。'
  }
  if (step.value === 'pin-login') {
    return planName.value
      ? `这张码对应「${planName.value}」，输入你设置过的口令即可继续。`
      : '输入你设置过的口令即可继续。'
  }
  return '激活码形如 YL-XXXX-XXXX-XXXX，区分大小写不重要，横杠会自动补齐。'
})

const submitCode = async () => {
  if (!codeReady.value || loading.value) return
  loading.value = true
  errorText.value = ''
  try {
    const result = await checkCode(code.value)
    code.value = result.code
    planName.value = result.plan_name || ''
    if (result.state === 'fresh') {
      step.value = 'pin-new'
    } else if (result.state === 'ready') {
      step.value = 'pin-login'
    } else {
      // legacy：小程序期内激活过的老码，绑的是微信身份，网页版认不了
      errorText.value = '这张码是在小程序里激活过的，请在微信小程序内使用，或联系卖家换一张网页版激活码。'
    }
  } catch (error) {
    errorText.value = (error as Error).message || '激活码校验失败，请稍后重试'
  } finally {
    loading.value = false
  }
}

const finish = () => {
  // 换了账号 / 刚激活：激活闸缓存里可能还是上一个人的状态，必须清掉再进首页
  clearActivationCache()
  uni.reLaunch({ url: '/pages/index/index' })
}

const submitPinNew = async () => {
  if (!pinReady.value || loading.value) return
  if (pin.value !== pinConfirm.value) {
    errorText.value = '两次输入的口令不一致，请重新输入'
    return
  }
  loading.value = true
  errorText.value = ''
  try {
    await activateCode(code.value, pin.value)
    finish()
  } catch (error) {
    errorText.value = (error as Error).message || '激活失败，请稍后重试'
  } finally {
    loading.value = false
  }
}

const submitPinLogin = async () => {
  if (!pinReady.value || loading.value) return
  loading.value = true
  errorText.value = ''
  try {
    await loginWithCode(code.value, pin.value)
    finish()
  } catch (error) {
    errorText.value = (error as Error).message || '登录失败，请核对激活码与口令'
  } finally {
    loading.value = false
  }
}

const backToCode = () => {
  step.value = 'code'
  pin.value = ''
  pinConfirm.value = ''
  errorText.value = ''
}

onLoad(async () => {
  // 小程序端不需要这一页：微信登录是自动的，没有「输码」这个环节
  if (!isWeb()) {
    uni.reLaunch({ url: '/pages/index/index' })
    return
  }
  // 网页版开放模式（验证期免账号）：不需要输激活码，直接回首页
  if (await detectOpenMode()) {
    uni.reLaunch({ url: '/pages/index/index' })
  }
})
</script>

<template>
  <view class="login">
    <view class="intro">
      <text class="intro__label">SPEAKPATH · SIGN IN</text>
      <text class="intro__title">{{ titleText }}</text>
      <text class="intro__body">{{ bodyText }}</text>
    </view>

    <view class="card card--wide">
      <text class="field__label">激活码</text>
      <input
        class="input input--code"
        :value="code"
        :disabled="step !== 'code'"
        placeholder="YL-XXXX-XXXX-XXXX"
        placeholder-class="input__placeholder"
        maxlength="20"
        @input="onCodeInput"
      />
    </view>

    <view v-if="step === 'pin-new'" class="card card--wide">
      <text class="field__label">设置口令（4–8 位数字）</text>
      <input
        class="input"
        :value="pin"
        type="number"
        password
        placeholder="至少 4 位"
        placeholder-class="input__placeholder"
        maxlength="8"
        @input="onPinInput"
      />
      <text class="field__label field__label--gap">再输一次</text>
      <input
        class="input"
        :value="pinConfirm"
        type="number"
        password
        placeholder="确认口令"
        placeholder-class="input__placeholder"
        maxlength="8"
        @input="onPinConfirmInput"
      />
    </view>

    <view v-if="step === 'pin-login'" class="card card--wide">
      <text class="field__label">口令</text>
      <input
        class="input"
        :value="pin"
        type="number"
        password
        placeholder="你设置过的 4–8 位数字"
        placeholder-class="input__placeholder"
        maxlength="8"
        @input="onPinInput"
      />
    </view>

    <text v-if="errorText" class="error">{{ errorText }}</text>

    <view
      v-if="step === 'code'"
      class="action"
      :class="{ 'action--disabled': !codeReady || loading }"
      hover-class="action--pressed"
      @click="submitCode"
    >
      <text class="action__text">{{ loading ? '正在核验…' : '下一步' }}</text>
    </view>

    <view
      v-if="step === 'pin-new'"
      class="action"
      :class="{ 'action--disabled': !pinReady || loading }"
      hover-class="action--pressed"
      @click="submitPinNew"
    >
      <text class="action__text">{{ loading ? '正在激活…' : '激活并开始练习' }}</text>
    </view>

    <view
      v-if="step === 'pin-login'"
      class="action"
      :class="{ 'action--disabled': !pinReady || loading }"
      hover-class="action--pressed"
      @click="submitPinLogin"
    >
      <text class="action__text">{{ loading ? '正在登录…' : '进入' }}</text>
    </view>

    <view v-if="step !== 'code'" class="back" hover-class="back--pressed" @click="backToCode">
      <text class="back__text">换一张激活码</text>
    </view>

    <view class="note">
      <text class="note__line">换手机、换浏览器：重新输同一张码和口令即可，练习记录不会丢。</text>
      <text class="note__line">忘记口令：联系卖家重置，不需要重新购买。</text>
    </view>
  </view>
</template>

<style lang="scss" scoped>
.login {
  @include page-shell;
  padding: $page-top $page-x 120rpx;
}

/* ---- 页头 ---- */
.intro {
  display: block;
  margin-bottom: $sp-6;
}

.intro__label {
  display: block;
  @include label;
}

.intro__title {
  display: block;
  margin-top: $sp-3;
  font-family: $font-cn;
  font-size: $fs-h1;
  font-weight: $fw-semibold;
  line-height: $lh-h1;
  letter-spacing: $ls-wide;
  color: $ink-900;
}

.intro__body {
  display: block;
  margin-top: $sp-3;
  font-family: $font-cn;
  font-size: $fs-body-sm;
  line-height: $lh-body;
  color: $ink-600;
}

/* ---- 表单卡片 ---- */
.card {
  display: block;
  margin-bottom: $sp-4;
  padding: $sp-5;
  background: $paper-000;
  border-radius: $r-0;
  box-shadow: $shadow-card;
}

.field__label {
  display: block;
  font-family: $font-cn;
  font-size: $fs-caption;
  font-weight: $fw-medium;
  color: $ink-600;
}

.field__label--gap {
  margin-top: $sp-5;
}

.input {
  display: block;
  margin-top: $sp-3;
  height: 96rpx;
  padding: 0 24rpx;
  background: $paper-100;
  border-radius: $r-2;
  font-family: $font-cn;
  font-size: $fs-h3;
  color: $ink-900;
  letter-spacing: 4rpx;
}

/* 激活码用等宽字体：用户会一个字符一个字符核对，比例字体对不齐 */
.input--code {
  font-family: $font-meta;
  font-size: $fs-h2;
  font-weight: $fw-medium;
  letter-spacing: 2rpx;
}

.input__placeholder {
  color: $ink-500;
  font-weight: $fw-regular;
}

/* ---- 错误 ---- */
.error {
  display: block;
  margin: $sp-2 0 $sp-4;
  font-family: $font-cn;
  font-size: $fs-caption;
  line-height: $lh-tight;
  color: $accent-700;
}

/* ---- 主按钮 ---- */
.action {
  display: flex;
  align-items: center;
  justify-content: center;
  height: 104rpx;
  margin-top: $sp-3;
  background: $accent-500;
  border-radius: $r-0;
}

.action--pressed {
  background: $accent-600;
}

.action--disabled {
  background: $paper-200;
}

.action__text {
  font-family: $font-cn;
  font-size: $fs-body;
  font-weight: $fw-semibold;
  color: $text-on-accent;
  letter-spacing: $ls-wide;
}

.action--disabled .action__text {
  color: $ink-500;
}

/* ---- 次级动作 ---- */
.back {
  display: flex;
  align-items: center;
  justify-content: center;
  margin-top: $sp-4;
  padding: $sp-3 0;
}

.back--pressed {
  opacity: 0.6;
}

.back__text {
  font-family: $font-cn;
  font-size: $fs-caption;
  color: $ink-600;
  text-decoration: underline;
  text-underline-offset: 6rpx;
  text-decoration-thickness: 1px;
}

/* ---- 页脚说明 ---- */
.note {
  display: block;
  margin-top: $sp-7;
}

.note__line {
  display: block;
  margin-bottom: $sp-2;
  font-family: $font-cn;
  font-size: $fs-label;
  line-height: $lh-body;
  color: $ink-500;
}
</style>
