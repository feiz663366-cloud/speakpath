/**
 * 环境常量唯一的定义处。
 *
 * 为什么单独拆一个文件：`api.ts` 和 `account.ts` 互相需要对方的常量，
 * 直接互相 import 会形成循环依赖（Vite 下表现为某个值在模块初始化时是 undefined）。
 * 把常量下沉到最底层，两边都只管引用，就绕开了这个坑。
 */

const meta = (import.meta as unknown as { env?: Record<string, string | boolean> }).env || {}
const envBase = (String(meta.VITE_API_BASE_URL || '')).trim()

/**
 * 网页版生产包走同源：页面和后端由同一个 uvicorn 端口提供。
 *
 * 为什么不能写死域名：0 期用 Cloudflare 快速隧道，地址每次重启都变
 * （`https://xxx-yyy.trycloudflare.com`），写死就意味着每换一次地址要重新构建一次。
 * 同源之后 `origin` 跟着访问者走，隧道地址怎么变都不用动代码。
 *
 * 只在生产的 H5 包里生效：开发时页面在 5173、后端在 8000，同源会把请求打到
 * 没有后端的 5173 上；小程序端则根本没有 `window`，继续吃构建期注入的地址。
 */
const isProdH5 = meta.PROD === true && typeof window !== 'undefined' && !!window.location?.origin

const DEFAULT_BASE_URL = isProdH5
  ? `${window.location.origin}/api/v1`
  : 'http://127.0.0.1:8000/api/v1'

/** 后端接口根地址。构建时由 VITE_API_BASE_URL 注入；H5 生产包跟随页面同源。 */
export const API_BASE_URL = (envBase || DEFAULT_BASE_URL).replace(/\/+$/, '')

/** 本地保存的登录令牌。小程序端由 wx.login 换取，网页版由「激活码 + 口令」换取。 */
export const TOKEN_KEY = 'yanlianAccessToken'

/**
 * 网页版专用的「需要登录」标记。
 *
 * 和小程序的登录失败区分开：小程序是去调微信，网页版是要让用户输激活码，
 * 两者的处理方式完全不同（一个是自动的，一个需要用户操作）。
 */
export const NEED_CODE_LOGIN = 'NEED_CODE_LOGIN'
