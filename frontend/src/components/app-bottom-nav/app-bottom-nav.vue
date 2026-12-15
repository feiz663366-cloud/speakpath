<script setup lang="ts">
/**
 * 底部导航（训练、题库、记录、我的）
 *
 * 图标是 PNG（`static/illustrations/nav-*.png`）：线描图标用 view 拼不出来，
 * 又不想为三个图标引一整个图标库。每项备两色（灰 / 蓝），用 :src 切换。
 * 选中态 = 蓝色图标 + 蓝色文字 + 底部一条 4rpx 的蓝色横条（参考图样式）。
 *
 * 手机端适配：条高 96rpx + `env(safe-area-inset-bottom)`，横条压在内容区底边
 * （不是落进系统手势区）；H5 宽屏时与页面列同宽居中，不做满屏横条。
 */
import { onMounted, ref } from 'vue'
import { CHINESE_CONTENT_ENABLED } from '../../config/features'
import { promptActivation } from '../../services/activation-guard'
import { detectOpenMode, isOpenMode } from '../../services/open-mode'

withDefaults(defineProps<{ active?: 'train' | 'topics' | 'growth' | 'records' | 'mine' }>(), { active: 'train' })

/** 开放模式（验证期免账号）：训练记录不保存，「报告」入口没有意义，整项隐藏 */
const openMode = ref(isOpenMode())
onMounted(() => {
  openMode.value = isOpenMode()
  void detectOpenMode().then((value) => {
    openMode.value = value
  })
})

/** 中间项：中文内容在线时是「成长」，下架后是「记录」（雅思训练记录） */
const midKey = CHINESE_CONTENT_ENABLED ? 'growth' : 'records'
const midLabel = CHINESE_CONTENT_ENABLED ? '成长' : '报告'

const go = (key: 'train' | 'topics' | 'mine') => {
  if (key === 'train') uni.reLaunch({ url: '/pages/index/index' })
  if (key === 'topics') uni.reLaunch({ url: '/pages/topics/topics' })
  if (key === 'mine') uni.reLaunch({ url: '/pages/profile/profile' })
}

/**
 * 中间项单独出入：开关决定去中文成长页还是雅思记录列表。
 * 「记录」也是训练功能（里面全是成绩单），所以要过激活闸；
 * 「我的」放行——那是账号页，用户得有地方看到自己的激活状态、输激活码。
 */
const goMid = async () => {
  if (openMode.value) return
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

    <view class="nav__item" :class="{ 'nav__item--active': active === 'topics' }" @click="go('topics')">
      <text class="nav__book" :class="{ 'nav__book--active': active === 'topics' }">▤</text>
      <text class="nav__label">题库</text>
      <view v-if="active === 'topics'" class="nav__ind" />
    </view>

    <view v-if="!openMode" class="nav__item" :class="{ 'nav__item--active': active === midKey }" @click="goMid">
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
  /* border-box：高度含安全区，内容区仍是 96rpx（图标+文字居中不被顶偏） */
  height: calc(96rpx + env(safe-area-inset-bottom));
  padding-bottom: env(safe-area-inset-bottom);
  background: $paper-000;
  box-sizing: border-box;
  box-shadow: 0 -2rpx 16rpx rgba(31, 58, 90, 0.04);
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
  width: 44rpx;
  height: 44rpx;
}

.nav__book {
  width: 44rpx;
  height: 44rpx;
  text-align: center;
  line-height: 40rpx;
  font-size: 40rpx;
  color: #8A9AAB;
}
.nav__book--active { color: $cover-blue; }

.nav__label {
  margin-top: 4rpx;
  font-family: $font-cn;
  font-size: 20rpx;
  line-height: 1.3;
  color: #8A9AAB;
}

.nav__item--active .nav__label {
  color: $cover-blue;
  font-weight: $fw-semibold;
}

/* 选中条：压在导航内容区的底边（不落进系统手势区），宽度只有文字那么宽 */
.nav__ind {
  position: absolute;
  left: 50%;
  /* 压在内容区底边，不落进 iPhone 的手势区 */
  bottom: env(safe-area-inset-bottom);
  width: 96rpx;
  height: 4rpx;
  margin-left: -48rpx;
  border-radius: 4rpx 4rpx 0 0;
  background: $cover-blue;
}

/* H5 宽屏：与页面列同宽居中（rpx 已由 App.vue 锁在手机基准上） */
@media (min-width: 680px) {
  .nav {
    width: 750rpx;
    left: 50%;
    right: auto;
    margin-left: -375rpx;
  }
}
</style>
