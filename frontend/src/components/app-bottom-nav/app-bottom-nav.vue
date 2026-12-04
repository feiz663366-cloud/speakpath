<script setup lang="ts">
import { CHINESE_CONTENT_ENABLED } from '../../config/features'
import { promptActivation } from '../../services/activation-guard'

withDefaults(defineProps<{ active?: 'train' | 'growth' | 'records' | 'mine' }>(), { active: 'train' })

/** 中间项：中文内容在线时是「成长」，下架后是「记录」（雅思训练记录） */
const midKey = CHINESE_CONTENT_ENABLED ? 'growth' : 'records'
const midLabel = CHINESE_CONTENT_ENABLED ? '成长' : '记录'

const go = (key: 'train' | 'mine') => {
  if (key === 'train') uni.reLaunch({ url: '/pages/index/index' })
  if (key === 'mine') uni.reLaunch({ url: '/pages/profile/profile' })
}

/**
 * 中间项单独出入：开关决定去中文成长页还是雅思记录列表。
 * 「记录」也是训练功能（里面全是成绩单），所以要过激活闸；
 * 「我的」放行——那是账号页，用户得有地方看到自己的激活状态、输激活码。
 */
const goMid = async () => {
  if (!(await promptActivation())) return
  if (CHINESE_CONTENT_ENABLED) uni.reLaunch({ url: '/pages/growth/growth' })
  else uni.reLaunch({ url: '/pages/practice-history/practice-history' })
}
</script>

<template>
  <view class="nav">
    <view class="nav__item" :class="{ 'nav__item--active': active === 'train' }" @click="go('train')">
      <text class="nav__icon">⌂</text>
      <text class="nav__label">训练</text>
    </view>
    <view class="nav__item" :class="{ 'nav__item--active': active === midKey }" @click="goMid">
      <text class="nav__icon nav__icon--chart">⌁</text>
      <text class="nav__label">{{ midLabel }}</text>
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
  font-weight: $fw-regular;
}

.nav__icon--chart { font-size: 54rpx; line-height: 36rpx; }
.nav__icon--person { font-size: 50rpx; line-height: 40rpx; }

.nav__label {
  margin-top: 8rpx;
  font-family: $font-cn;
  font-size: $fs-caption;
  line-height: 1;
  font-weight: $fw-semibold;
}

/* 桌面档（H5）：rpx 按视口放大，112rpx 会变成两百多像素高的导航条；
   满宽横条在 1440 屏上也像被拉长的手机底栏。这里改成居中的悬浮胶囊。
   小程序端视口 < 900px，整块不会命中。 */
@media (min-width: 680px) {
  .nav {
    left: 50%;
    right: auto;
    bottom: 18px;
    transform: translateX(-50%);
    width: auto;
    height: 58px;
    padding: 0 10px;
    padding-bottom: 0;
    border: 1px solid $paper-300;
    border-radius: 29px;
    box-shadow: 0 10px 30px rgba(32, 54, 75, 0.1);
  }

  .nav__item {
    flex: 0 0 132px;
  }

  .nav__icon {
    height: 22px;
    font-size: 24px;
    line-height: 22px;
  }

  .nav__icon--chart {
    font-size: 28px;
    line-height: 20px;
  }

  .nav__icon--person {
    font-size: 26px;
    line-height: 21px;
  }

  .nav__label {
    margin-top: 3px;
    font-size: 12px;
  }
}
</style>
