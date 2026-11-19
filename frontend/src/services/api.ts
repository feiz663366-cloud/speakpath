// 本地开发默认地址。部署后请改为已备案并配置 HTTPS 的 API 域名。
// 真机调试时：在 frontend 下新建 .env.local，写入
//   VITE_API_BASE_URL=http://<电脑局域网IP>:8000/api/v1
// 然后重新执行 npm run dev:mp-weixin（电脑与手机需连同一个 WiFi）。
import { isMiniProgram } from './platform'

const DEFAULT_BASE_URL = 'http://127.0.0.1:8000/api/v1'
const envBase = ((import.meta as unknown as { env?: Record<string, string> }).env?.VITE_API_BASE_URL || '').trim()
export const API_BASE_URL = (envBase || DEFAULT_BASE_URL).replace(/\/+$/, '')

type RequestOptions = {
  url: string
  method?: 'GET' | 'POST'
  data?: Record<string, unknown>
}

export const TOKEN_KEY = 'yanlianAccessToken'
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
  if (!isWechatMiniProgram()) return Promise.resolve(existing || null)
  if (existing) return Promise.resolve(existing)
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
    uni.request({
      url: `${API_BASE_URL}/speech/synthesize-english`,
      method: 'POST',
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
