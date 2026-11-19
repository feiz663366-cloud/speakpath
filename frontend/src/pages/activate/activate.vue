<script setup lang="ts">
import { computed, ref } from 'vue'
import { onLoad, onShow } from '@dcloudio/uni-app'
import { activationApi, formatExpireCn, type MemberStatus } from '../../services/activation-api'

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
    successText.value = result.is_permanent
      ? '激活成功，已解锁全部训练（永久有效）'
      : `激活成功，已增加 ${result.added_days} 天`
    body.value = ''
    await loadStatus()
    uni.showToast({ title: '激活成功', icon: 'success' })
    if (fromGate.value) {
      setTimeout(() => {
        if (getCurrentPages().length > 1) uni.navigateBack()
        else uni.reLaunch({ url: '/pages/practice/practice' })
      }, 1200)
    }
  } catch (error) {
    errorText.value = (error as Error)?.message || '激活失败，请稍后重试'
  } finally {
    submitting.value = false
  }
}

const goPractice = () => {
  if (getCurrentPages().length > 1) uni.navigateBack()
  else uni.reLaunch({ url: '/pages/practice/practice' })
}

onLoad((options) => {
  fromGate.value = (options as Record<string, string>)?.from === 'gate'
})

onShow(() => {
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
        <text class="faq-a">激活码由言练 AI 官方发放，一张码对应一个账号，激活后与当前微信绑定。</text>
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

<style scoped>
.page {
  min-height: 100vh;
  background: #fdf8f2;
  padding: 32rpx 30rpx 60rpx;
  box-sizing: border-box;
}

.hero {
  background: linear-gradient(140deg, #fff6ec, #f7e7d6);
  border-radius: 30rpx;
  padding: 40rpx 34rpx 36rpx;
  border: 1rpx solid #f0dfc9;
}
.eyebrow {
  display: block;
  font-size: 20rpx;
  letter-spacing: 2rpx;
  color: #a8764f;
  font-weight: 700;
}
.hero-title {
  display: block;
  font-size: 42rpx;
  font-weight: 800;
  color: #3a2e26;
  line-height: 1.4;
  margin: 16rpx 0 10rpx;
}
.hero-sub {
  display: block;
  font-size: 23rpx;
  color: #97795f;
  line-height: 1.6;
}

/* 已激活状态卡 */
.status-card {
  background: #fff;
  border-radius: 24rpx;
  padding: 28rpx 30rpx;
  margin-top: 24rpx;
  border: 1rpx solid #e7dccd;
  box-shadow: 0 8rpx 24rpx rgba(122, 90, 58, 0.05);
}
.status-top {
  display: flex;
  align-items: center;
  gap: 14rpx;
}
.status-badge {
  font-size: 21rpx;
  font-weight: 800;
  color: #2f7d54;
  background: #e6f5ec;
  padding: 7rpx 16rpx;
  border-radius: 10rpx;
}
.status-days {
  font-size: 22rpx;
  color: #8a7a68;
}
.status-expire {
  display: block;
  font-size: 27rpx;
  font-weight: 700;
  color: #3a2e26;
  margin-top: 18rpx;
}
.status-action {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-top: 22rpx;
  padding-top: 20rpx;
  border-top: 1rpx solid #f2eade;
}
.status-action-text {
  font-size: 26rpx;
  font-weight: 700;
  color: #a8764f;
}
.status-action-arrow {
  font-size: 32rpx;
  color: #cbb49c;
}

/* 激活码输入卡 */
.card {
  background: #fff;
  border-radius: 24rpx;
  padding: 30rpx;
  margin-top: 24rpx;
  border: 1rpx solid #efe6d9;
  box-shadow: 0 10rpx 28rpx rgba(122, 90, 58, 0.05);
}
.card-head {
  margin-bottom: 24rpx;
}
.card-title {
  display: block;
  font-size: 29rpx;
  font-weight: 800;
  color: #3a2e26;
}
.card-note {
  display: block;
  font-size: 21rpx;
  color: #a3937f;
  margin-top: 8rpx;
}

.code-box {
  display: flex;
  align-items: center;
  background: #fbf6ef;
  border: 2rpx solid #ecdfce;
  border-radius: 18rpx;
  padding: 0 22rpx;
  height: 104rpx;
  box-sizing: border-box;
}
.code-box.filled {
  border-color: #c79a6d;
  background: #fffaf3;
}
.code-prefix {
  font-size: 32rpx;
  font-weight: 800;
  color: #b08a63;
  letter-spacing: 1rpx;
  margin-right: 6rpx;
}
.code-input {
  flex: 1;
  height: 104rpx;
  font-size: 34rpx;
  font-weight: 800;
  letter-spacing: 2rpx;
  color: #3a2e26;
  background: transparent;
  border: 0;
}
.code-placeholder {
  color: #d3c4b2;
  font-weight: 600;
  letter-spacing: 2rpx;
}

.submit {
  margin: 26rpx 0 0;
  height: 92rpx;
  line-height: 92rpx;
  border-radius: 18rpx;
  background: #a8764f;
  color: #fff;
  font-size: 29rpx;
  font-weight: 800;
  border: 0;
}
.submit.disabled {
  background: #ddcdba;
  color: #fff8f0;
}
.submit::after {
  border: 0;
}

.msg {
  display: block;
  margin-top: 18rpx;
  font-size: 23rpx;
  line-height: 1.6;
}
.msg.error {
  color: #b4483c;
}
.msg.success {
  color: #2f7d54;
}

/* 说明 */
.faq {
  margin-top: 34rpx;
}
.faq-item {
  background: #fff;
  border-radius: 20rpx;
  padding: 24rpx 26rpx;
  margin-bottom: 14rpx;
  border: 1rpx solid #f1e9dd;
}
.faq-q {
  display: block;
  font-size: 25rpx;
  font-weight: 700;
  color: #4a3c31;
}
.faq-a {
  display: block;
  font-size: 22rpx;
  color: #9a8a78;
  line-height: 1.7;
  margin-top: 10rpx;
}

.loading {
  display: block;
  text-align: center;
  font-size: 21rpx;
  color: #b3a390;
  margin-top: 26rpx;
}
</style>
