<script setup lang="ts">
withDefaults(defineProps<{ active?: 'train' | 'growth' | 'mine' }>(), { active: 'train' })

const go = (key: 'train' | 'growth' | 'mine') => {
  if (key === 'train') uni.reLaunch({ url: '/pages/index/index' })
  if (key === 'growth') uni.reLaunch({ url: '/pages/growth/growth' })
  if (key === 'mine') uni.reLaunch({ url: '/pages/profile/profile' })
}
</script>

<template>
  <view class="nav">
    <view class="nav__item" :class="{ 'nav__item--active': active === 'train' }" @click="go('train')">
      <text class="nav__icon">⌂</text>
      <text class="nav__label">训练</text>
    </view>
    <view class="nav__item" :class="{ 'nav__item--active': active === 'growth' }" @click="go('growth')">
      <text class="nav__icon nav__icon--chart">⌁</text>
      <text class="nav__label">成长</text>
    </view>
    <view class="nav__item" :class="{ 'nav__item--active': active === 'mine' }" @click="go('mine')">
      <text class="nav__icon nav__icon--person">♙</text>
      <text class="nav__label">我的</text>
    </view>
  </view>
</template>

<style lang="scss" scoped>
.nav {
  position: fixed;
  left: 0;
  right: 0;
  bottom: 0;
  z-index: $z-sticky;
  display: flex;
  height: calc(112rpx + env(safe-area-inset-bottom));
  padding-bottom: env(safe-area-inset-bottom);
  background: $paper-000;
  border-top: $border-default;
  box-sizing: border-box;
}

.nav__item {
  flex: 1;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  color: $ink-500;
}

/* 当前项 = 更黑，不用彩色（「好 = 更黑」；首页/成长页正文本身零朱砂） */
.nav__item--active { color: $ink-900; }

.nav__icon {
  height: 42rpx;
  font-family: Arial, sans-serif;
  font-size: 46rpx;
  line-height: 42rpx;
  font-weight: 400;
}

.nav__icon--chart { font-size: 54rpx; line-height: 36rpx; }
.nav__icon--person { font-size: 50rpx; line-height: 40rpx; }

.nav__label {
  margin-top: 8rpx;
  font-family: $font-cn;
  font-size: 22rpx;
  line-height: 1;
  font-weight: $fw-semibold;
}
</style>
