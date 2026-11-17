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
<style>
page { background: #f6f7f9; color: #172033; font-family: -apple-system, BlinkMacSystemFont, "PingFang SC", "Microsoft YaHei", sans-serif; }
* { box-sizing: border-box; }
</style>
