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

type Options = {
  path: string
  method?: 'GET' | 'POST' | 'PUT'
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
      throw new ApiError((error as Error)?.message || '微信登录失败，请稍后重试', 0, 'LOGIN_FAILED')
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
