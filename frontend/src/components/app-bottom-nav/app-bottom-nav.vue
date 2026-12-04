<script setup lang="ts">
/**
 * 底部导航（三个入口）
 *
 * 图标是 PNG（`static/illustrations/nav-*.png`）：线描图标用 view 拼不出来，
 * 又不想为三个图标引一整个图标库。每项备两色（灰 / 蓝），用 :src 切换。
 * 选中态 = 蓝色图标 + 蓝色文字 + 底部一条 4rpx 的蓝色横条（参考图样式）。
 */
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
      <image
        class="nav__ico"
        :src="active === 'train'
          ? '/static/illustrations/nav-home-on.png'
          : '/static/illustrations/nav-home.png'"
        mode="aspectFit"
      />
      <text class="nav__label">训练</text>
      <view v-if="active === 'train'" class="nav__ind" />
    </view>

    <view class="nav__item" :class="{ 'nav__item--active': active === midKey }" @click="goMid">
      <image
        class="nav__ico"
        :src="active === midKey
          ? '/static/illustrations/nav-chart-on.png'
          : '/static/illustrations/nav-chart.png'"
        mode="aspectFit"
      />
      <text class="nav__label">{{ midLabel }}</text>
      <view v-if="active === midKey" class="nav__ind" />
    </view>

    <view class="nav__item" :class="{ 'nav__item--active': active === 'mine' }" @click="go('mine')">
      <image
        class="nav__ico"
        :src="active === 'mine'
          ? '/static/illustrations/nav-user-on.png'
          : '/static/illustrations/nav-user.png'"
        mode="aspectFit"
      />
      <text class="nav__label">我的</text>
      <view v-if="active === 'mine'" class="nav__ind" />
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
  box-sizing: border-box;
}

.nav__item {
  position: relative;
  flex: 1;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  color: $ink-500;
}

.nav__ico {
  width: 46rpx;
  height: 46rpx;
}

.nav__label {
  margin-top: 6rpx;
  font-family: $font-cn;
  font-size: $fs-caption;
  line-height: 1;
  color: #8A9AAB;
}

.nav__item--active .nav__label {
  color: $cover-blue;
  font-weight: $fw-semibold;
}

/* 选中条：压在导航底边上，宽度只有文字那么宽 */
.nav__ind {
  position: absolute;
  left: 50%;
  bottom: 0;
  width: 96rpx;
  height: 5rpx;
  margin-left: -48rpx;
  border-radius: 4rpx 4rpx 0 0;
  background: $cover-blue;
}

/* 桌面档（H5 / 平板）：小程序端视口 < 680px，整块不命中 */
@media (min-width: 680px) {
  .nav {
    height: 48px;
    padding-bottom: 0;
  }

  .nav__ico {
    width: 22px;
    height: 22px;
  }

  .nav__label {
    margin-top: 4px;
    font-size: 11px;
  }

  .nav__ind {
    width: 56px;
    height: 3px;
    margin-left: -28px;
    border-radius: 3px 3px 0 0;
  }
}
</style>
