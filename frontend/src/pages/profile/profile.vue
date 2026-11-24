<script setup lang="ts">
import { computed, ref } from 'vue'
import { onShow } from '@dcloudio/uni-app'
import { activationApi, formatExpireCn, type MemberStatus } from '../../services/activation-api'
import { practiceApi, type GrowthStats } from '../../services/practice-api'

const status = ref<MemberStatus | null>(null)
const stats = ref<GrowthStats | null>(null)
const loading = ref(true)

const activated = computed(() => !!status.value?.activated)

const memberTitle = computed(() => {
  if (!status.value) return '正在读取…'
  if (!status.value.activated) return '未激活'
  return status.value.is_permanent ? '永久会员' : '已激活'
})

const memberSub = computed(() => {
  if (!status.value) return ''
  if (!status.value.activated) return '输入激活码即可解锁全部训练'
  if (status.value.is_permanent) return '全部训练已解锁 · 永久有效'
  return `全部训练已解锁 · 有效期至 ${formatExpireCn(status.value.vip_expire_at)}`
})

const totalCount = computed(() => (activated.value ? stats.value?.total_count ?? 0 : 0))
const avgScore = computed(() => (activated.value ? stats.value?.avg_score ?? 0 : 0))
const totalMinutes = computed(() =>
  activated.value ? Math.round((stats.value?.total_duration_sec ?? 0) / 60) : 0,
)

const load = async () => {
  loading.value = true
  try {
    status.value = await activationApi.me()
  } catch {
    status.value = null
  }
  // 训练统计需要激活权限，未激活会 403，这里静默忽略
  if (activated.value) {
    try {
      stats.value = await practiceApi.stats('all')
    } catch {
      stats.value = null
    }
  }
  loading.value = false
}

const goActivate = () => uni.navigateTo({ url: '/pages/activate/activate' })
const goHistory = (tab: 'history' | 'growth') =>
  uni.navigateTo({ url: `/pages/practice-history/practice-history?tab=${tab}` })
const goPractice = () => uni.reLaunch({ url: '/pages/practice/practice' })

onShow(() => {
  load()
})
</script>

<template>
  <view class="page">
    <view class="page-head"><text class="page-title">我的</text></view>
    <view class="identity">
      <view class="identity__avatar">♙</view>
      <view class="identity__body">
        <text class="identity__name">微信用户</text>
        <text class="identity__sub">言练 AI 练习账户</text>
      </view>
    </view>
    <!-- 会员状态卡 -->
    <view class="member-card" :class="{ active: activated }" @click="goActivate">
      <view class="member-top">
        <text class="member-badge" :class="{ on: activated }">{{ memberTitle }}</text>
        <text class="member-arrow">›</text>
      </view>
      <text class="member-sub">{{ memberSub }}</text>
      <view v-if="activated && status && !status.is_permanent" class="member-meter">
        <view class="meter-track">
          <view class="meter-fill" :style="{ width: `${Math.min(100, (status.days_left / 365) * 100)}%` }" />
        </view>
        <text class="meter-text">剩余 {{ status.days_left }} 天</text>
      </view>
    </view>

    <!-- 训练数据 -->
    <view class="stats-row">
      <view class="stat-item">
        <text class="stat-value">{{ totalCount }}</text>
        <text class="stat-label">累计训练</text>
      </view>
      <view class="stat-divider" />
      <view class="stat-item">
        <text class="stat-value">{{ avgScore }}</text>
        <text class="stat-label">平均分</text>
      </view>
      <view class="stat-divider" />
      <view class="stat-item">
        <text class="stat-value">{{ totalMinutes }}</text>
        <text class="stat-label">累计分钟</text>
      </view>
    </view>

    <!-- 功能入口 -->
    <view class="menu">
      <view class="menu-item" @click="goPractice">
        <text class="menu-label">开始训练</text>
        <text class="menu-arrow">›</text>
      </view>
      <view class="menu-item" @click="goHistory('history')">
        <text class="menu-label">训练记录</text>
        <text class="menu-arrow">›</text>
      </view>
      <view class="menu-item" @click="goHistory('growth')">
        <text class="menu-label">成长记录</text>
        <text class="menu-arrow">›</text>
      </view>
      <view class="menu-item" :class="{ highlight: !activated }" @click="goActivate">
        <text class="menu-label">{{ activated ? '激活码 · 续期' : '输入激活码' }}</text>
        <text class="menu-arrow">›</text>
      </view>
    </view>

    <view class="about">
      <text class="about-title">关于言练 AI</text>
      <text class="about-text">
        言练 AI 是一款中文表达训练工具。通过朗读练习、自由表达与 AI 点评，帮助你提升表达的逻辑性、清晰度与临场反应。
      </text>
      <text class="about-text">
        练习录音仅用于本次识别与评分，评分完成后保存在你的训练记录中，不在其他场景使用。
      </text>
      <text class="version">版本 v0.4.0</text>
    </view>

    <text v-if="loading && !status" class="loading">正在加载…</text>
    <app-bottom-nav active="mine" />
  </view>
</template>

<style scoped>
.page {
  min-height: 100vh;
  background: #fdf8f2;
  padding: 72rpx 30rpx 160rpx;
  box-sizing: border-box;
}
.page-head { text-align: center; margin-bottom: 48rpx; }
.page-title { font-size: 44rpx; font-weight: 800; color: #2f2119; }
.identity { display: flex; align-items: center; padding: 28rpx; margin-bottom: 20rpx; background: #fff; border: 1rpx solid #efe6d9; border-radius: 28rpx; }
.identity__avatar { width: 88rpx; height: 88rpx; display: flex; align-items: center; justify-content: center; margin-right: 22rpx; border-radius: 50%; background: #f7e7d6; color: #a8764f; font-size: 54rpx; }
.identity__name, .identity__sub { display: block; }
.identity__name { font-size: 31rpx; font-weight: 800; color: #2f2119; }
.identity__sub { margin-top: 8rpx; font-size: 22rpx; color: #a3937f; }

/* 会员卡 */
.member-card {
  background: linear-gradient(140deg, #fff6ec, #f7e7d6);
  border: 1rpx solid #f0dfc9;
  border-radius: 28rpx;
  padding: 32rpx;
}
.member-card.active {
  background: linear-gradient(140deg, #f2faf5, #e2f2e9);
  border-color: #cfe8db;
}
.member-top {
  display: flex;
  justify-content: space-between;
  align-items: center;
}
.member-badge {
  font-size: 24rpx;
  font-weight: 800;
  color: #a8764f;
  background: rgba(255, 255, 255, 0.75);
  padding: 8rpx 18rpx;
  border-radius: 12rpx;
}
.member-badge.on {
  color: #2f7d54;
}
.member-arrow {
  font-size: 34rpx;
  color: #c9ab8c;
}
.member-sub {
  display: block;
  font-size: 26rpx;
  color: #6c5a4a;
  line-height: 1.6;
  margin-top: 20rpx;
}
.member-meter {
  display: flex;
  align-items: center;
  gap: 16rpx;
  margin-top: 22rpx;
}
.meter-track {
  flex: 1;
  height: 10rpx;
  background: rgba(255, 255, 255, 0.85);
  border-radius: 6rpx;
  overflow: hidden;
}
.meter-fill {
  height: 100%;
  background: #4a9c73;
  border-radius: 6rpx;
}
.meter-text {
  font-size: 20rpx;
  color: #7d8f82;
}

/* 数据 */
.stats-row {
  display: flex;
  align-items: center;
  background: #fff;
  border-radius: 24rpx;
  border: 1rpx solid #efe6d9;
  padding: 28rpx 0;
  margin-top: 20rpx;
}
.stat-item {
  flex: 1;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 8rpx;
}
.stat-value {
  font-size: 40rpx;
  font-weight: 800;
  color: #3a2e26;
}
.stat-label {
  font-size: 21rpx;
  color: #a3937f;
}
.stat-divider {
  width: 1rpx;
  height: 48rpx;
  background: #f0e7db;
}

/* 菜单 */
.menu {
  background: #fff;
  border-radius: 24rpx;
  border: 1rpx solid #efe6d9;
  margin-top: 20rpx;
  overflow: hidden;
}
.menu-item {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 30rpx 28rpx;
  border-bottom: 1rpx solid #f6efe5;
}
.menu-item:last-child {
  border-bottom: 0;
}
.menu-item.highlight .menu-label {
  color: #a8764f;
  font-weight: 800;
}
.menu-label {
  font-size: 27rpx;
  color: #4a3c31;
  font-weight: 600;
}
.menu-arrow {
  font-size: 32rpx;
  color: #cbb49c;
}

/* 关于 */
.about {
  margin-top: 34rpx;
  padding: 0 6rpx;
}
.about-title {
  display: block;
  font-size: 24rpx;
  font-weight: 800;
  color: #6c5a4a;
  margin-bottom: 12rpx;
}
.about-text {
  display: block;
  font-size: 21rpx;
  color: #a3937f;
  line-height: 1.8;
  margin-bottom: 10rpx;
}
.version {
  display: block;
  font-size: 20rpx;
  color: #c0b1a0;
  margin-top: 16rpx;
}
.loading {
  display: block;
  text-align: center;
  font-size: 21rpx;
  color: #b3a390;
  margin-top: 30rpx;
}
</style>

<style lang="scss" scoped>
.page { background: #111827; color: #F3F7F2; }
.page-title, .identity__name, .stat-value, .menu-label { color: #F3F7F2; }
.identity, .stats-row, .menu { background: #1B2638; border-color: #2B3850; }
.identity__avatar { background: #F58AA8; color: #111827; }
.identity__sub, .stat-label, .about-text, .version { color: #91A0B4; }
.member-card { background: #D7F36B; border-color: #D7F36B; }
.member-card.active { background: #B8D9D1; border-color: #B8D9D1; }
.member-badge { color: #111827; background: rgba(255,255,255,.6); }
.member-badge.on { color: #17212B; }
.member-sub { color: #263B3A; }
.member-arrow, .menu-arrow { color: #91A0B4; }
.meter-track { background: rgba(255,255,255,.6); }
.meter-fill { background: #17212B; }
.meter-text { color: #49665E; }
.stat-divider, .menu-item { border-color: #2B3850; }
.menu-item.highlight .menu-label { color: #F58AA8; }
.about-title { color: #D7F36B; }
</style>
