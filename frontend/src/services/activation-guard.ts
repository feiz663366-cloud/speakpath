/**
 * 激活闸 · 全站唯一的「这个用户能不能进训练」判断。
 *
 * 产品规则（2026-12-02 拍板）：**没有任何免费赠送或免费试用**。
 * 未激活用户只能看首页上的展示内容，任何功能入口都要先弹提示、引导去输激活码。
 *
 * 为什么要有这个文件：
 * 入口有十来个——首页四张模式卡、底部导航的「记录」、我的页菜单、报告页按钮、
 * 题库页、以及各种 deep link。每个地方各写一遍「查状态 → 弹窗 → 跳激活页」，
 * 早晚漏一处，而漏掉的那处就是「免费入口」。所以判断只留这一个口子：
 *   · 页面里（onLoad / onShow）→ guardEntry()
 *   · 可点击入口里 → promptActivation()
 *
 * 前端这道闸只负责体验（别让人白点、白说），**权威判断在后端**：
 * 所有训练/评分/记录接口都挂了 require_active_user，未激活一律 403 NEED_ACTIVATION。
 */
import { activationApi } from './activation-api'

/** 激活页。带 from=gate，激活成功后激活页会自动把人送回上一页 */
export const ACTIVATE_URL = '/pages/activate/activate?from=gate'
const HOME_URL = '/pages/index/index'

/**
 * 状态缓存 60 秒。
 * 缓存的意义是「一次会话里别每进一页都打一次 /auth/me」；60 秒是为了
 * 激活成功回来后能立刻生效——缓太久会让刚付完钱的人继续被拦。
 */
const CACHE_TTL_MS = 60_000

let cache: { activated: boolean; at: number } | null = null
let inflight: Promise<boolean> | null = null

/** 激活成功后清缓存（激活页会调），下一次判断立刻拿到已激活 */
export function clearActivationCache(): void {
  cache = null
}

/**
 * 是否已激活。
 *
 * 读不到状态时**放行**：网络抖一下就把付费用户挡在门外，比让一个未激活用户
 * 多走一步更糟——后端那道 403 会兜住，前端再按 403 跳激活页。
 */
export function isActivated(force = false): Promise<boolean> {
  const now = Date.now()
  if (!force && cache && now - cache.at < CACHE_TTL_MS) return Promise.resolve(cache.activated)
  if (!force && inflight) return inflight

  inflight = (async () => {
    try {
      const status = await activationApi.me()
      const activated = !!status?.activated
      cache = { activated, at: Date.now() }
      return activated
    } catch {
      return true
    } finally {
      inflight = null
    }
  })()
  return inflight
}

type PromptOptions = {
  /** 不传就用默认文案；不要在文案里出现价格、购买、二维码（个人主体审核红线） */
  content?: string
  /** 用户点了「稍后」之后要做什么（例如留在首页，或退回上一页） */
  onCancel?: () => void
}

/**
 * 需要激活时的统一提示。
 * 已激活 → 直接 true（调用方继续跳转）；未激活 → 弹窗，确认去激活页、取消走 onCancel。
 */
export async function promptActivation(options: PromptOptions = {}): Promise<boolean> {
  if (await isActivated()) return true

  const content =
    options.content ||
    '激活后才能进入训练。请输入激活码解锁全部功能；还没有激活码的，请先在官方渠道获取。'

  return new Promise<boolean>((resolve) => {
    uni.showModal({
      title: '需要激活',
      content,
      confirmText: '去激活',
      cancelText: '稍后',
      success: (res) => {
        if (res.confirm) {
          uni.navigateTo({ url: ACTIVATE_URL })
          resolve(false)
          return
        }
        options.onCancel?.()
        resolve(false)
      },
      fail: () => {
        options.onCancel?.()
        resolve(false)
      },
    })
  })
}

/**
 * 页面级守卫：功能页 onLoad 第一行调它。
 *
 * 返回 false 表示没进来（页面应立即 return，别再请求任何接口）。
 * 未激活时先弹提示；用户取消就回首页——停在一个空白功能页上只会让人以为坏了。
 * 这一层管的是 deep link / 旧入口 / 别人分享的链接，入口点击处那一层管的是手感。
 */
export async function guardEntry(): Promise<boolean> {
  if (await isActivated()) return true
  await promptActivation({ onCancel: () => uni.reLaunch({ url: HOME_URL }) })
  return false
}
