<script setup lang="ts">
import { computed, ref } from 'vue'
import { onLoad, onShow } from '@dcloudio/uni-app'
import { activationApi, formatExpireCn, type MemberStatus } from '../../services/activation-api'
import { goBackOrHome } from '../../services/nav'
import { clearActivationCache } from '../../services/activation-guard'
import { detectOpenMode } from '../../services/open-mode'

const body = ref('') // 只存 12 位本体，'YL-' 前缀由界面固定显示
const submitting = ref(false)
const errorText = ref('')
const successText = ref('')
const status = ref<MemberStatus | null>(null)
const loading = ref(true)
/** 从训练页因「未激活」跳过来时，激活成功后自动返回，用户少点一次 */
const fromGate = ref(false)

const display = computed(() => (body.value.match(/.{1,4}/g) || []).join('-'))
const ready = computed(() => body.value.length === 12)
const activated = computed(() => !!status.value?.activated)

const expireLabel = computed(() => {
  if (!status.value?.activated) return ''
  if (status.value.is_permanent) return '永久有效'
  return `有效期至 ${formatExpireCn(status.value.vip_expire_at)}`
})

const onInput = (event: { detail: { value: string } }) => {
  let value = (event.detail.value || '').replace(/[^0-9a-zA-Z]/g, '').toUpperCase()
  // 用户直接粘贴整串（含 YL-）时，把前缀剥掉
  if (value.length > 12 && value.startsWith('YL')) value = value.slice(2)
  body.value = value.slice(0, 12)
  errorText.value = ''
  successText.value = ''
}

const loadStatus = async () => {
  loading.value = true
  try {
    status.value = await activationApi.me()
  } catch {
    // 状态拿不到不阻塞激活，只是不显示会员卡片
    status.value = null
  } finally {
    loading.value = false
  }
}

const submit = async () => {
  if (submitting.value || !ready.value) return
  submitting.value = true
  errorText.value = ''
  successText.value = ''
  try {
    const result = await activationApi.activate(`YL-${display.value}`)
    // 激活闸缓存里还是「未激活」，不清掉的话返回上一页会再被拦一次
    clearActivationCache()
    successText.value = result.is_permanent
      ? '激活成功，已解锁全部训练（永久有效）'
      : `激活成功，已增加 ${result.added_days} 天`
    body.value = ''
    await loadStatus()
    uni.showToast({ title: '激活成功', icon: 'success' })
    if (fromGate.value) {
      setTimeout(() => {
        goBackOrHome()
      }, 1200)
    }
  } catch (error) {
    errorText.value = (error as Error)?.message || '激活失败，请稍后重试'
  } finally {
    submitting.value = false
  }
}

const goPractice = () => {
  goBackOrHome()
}

onLoad((options) => {
  fromGate.value = (options as Record<string, string>)?.from === 'gate'
})

onShow(async () => {
  // 网页版开放模式（验证期免账号）不需要激活码：直接回首页
  if (await detectOpenMode()) {
    uni.reLaunch({ url: '/pages/index/index' })
    return
  }
  loadStatus()
})
</script>

<template>
  <view class="page">
    <view class="hero">
      <text class="eyebrow">YANLIAN AI · 会员激活</text>
      <text class="hero-title">输入激活码，解锁全部训练</text>
      <text class="hero-sub">朗读精练 · 自由表达 · AI 逐句点评 · 成长记录</text>
    </view>

    <view v-if="activated && status" class="status-card">
      <view class="status-top">
        <text class="status-badge">{{ status.is_permanent ? '永久会员' : '已激活' }}</text>
        <text v-if="!status.is_permanent" class="status-days">剩余 {{ status.days_left }} 天</text>
      </view>
      <text class="status-expire">{{ expireLabel }}</text>
      <view class="status-action" @click="goPractice">
        <text class="status-action-text">去训练</text>
        <text class="status-action-arrow">›</text>
      </view>
    </view>

    <view class="card">
      <view class="card-head">
        <text class="card-title">{{ activated ? '继续叠加时长' : '输入激活码' }}</text>
        <text class="card-note">{{ activated ? '新码会在现有到期日之后累加' : '不区分大小写，横杠可省略' }}</text>
      </view>

      <view class="code-box" :class="{ filled: body.length > 0 }">
        <text class="code-prefix">YL-</text>
        <input
          class="code-input"
          :value="display"
          type="text"
          :maxlength="14"
          placeholder="XXXX-XXXX-XXXX"
          placeholder-class="code-placeholder"
          @input="onInput"
        />
      </view>

      <button class="submit" :class="{ disabled: !ready || submitting }" :disabled="!ready || submitting" @click="submit">
        {{ submitting ? '正在验证…' : '立即激活' }}
      </button>

      <text v-if="errorText" class="msg error">{{ errorText }}</text>
      <text v-if="successText" class="msg success">{{ successText }}</text>
    </view>

    <view class="faq">
      <view class="faq-item">
        <text class="faq-q">激活码从哪里来？</text>
        <text class="faq-a">激活码由开发者直接发放，一张码对应一个账号，激活后与当前微信绑定。</text>
      </view>
      <view class="faq-item">
        <text class="faq-q">换手机还能用吗？</text>
        <text class="faq-a">可以。激活记录跟随微信账号，换设备后重新登录同一微信即可继续使用。</text>
      </view>
      <view class="faq-item">
        <text class="faq-q">输入显示“已被使用”？</text>
        <text class="faq-a">说明这张码已被其他账号激活。请核对是否有输错字符，或联系发码人确认。</text>
      </view>
    </view>

    <text v-if="loading" class="loading">正在读取账号状态…</text>
  </view>
</template>

<style lang="scss" scoped>
.page {
  min-height: 100vh;
  background: $bg-page;
  padding: 32rpx 30rpx 60rpx;
  box-sizing: border-box;
}

.hero {
  background: $paper-050;
  border-radius: $r-0;
  padding: 40rpx 34rpx 36rpx;
  border: 1rpx solid $paper-200;
}
.eyebrow {
  display: block;
  font-size: $fs-label;
  letter-spacing: 2rpx;
  color: $ink-600;
  font-weight: $fw-semibold;
}
.hero-title {
  display: block;
  font-size: $fs-h1;
  font-weight: $fw-semibold;
  color: $ink-900;
  line-height: 1.4;
  margin: 16rpx 0 10rpx;
}
.hero-sub {
  display: block;
  font-size: $fs-body-sm;
  color: $ink-600;
  line-height: 1.6;
}

/* 已激活状态卡 */
.status-card {
  background: $paper-000;
  border-radius: $r-0;
  padding: 28rpx 30rpx;
  margin-top: 24rpx;
  border: 1rpx solid $paper-200;
  box-shadow: $shadow-card-lg;
}
.status-top {
  display: flex;
  align-items: center;
  gap: 14rpx;
}
.status-badge {
  font-size: $fs-label;
  font-weight: $fw-semibold;
  color: $ink-900;
  background: $paper-100;
  padding: 7rpx 16rpx;
  border-radius: $r-1;
}
.status-days {
  font-size: $fs-caption;
  color: $ink-600;
}
.status-expire {
  display: block;
  font-size: $fs-body-sm;
  font-weight: $fw-semibold;
  color: $ink-900;
  margin-top: 18rpx;
}
.status-action {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-top: 22rpx;
  padding-top: 20rpx;
  border-top: 1rpx solid $paper-100;
}
.status-action-text {
  font-size: $fs-body-sm;
  font-weight: $fw-semibold;
  color: $ink-600;
}
.status-action-arrow {
  font-size: $fs-h3;
  color: $ink-500;
}

/* 激活码输入卡 */
.card {
  background: $paper-000;
  border-radius: $r-0;
  padding: 30rpx;
  margin-top: 24rpx;
  border: 1rpx solid $paper-100;
  box-shadow: $shadow-card-lg;
}
.card-head {
  margin-bottom: 24rpx;
}
.card-title {
  display: block;
  font-size: $fs-h3;
  font-weight: $fw-semibold;
  color: $ink-900;
}
.card-note {
  display: block;
  font-size: $fs-label;
  color: $ink-600;
  margin-top: 8rpx;
}

.code-box {
  display: flex;
  align-items: center;
  background: $paper-050;
  border: 2rpx solid $paper-200;
  border-radius: $r-2;
  padding: 0 22rpx;
  height: 104rpx;
  box-sizing: border-box;
}
.code-box.filled {
  border-color: $accent-600;
  background: $paper-000;
}
.code-prefix {
  font-size: $fs-h3;
  font-weight: $fw-semibold;
  color: $ink-600;
  letter-spacing: 1rpx;
  margin-right: 6rpx;
}
.code-input {
  flex: 1;
  height: 104rpx;
  font-size: $fs-h2;
  font-weight: $fw-semibold;
  letter-spacing: 2rpx;
  color: $ink-900;
  background: transparent;
  border: 0;
}
.code-placeholder {
  color: $paper-300;
  font-weight: $fw-semibold;
  letter-spacing: 2rpx;
}

.submit {
  margin: 26rpx 0 0;
  height: 92rpx;
  line-height: 92rpx;
  border-radius: $r-2;
  background: $ink-600;
  color: $paper-000;
  font-size: $fs-h3;
  font-weight: $fw-semibold;
  border: 0;
}
.submit.disabled {
  background: $paper-300;
  color: $paper-000;
}
.submit::after {
  border: 0;
}

.msg {
  display: block;
  margin-top: 18rpx;
  font-size: $fs-body-sm;
  line-height: 1.6;
}
.msg.error {
  color: $accent-600;
}
.msg.success {
  color: $ink-900;
}

/* 说明 */
.faq {
  margin-top: 34rpx;
}
.faq-item {
  background: $paper-000;
  border-radius: $r-2;
  padding: 24rpx 26rpx;
  margin-bottom: 14rpx;
  border: 1rpx solid $paper-100;
}
.faq-q {
  display: block;
  font-size: $fs-body-sm;
  font-weight: $fw-semibold;
  color: $ink-900;
}
.faq-a {
  display: block;
  font-size: $fs-caption;
  color: $ink-600;
  line-height: 1.7;
  margin-top: 10rpx;
}

.loading {
  display: block;
  text-align: center;
  font-size: $fs-label;
  color: $ink-500;
  margin-top: 26rpx;
}
</style>
