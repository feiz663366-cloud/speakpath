/**
 * 统一请求层。
 *
 * 解决的问题：
 * 1. 自动附带登录令牌（小程序端首次调用会自动走 wx.login 换取 token）。
 *    —— 之前 practice-api 自己写了一套 uni.request，header 里只有 Content-Type，
 *       生产环境（APP_ENV=production）下所有训练接口都会 401。
 * 2. 把后端返回的 403 NEED_ACTIVATION 翻译成前端可识别的 ApiError，
 *    页面据此跳转激活页，而不是弹一个莫名其妙的“评分失败”。
 *
 * 不直接复用 api.ts 的 apiRequest，原因：
 * - 训练接口超时要求更长（评分要等大模型，最长 120s）
 * - 需要拿到 HTTP 状态码，才能区分「未激活」和「普通业务错误」
 */
import { API_BASE_URL, wechatLogin } from './api'
import { NEED_CODE_LOGIN, clearToken, goLogin, isWeb } from './account'
import { isOpenMode } from './open-mode'

/** 后端约定：未激活时返回 403 + detail=NEED_ACTIVATION */
export const NEED_ACTIVATION = 'NEED_ACTIVATION'

export class ApiError extends Error {
  status: number
  code?: string

  constructor(message: string, status = 0, code?: string) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.code = code
  }
}

/** 页面 catch 里用它判断：这个错误是不是“需要激活” */
export function isNeedActivation(error: unknown): boolean {
  return error instanceof ApiError && error.code === NEED_ACTIVATION
}

/** 页面 catch 里用它判断：这个错误是不是「网页版还没登录」（此时已自动送去登录页） */
export function isNeedLogin(error: unknown): boolean {
  return error instanceof ApiError && error.code === NEED_CODE_LOGIN
}

type Options = {
  path: string
  method?: 'GET' | 'POST' | 'PUT' | 'DELETE'
  data?: unknown
  timeout?: number
  /** 是否需要登录（默认 true）。公开接口传 false，避免无谓的登录流程 */
  needAuth?: boolean
}

export async function authRequest<T>(options: Options): Promise<T> {
  const { path, method = 'GET', data, timeout = 120000, needAuth = true } = options

  let token: string | null = null
  if (needAuth) {
    try {
      token = await wechatLogin()
    } catch (error) {
      const message = (error as Error)?.message || ''
      if (message === NEED_CODE_LOGIN) {
        // 网页版未登录：不是错误，是还没输激活码。送去登录页再抛一个可识别的错误，
        // 让页面上的 catch 安静退出，不弹「网络请求失败」。
        goLogin()
        throw new ApiError('请先输入激活码', 401, NEED_CODE_LOGIN)
      }
      throw new ApiError(message || '微信登录失败，请稍后重试', 0, 'LOGIN_FAILED')
    }
  }

  return new Promise<T>((resolve, reject) => {
    uni.request({
      url: `${API_BASE_URL}${path}`,
      method,
      data: data as Record<string, unknown>,
      timeout,
      header: {
        'Content-Type': 'application/json',
        ...(token ? { Authorization: `Bearer ${token}` } : {}),
      },
      success: (res) => {
        const status = res.statusCode ?? 0
        if (status >= 200 && status < 300) {
          resolve(res.data as T)
          return
        }
        const detail = (res.data as { detail?: unknown })?.detail
        if (detail === NEED_ACTIVATION) {
          reject(new ApiError('尚未激活', 403, NEED_ACTIVATION))
          return
        }
        // 会员范围不含这个 Part：code 保留原始串（NEED_SCOPE:p2），页面据此给「去激活」引导
        if (typeof detail === 'string' && detail.startsWith('NEED_SCOPE:')) {
          const part = detail.slice('NEED_SCOPE:'.length)
          reject(new ApiError(`该部分未解锁（${part.toUpperCase()}）`, 403, detail))
          return
        }
        // 网页版令牌过期（有效期默认 30 天）：清掉本地令牌送回登录页，
        // 否则用户会卡在「每个页面都报请求失败」但不知道要重新登录。
        if (status === 401 && isWeb() && !isOpenMode()) {
          clearToken()
          goLogin()
          reject(new ApiError('登录已过期，请重新输入激活码', 401, NEED_CODE_LOGIN))
          return
        }
        reject(
          new ApiError(
            typeof detail === 'string' ? detail : `请求失败（${status}）`,
            status,
            typeof detail === 'string' ? detail : undefined,
          ),
        )
      },
      fail: (err) => reject(new ApiError(err?.errMsg || '网络请求失败，请确认后端已启动', 0)),
    })
  })
}

/**
 * 训练相关交互在「未激活」时的统一处理：跳激活页，返回 true 表示已处理。
 * 页面写法：
 *   catch (error) {
 *     if (handleActivationError(error)) return
 *     ...
 *   }
 */
export function handleActivationError(error: unknown): boolean {
  if (!isNeedActivation(error)) return false
  uni.navigateTo({ url: '/pages/activate/activate' })
  return true
}

/**
 * 会员范围不含当前 Part 的统一处理。
 *
 * 和「尚未激活」分开：这两种情况都要引导去激活，但文案不同——
 * 对已付费但只买了 P1 的人说「请先激活」会被当成 bug。
 * code 形如 `NEED_SCOPE:p2`，取冒号后面的部分做文案。
 */
export function handleScopeError(error: unknown): boolean {
  const code = (error as { code?: unknown })?.code
  if (typeof code !== 'string' || !code.startsWith('NEED_SCOPE:')) return false
  const part = code.slice('NEED_SCOPE:'.length).toUpperCase()
  uni.showModal({
    title: `${part} 未解锁`,
    content: `当前会员范围不含 ${part}。未解锁的部分仍可浏览题目，激活后可练习与评分。`,
    confirmText: '去激活',
    cancelText: '返回',
    success: (res) => {
      if (res.confirm) uni.navigateTo({ url: '/pages/activate/activate' })
    },
  })
  return true
}
