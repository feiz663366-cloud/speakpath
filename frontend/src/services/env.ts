/**
 * 环境常量唯一的定义处。
 *
 * 为什么单独拆一个文件：`api.ts` 和 `account.ts` 互相需要对方的常量，
 * 直接互相 import 会形成循环依赖（Vite 下表现为某个值在模块初始化时是 undefined）。
 * 把常量下沉到最底层，两边都只管引用，就绕开了这个坑。
 */

const DEFAULT_BASE_URL = 'http://127.0.0.1:8000/api/v1'

const envBase = ((import.meta as unknown as { env?: Record<string, string> }).env?.VITE_API_BASE_URL || '').trim()

/** 后端接口根地址。构建时由 VITE_API_BASE_URL 注入，本地默认连 8000。 */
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
