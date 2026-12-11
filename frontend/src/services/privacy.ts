/** WeChat Mini Program privacy authorization used before microphone capture. */
type PrivacyResult = { event: 'agree' | 'disagree' }
type ResolvePrivacy = (result: PrivacyResult) => void

type PrivacyApi = {
  requirePrivacyAuthorize?: (options: {
    success?: () => void
    fail?: (err: { errMsg?: string }) => void
  }) => void
  onNeedPrivacyAuthorization?: (callback: (resolve: ResolvePrivacy) => void) => void
}

function getWx(): PrivacyApi | null {
  return (globalThis as unknown as { wx?: PrivacyApi }).wx || null
}

/** Register the app level callback required by wx.requirePrivacyAuthorize. */
export function registerPrivacyAuthorizationHandler(): void {
  const wxApi = getWx()
  if (typeof wxApi?.onNeedPrivacyAuthorization !== 'function') return

  wxApi.onNeedPrivacyAuthorization((resolve) => {
    uni.showModal({
      title: '隐私保护提示',
      content: '录音将用于语音识别、练习评分，并保存到你的练习记录供回放。请先阅读《用户隐私保护指引》。',
      confirmText: '同意并继续',
      cancelText: '暂不同意',
      success: (result) => resolve({ event: result.confirm ? 'agree' : 'disagree' }),
      fail: () => resolve({ event: 'disagree' }),
    })
  })
}

/** Require the Mini Program privacy authorization before starting the recorder. */
export function ensurePrivacyAuthorized(): Promise<void> {
  return new Promise<void>((resolve, reject) => {
    const wxApi = getWx()
    if (typeof wxApi?.requirePrivacyAuthorize !== 'function') {
      // H5 and older WeChat base libraries do not expose this API.
      resolve()
      return
    }
    if (typeof wxApi.onNeedPrivacyAuthorization !== 'function') {
      reject(new Error('当前微信版本无法完成隐私授权，请升级微信后重试'))
      return
    }
    try {
      wxApi.requirePrivacyAuthorize({
        success: () => resolve(),
        fail: () => reject(new Error('需要先同意《用户隐私保护指引》才能录音')),
      })
    } catch {
      reject(new Error('隐私授权暂不可用，请重启小程序后重试'))
    }
  })
}
