/**
 * 微信小程序「用户隐私保护指引」授权。
 *
 * 背景：2023 年起，小程序调用录音、相册等涉及用户隐私的接口前，必须让用户
 * 先同意《用户隐私保护指引》。若未同意就调用 `recorder.start()`，微信不会
 * 报错，而是直接**静默失败**——表现为"点开始录音没反应"，极难排查。
 *
 * 因此在真正开录音之前，先走一遍 `wx.requirePrivacyAuthorize`：
 * - 基础库过旧没有这个 API → 直接放行（旧版本还没有这套校验）
 * - 用户拒绝 → 抛出明确的中文错误，页面能直接把原因告诉他
 */

type PrivacyApi = {
  requirePrivacyAuthorize: (options: {
    success?: () => void
    fail?: (err: { errMsg?: string }) => void
  }) => void
}

function getWx(): PrivacyApi | null {
  const wxApi = (globalThis as unknown as { wx?: Partial<PrivacyApi> }).wx
  if (wxApi && typeof wxApi.requirePrivacyAuthorize === 'function') {
    return wxApi as PrivacyApi
  }
  return null
}

/**
 * 确保已经取得隐私授权（录音前必须调用）。
 * 非小程序环境直接 resolve，方便两端共用同一段调用代码。
 */
export function ensurePrivacyAuthorized(): Promise<void> {
  return new Promise<void>((resolve, reject) => {
    const wxApi = getWx()
    if (!wxApi) {
      resolve()
      return
    }
    try {
      wxApi.requirePrivacyAuthorize({
        success: () => resolve(),
        fail: () =>
          reject(new Error('需要先同意《用户隐私保护指引》才能录音：请点「同意」后重试')),
      })
    } catch {
      // API 存在但调用异常（极旧基础库的兼容层），不阻塞主流程
      resolve()
    }
  })
}
