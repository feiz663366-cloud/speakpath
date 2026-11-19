/**
 * 运行平台判断。
 *
 * uni-app 支持编译期条件编译（用注释包裹代码块），但运行期判断更适合
 * 服务层这种"两端共用一份代码"的场景：少一层预处理，调试时也不会因为
 * 漏写结束标记而在某一端神秘失效。
 * 注意：本文件里不要出现条件编译的起始标记字样，uni 的预处理器会把注释
 * 里的同一串字符当成真指令，然后报"缺少配对结束标记"。
 */

/** 是否运行在微信小程序里 */
export function isMiniProgram(): boolean {
  try {
    const info = uni.getSystemInfoSync() as { uniPlatform?: string }
    return info?.uniPlatform === 'mp-weixin'
  } catch {
    return false
  }
}

/** 是否运行在浏览器（H5）里 */
export function isBrowser(): boolean {
  return typeof window !== 'undefined' && typeof document !== 'undefined'
}
