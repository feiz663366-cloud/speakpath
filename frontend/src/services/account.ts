/**
 * 网页版账号：激活码即账号，口令作第二因素。
 *
 * 为什么网页版不能沿用微信登录：
 * 网页版没有 openid，`wx.login` 在浏览器里拿不到 code，而后端所有接口都要
 * Authorization。改造前 web 端的做法是「没有 token 就不带」，靠后端开发环境的
 * 匿名放行勉强能跑——一旦上线，所有客户会共用同一个匿名账号，训练记录全部串在一起。
 *
 * 设计取舍：
 * - **每个激活码最多 3 个不同浏览器**。主标识是本地随机生成的 `browser_id`
 *   （localStorage + Cookie 双存），指纹只用于本地 ID 丢失时辅助认回同一个浏览器；
 *   满 3 个后新浏览器会被拦截，需卖家通过管理接口解绑旧浏览器。
 * - 口令 4–8 位数字，足够短好记，配合「码本身当 salt」+ 5 次失败锁定，
 *   挡住「转发码」和「猜口令」两个威胁；浏览器名额限制用于减少一码多设备外传。
 * - 具体识别方式与边界处理见 docs/BROWSER_LIMIT.md。
 */
import { API_BASE_URL, NEED_CODE_LOGIN, TOKEN_KEY } from './env'
import { isMiniProgram } from './platform'
import { getBrowserIdentity } from './browser-identity'

export { NEED_CODE_LOGIN }

/** 登录页路径。改这里一处即可，别在业务代码里散落字符串。 */
export const LOGIN_PAGE = '/pages/login/login'

export type CodeState =
  /** 全新未激活：需要设置口令 */
  | 'fresh'
  /** 已设过口令：直接输口令登录 */
  | 'ready'
  /** 小程序期内激活过的老码，绑的是微信身份，网页版认不了 */
  | 'legacy'

export type CodeCheck = {
  code: string
  state: CodeState
  plan_name?: string | null
  browsers_used?: number
  max_browsers?: number
  browser_bound?: boolean
}

export type WebSession = {
  token: string
  userId: string
  daysLeft: number
  isPermanent: boolean
  vipExpireAt: string | null
}

export function isWeb(): boolean {
  // 复用 platform.ts 的判定，不要在这里另造一套：
  // 用 `typeof wx` 判断在部分小程序基础库里拿不到（wx 不一定挂在 globalThis 上），
  // 判错的后果是「小程序端被当成网页版、要求输激活码」，属于上线级事故。
  return !isMiniProgram()
}

export function readToken(): string {
  try {
    return (uni.getStorageSync(TOKEN_KEY) as string) || ''
  } catch {
    return ''
  }
}

export function writeToken(token: string): void {
  uni.setStorageSync(TOKEN_KEY, token)
}

export function clearToken(): void {
  try {
    uni.removeStorageSync(TOKEN_KEY)
  } catch {
    /* 忽略：清缓存失败不影响后续流程 */
  }
}

/** 未登录时把用户送到登录页。用 reLaunch，避免堆一层退不掉的页面。 */
let lastGoLoginAt = 0

export function goLogin(): void {
  // 一个页面往往并发发起多个请求，每个都会走到这里。
  // 不做节流会连续 reLaunch 好几次，页面闪一下再闪回来。
  const now = Date.now()
  if (now - lastGoLoginAt < 1200) return
  const pages = getCurrentPages()
  const current = pages.length ? `/${pages[pages.length - 1].route || ''}` : ''
  if (current === LOGIN_PAGE) return
  lastGoLoginAt = now
  uni.reLaunch({ url: LOGIN_PAGE })
}

type RawResponse = { status: number; data: unknown }

function post(path: string, body: unknown): Promise<RawResponse> {
  return new Promise((resolve, reject) => {
    uni.request({
      url: `${API_BASE_URL}${path}`,
      method: 'POST',
      data: body as Record<string, unknown>,
      timeout: 20000,
      header: { 'Content-Type': 'application/json' },
      success: (res) => resolve({ status: res.statusCode ?? 0, data: res.data }),
      fail: (err) => reject(new Error(err?.errMsg || '网络连接失败，请检查网络后重试')),
    })
  })
}

/** 从后端错误体里取 detail。这几个接口的 detail 都是给人看的中文，直接展示。 */
function detailOf(data: unknown, fallback: string): string {
  const detail = (data as { detail?: unknown })?.detail
  return typeof detail === 'string' && detail ? detail : fallback
}

function toSession(payload: unknown): WebSession {
  const body = payload as {
    access_token?: string
    user?: { id?: string; days_left?: number; is_permanent?: boolean; vip_expire_at?: string | null }
  }
  const token = body?.access_token || ''
  if (!token) throw new Error('登录失败：服务端没有返回令牌')
  writeToken(token)
  return {
    token,
    userId: body.user?.id || '',
    daysLeft: body.user?.days_left ?? 0,
    isPermanent: Boolean(body.user?.is_permanent),
    vipExpireAt: body.user?.vip_expire_at ?? null,
  }
}

/** 输入码之后先问一句：这张码要「设口令」还是「输口令」，本浏览器有没有名额。 */
export async function checkCode(code: string): Promise<CodeCheck> {
  const identity = getBrowserIdentity()
  const res = await new Promise<RawResponse>((resolve, reject) => {
    uni.request({
      url: `${API_BASE_URL}/auth/code/check`,
      method: 'GET',
      data: { code, ...identity },
      timeout: 20000,
      success: (r) => resolve({ status: r.statusCode ?? 0, data: r.data }),
      fail: (err) => reject(new Error(err?.errMsg || '网络连接失败，请检查网络后重试')),
    })
  })
  if (res.status >= 200 && res.status < 300) return res.data as CodeCheck
  throw new Error(detailOf(res.data, '激活码校验失败，请稍后重试'))
}

export async function activateCode(code: string, pin: string): Promise<WebSession> {
  const identity = getBrowserIdentity()
  const res = await post('/auth/code/activate', { code, pin, ...identity })
  if (res.status >= 200 && res.status < 300) return toSession(res.data)
  throw new Error(detailOf(res.data, '激活失败，请稍后重试'))
}

export async function loginWithCode(code: string, pin: string): Promise<WebSession> {
  const identity = getBrowserIdentity()
  const res = await post('/auth/code/login', { code, pin, ...identity })
  if (res.status >= 200 && res.status < 300) return toSession(res.data)
  throw new Error(detailOf(res.data, '登录失败，请核对激活码与口令'))
}
