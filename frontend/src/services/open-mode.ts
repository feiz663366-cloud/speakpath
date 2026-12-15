/**
 * 网页版验证期模式（后端起 OPEN_MODE 时开启）。
 *
 * 这个模式下没有账号：打开就能练、评分直接出、记录不保存。
 * 前端需要据此做两件事：
 *   1. 网页版没登录令牌时，先探一次后端是不是开放模式，是就不用去登录页；
 *   2. 隐藏会员/记录入口（个人页会员卡与训练记录、底部「报告」、题库收藏），
 *      避免用户点进去看到一个永远空的记录页或输码页。
 *
 * 判定入口只放在这里：后端公开接口 `/ielts/status` 返回 `open_mode`。
 * 结果是同步可读的缓存（isOpenMode），异步探测（detectOpenMode）并发请求会合并。
 */
import { API_BASE_URL } from './env'

let cached: boolean | null = null
let inflight: Promise<boolean> | null = null

/** 当前是否已确认为开放模式（同步读，供模板/请求层在探测完成后判断） */
export function isOpenMode(): boolean {
  return cached === true
}

/** 清掉缓存，下一次重新探测（测试/切换环境用） */
export function resetOpenMode(): void {
  cached = null
  inflight = null
}

/**
 * 探测后端是否为开放模式。
 *
 * 失败时返回 false 但不写缓存：网络抖一下不该把页面永久当成普通登录模式；
 * 本次按普通模式走（会照旧去登录页），下次请求再探一次。
 */
export async function detectOpenMode(force = false): Promise<boolean> {
  if (!force && cached !== null) return cached
  if (!force && inflight) return inflight
  inflight = (async () => {
    try {
      const result = await new Promise<{ status: number; data: unknown }>((resolve, reject) => {
        uni.request({
          url: `${API_BASE_URL}/ielts/status`,
          method: 'GET',
          timeout: 8000,
          success: (res) => resolve({ status: res.statusCode ?? 0, data: res.data }),
          fail: (err) => reject(err),
        })
      })
      if (result.status >= 200 && result.status < 300) {
        const data = result.data as { open_mode?: unknown } | undefined
        cached = data?.open_mode === true
        return cached
      }
      return false
    } catch {
      return false
    } finally {
      inflight = null
    }
  })()
  return inflight
}
