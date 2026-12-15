/**
 * 匿名访问/完成埋点：只用于运营看板的完成率、7 天复用率。
 *
 * visitor_id 是本地生成的一串随机字符，不代表个人身份，不上传任何设备信息；
 * 上报失败一律静默吞掉，不能影响正常练习。
 */
import { API_BASE_URL } from './env'

const VISITOR_KEY = 'yanlianVisitorId'
const VALID_ID = /^[A-Za-z0-9_-]{8,64}$/

function getVisitorId(): string {
  try {
    const saved = uni.getStorageSync(VISITOR_KEY)
    if (typeof saved === 'string' && VALID_ID.test(saved)) return saved
  } catch {
    /* 读缓存失败时重新生成 */
  }
  const random = Math.random().toString(36).slice(2, 10)
  const id = `v_${Date.now().toString(36)}_${random}`
  try {
    uni.setStorageSync(VISITOR_KEY, id)
  } catch {
    /* 存不进去就本次用内存值 */
  }
  return id
}

export function trackEvent(event: 'visit' | 'complete'): void {
  try {
    uni.request({
      url: `${API_BASE_URL}/analytics/event`,
      method: 'POST',
      data: { visitor_id: getVisitorId(), event },
      timeout: 10000,
      header: { 'Content-Type': 'application/json' },
      success: () => {},
      fail: () => {},
    })
  } catch {
    /* 埋点失败不影响页面 */
  }
}
