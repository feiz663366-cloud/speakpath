<script lang="ts">
// uni-app 应用入口：App.vue 不能写 <template>，只提供应用级生命周期与全局样式。
export default {
  onLaunch() {
    console.log('[言练AI] App launch')
  },
  onShow() {
    console.log('[言练AI] App show')
  },
  onHide() {
    console.log('[言练AI] App hide')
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
  --c-bg: #F5F3EE;
  --c-surface: #FBFAF7;
  --c-raised: #FFFFFF;
  --c-sunken: #EBE8E1;

  --c-line: #DCD8CE;
  --c-line-subtle: #EBE8E1;
  --c-marker: #C4BFB3;

  --c-text: #1A1815;
  --c-text-2: #6E695F;
  --c-text-3: #9C978B;
  --c-text-inverse: #FBFAF7;

  --c-accent: #9E2B25;
  --c-accent-pressed: #7E201C;
  --c-accent-soft: #F6E5E1;

  --c-mask: rgba(26, 24, 21, 0.32);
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
</style>
