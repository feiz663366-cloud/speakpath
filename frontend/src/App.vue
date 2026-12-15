<script lang="ts">
// uni-app 应用入口：App.vue 不能写 <template>，只提供应用级生命周期与全局样式。
import { registerPrivacyAuthorizationHandler } from './services/privacy'
import { trackEvent } from './services/analytics'

export default {
  onLaunch() {
    console.log('[Speakpath] App launch')
    registerPrivacyAuthorizationHandler()
    // 运营看板埋点：打开设备数（匿名 visitor_id，失败静默）
    trackEvent('visit')
    // 这里**不要**做「未登录就 reLaunch 到登录页」：uni-app H5 在 onLaunch 里发的
    // 跳转会和应用自己的入口页导航撞车（排队重放后被判为一次失败的导航），
    // 结果是跳转虽然生效，却留下一个无人处理的 Promise 拒绝 —— 控制台报一条
    // message 只有 "Object"、没有堆栈的错（生产包里 vue-router 把失败原因抹成了空串，
    // 只剩 `{errMsg:"reLaunch:fail"}`）。而且它本来就是多余的：首页接口层在未登录时
    // 先拦下来直接送去登录页，实测一个请求都不会发。
  },
  onShow() {
    console.log('[Speakpath] App show')
  },
  onHide() {
    console.log('[Speakpath] App hide')
  },
}
</script>

<style lang="scss">
/* ============================================================
   全局样式（整包只输出一份）
   颜色走 CSS 自定义属性（无单位，转译安全）；字号 / 间距 / 圆角
   一律走 components 内的 SCSS 变量，见 styles/tokens.scss 顶部说明。
   ============================================================ */
page {
  /* 颜色变量：为未来反色/换肤预留，只覆盖这一层即可 */
  --c-bg: #FFFFFF;
  --c-surface: #F7FBFD;
  --c-raised: #FFFFFF;
  --c-sunken: #DCE9F0;

  --c-line: #C7D8E2;
  --c-line-subtle: #DCE9F0;
  --c-marker: #AFC4D2;

  --c-text: #243447;
  --c-text-2: #6E8293;
  --c-text-3: #7E93A4;
  --c-text-inverse: #F7FBFD;

  --c-accent: #F28B62;
  --c-accent-pressed: #DE7340;
  --c-accent-soft: #FDECE4;

  --c-mask: rgba(36, 52, 71, 0.32);
  --status-bar-height: 0px;

  background-color: $bg-page;
  color: $text-primary;
  font-family: $font-cn;
  -webkit-font-smoothing: antialiased;
}

view,
text,
button,
input,
textarea,
scroll-view {
  box-sizing: border-box;
}

/* 清掉 uni-app 内置 button 的默认边框与底色，只作用于本项目组件，
   不影响仍在使用的旧页面 button（它们各自写了完整样式） */
button.yl-btn::after {
  border: none;
}

/* #ifdef H5 */
/* ============================================================
   这是手机小程序，不是网页。uni-app 在 H5 里把 rpx 编译成 rem，
   根字号 = 视口宽 / 23.4375（即 1rem = 32rpx），所以浏览器一拉宽
   整页就等比放大，卡片会被撑成一屏两张。
   这里把根字号钉死在小程序设计稿基准（393pt 宽 → 16.767px，
   1rpx = 0.5239px），页面自己在宽屏下只限制列宽居中，视觉与手机一致。
   注意 uni-app 是通过 documentElement.style 写行内样式的，必须 !important。
   ============================================================ */
@media (min-width: 680px) {
  html {
    font-size: 16.767px !important;
  }
}
/* #endif */

</style>
