// 本地开发默认地址。部署后请改为已备案并配置 HTTPS 的 API 域名。
// 真机调试时：在 frontend 下新建 .env.local，写入
//   VITE_API_BASE_URL=http://<电脑局域网IP>:8000/api/v1
// 然后重新执行 npm run dev:mp-weixin（电脑与手机需连同一个 WiFi）。
import { isMiniProgram } from './platform'
import { NEED_CODE_LOGIN as NEED_LOGIN } from './env'

// 常量统一放在 env.ts（api.ts 与 account.ts 互相需要，下沉可避免循环依赖）。
// 这里转出去，其他模块原有的 `from './api'` 写法不用改。
export { API_BASE_URL, TOKEN_KEY, NEED_CODE_LOGIN } from './env'
import { API_BASE_URL, TOKEN_KEY } from './env'

type RequestOptions = {
  url: string
  method?: 'GET' | 'POST'
  data?: Record<string, unknown>
}

let loginPromise: Promise<string | null> | null = null

function isWechatMiniProgram(): boolean {
  return isMiniProgram()
}

function requestCore<T>(options: RequestOptions, token?: string): Promise<T> {
  return new Promise((resolve, reject) => {
    uni.request({
      url: `${API_BASE_URL}${options.url}`,
      method: options.method || 'POST',
      data: options.data || {},
      timeout: 90000,
      header: token ? { Authorization: `Bearer ${token}` } : {},
      success: (res) => {
        if (res.statusCode >= 200 && res.statusCode < 300) {
          resolve(res.data as T)
          return
        }
        const body = res.data as { detail?: string; message?: string }
        if (res.statusCode === 401) uni.removeStorageSync(TOKEN_KEY)
        reject(new Error(body?.detail || body?.message || `请求失败（${res.statusCode}）`))
      },
      fail: (error) => reject(new Error(error.errMsg || '网络连接失败，请检查后端服务是否启动。')),
    })
  })
}

export function wechatLogin(): Promise<string | null> {
  const existing = uni.getStorageSync(TOKEN_KEY)
  if (existing) return Promise.resolve(existing as string)

  // 网页版（H5）：没有微信可用，唯一身份来源是「激活码 + 口令」。
  // 改造前这里返回 null，请求不带 Authorization，靠后端开发环境的匿名放行才跑得通；
  // 那样一上线，所有客户就会共用一个匿名账号，训练记录全部串在一起。
  if (!isWechatMiniProgram()) {
    return Promise.reject(new Error(NEED_LOGIN))
  }

  if (loginPromise) return loginPromise
  loginPromise = new Promise<string | null>((resolve, reject) => {
    uni.login({
      provider: 'weixin',
      success: async ({ code }) => {
        try {
          const result = await requestCore<{ access_token: string }>({ url: '/auth/wechat/login', data: { code } })
          uni.setStorageSync(TOKEN_KEY, result.access_token)
          resolve(result.access_token)
        } catch (error) {
          reject(error)
        } finally {
          loginPromise = null
        }
      },
      fail: (error) => {
        loginPromise = null
        reject(new Error(error.errMsg || '微信登录失败'))
      },
    })
  })
  return loginPromise
}

export function apiRequest<T>(options: RequestOptions): Promise<T> {
  if (options.url === '/auth/wechat/login') return requestCore<T>(options)
  return wechatLogin().then((token) => requestCore<T>(options, token || undefined))
}

export function uploadEnglishAudio(filePath: string, format = 'mp3'): Promise<{ text: string; language: string }> {
  return new Promise((resolve, reject) => {
    uni.uploadFile({
      url: `${API_BASE_URL}/speech/transcribe-english`,
      filePath,
      name: 'file',
      formData: { audio_format: format },
      timeout: 90000,
      success: (res) => {
        let body: { text?: string; detail?: string }
        try {
          body = JSON.parse(res.data || '{}')
        } catch {
          reject(new Error('语音识别服务返回了无法读取的内容。'))
          return
        }
        if (res.statusCode >= 200 && res.statusCode < 300 && body.text) {
          resolve({ text: body.text, language: 'en' })
        } else {
          reject(new Error(body.detail || '语音识别失败，请改用文字输入。'))
        }
      },
      fail: (error) => reject(new Error(error.errMsg || '录音上传失败。')),
    })
  })
}

export function synthesizeEnglishSpeech(text: string, level: string): Promise<{ audio_base64: string; codec: string }> {
  return new Promise((resolve, reject) => {
    // 和 requestCore 一样带上令牌：开发环境后端匿名放行，漏掉这行在本地测不出来，
    // 上线后音频接口直接 401，表现是「字幕有、声音没有」。
    const token = (uni.getStorageSync(TOKEN_KEY) as string) || ''
    uni.request({
      url: `${API_BASE_URL}/speech/synthesize-english`,
      method: 'POST',
      header: token ? { Authorization: `Bearer ${token}` } : {},
      data: { text, level },
      timeout: 90000,
      success: (res) => {
        if (res.statusCode >= 200 && res.statusCode < 300) {
          resolve(res.data as { audio_base64: string; codec: string })
          return
        }
        const body = res.data as { detail?: string }
        reject(new Error(body?.detail || '语音合成失败'))
      },
      fail: (error) => reject(new Error(error.errMsg || '语音合成请求失败')),
    })
  })
}

/**
 * 预热语音：把接下来要朗读的题干提前合成好。
 *
 * 为什么需要：神经语音（Edge TTS）一次合成要 2–4 秒，而"考官读题"是用户点进来
 * 第一件事。预热后后端命中缓存，点播放基本立刻出声；代价只是几次后台请求。
 * 失败一律吞掉——预热只是优化，不能影响主流程。
 */
export function prefetchEnglishSpeech(text: string, level: string): void {
  const trimmed = (text || '').trim()
  if (!trimmed) return
  void synthesizeEnglishSpeech(trimmed, level).catch(() => undefined)
}
