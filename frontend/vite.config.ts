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
  // 守卫只管小程序：小程序的接口地址是**烘进包里**的，漏配就会带着 127.0.0.1 上架。
  // H5 生产包走同源（见 services/env.ts），地址跟着访问者走，没有可校验的域名。
  const platform = process.env.UNI_PLATFORM || ''
  if (mode === 'production' && platform !== 'h5') {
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
