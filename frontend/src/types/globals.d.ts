/**
 * 构建期注入的全局常量（见 vite.config.ts 的 `define`）。
 *
 * `__ENABLE_PREVIEW__` 由 `VITE_ENABLE_PREVIEW=1` 决定，默认被替换成字面量 false，
 * 使 `if (__ENABLE_PREVIEW__ && ...)` 成为死分支。
 * 页面代码不要自己读 process.env —— 那样无法静态折叠，示例数据会留在正式包里。
 */
declare const __ENABLE_PREVIEW__: boolean

/**
 * 预览示例数据模块。别名由 vite.config.ts 决定指向：
 *   VITE_ENABLE_PREVIEW=1 → services/preview-data.ts（含示例数据）
 *   默认                  → services/preview-stub.ts（空壳，无任何示例数据）
 * 页面统一从这里拿，两种构建下代码完全一致。
 */
declare module '@preview/data' {
  export const PREVIEW_REPORT: import('../services/ielts-api').IeltsReport | null
  export function previewReport(): import('../services/ielts-api').IeltsReport
}

declare module '*.vue' {
  import type { DefineComponent } from 'vue'
  const component: DefineComponent
  export default component
}
