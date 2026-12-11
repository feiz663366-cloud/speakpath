import path from 'node:path'
import { defineConfig, loadEnv } from 'vite'
import uni from '@dcloudio/vite-plugin-uni'
import { validateProductionApiBase } from './src/services/production-config'

export default defineConfig(({ mode }) => {
  // 预览通道（?preview=1）的构建期开关，默认关闭。
  //
  // 两道锁，缺一不可：
  //   1. alias：关掉时 `@preview/data` 指向 preview-stub.ts，示例数据模块
  //      **根本不进依赖图** —— 小程序构建是 preserveModules，不跨文件 tree-shake，
  //      靠 `if (false)` 删不掉已导出的常量，只能不让它被引用。
  //   2. define：`__ENABLE_PREVIEW__` 换成字面量 false，页面调用点成为死分支。
  //
  // 副作用（明确接受）：默认构建的产物里没有完整报告形态，
  // 报告页视觉验收在 `VITE_ENABLE_PREVIEW=1 npm run build:h5` 的验收包里做。
  const env = loadEnv(mode, process.cwd(), '')
  if (mode === 'production') {
    validateProductionApiBase(env.VITE_API_BASE_URL || process.env.VITE_API_BASE_URL || '')
  }
  const enablePreview = env.VITE_ENABLE_PREVIEW === '1'
  const previewTarget = enablePreview ? 'src/services/preview-data.ts' : 'src/services/preview-stub.ts'

  return {
    plugins: [uni()],
    resolve: {
      alias: [{ find: '@preview/data', replacement: path.resolve(process.cwd(), previewTarget) }],
    },
    define: {
      __ENABLE_PREVIEW__: JSON.stringify(enablePreview),
    },
  }
})
