/**
 * 实时通话客户端：一条 WebSocket 承载整通电话。
 *
 * 只做协议收发与断线处理，不含任何业务状态，方便单独测试。
 *
 * 平台差异（为什么不用 `new WebSocket`）：
 * 微信小程序**没有浏览器 WebSocket 构造函数**，只能用 `wx.connectSocket`。
 * uni-app 把它统一封装成 `uni.connectSocket`，H5 端内部映射到原生 WebSocket，
 * 因此两端共用同一条代码路径；代价是拿不到 `readyState`，得自己维护状态机。
 */
import { API_BASE_URL } from './api'
import { arrayBufferToBase64 } from './base64'

export type AsrStatus = {
  provider: string
  model_ready: boolean
  model_dir?: string
  load_error?: string | null
}

export type LiveEvent =
  | { type: 'ready'; asr: AsrStatus; sample_rate: number; level?: string; mode?: string; topic?: string }
  | { type: 'asr'; partial?: string; final?: string }
  | { type: 'reply_start'; turn: number }
  | { type: 'reply_delta'; text: string }
  | { type: 'reply_sentence'; text: string }
  | { type: 'reply_done'; text: string; interrupted: boolean }
  | { type: 'enrich'; translation?: string; correction?: string; phrases?: string[] }
  | { type: 'error'; message: string; fatal?: string }

export type LiveHandlers = {
  onEvent: (event: LiveEvent) => void
  onClose?: (code: number, reason: string) => void
  onOpen?: () => void
}

/** uni.connectSocket 返回的 SocketTask（uni 的类型定义在各端不完全一致，这里自己收窄） */
type SocketTask = {
  send: (options: { data: string; fail?: (err: unknown) => void }) => void
  close: (options?: { code?: number; reason?: string }) => void
  onOpen: (cb: () => void) => void
  onMessage: (cb: (res: { data: unknown }) => void) => void
  onError: (cb: (err: { errMsg?: string }) => void) => void
  onClose: (cb: (res: { code?: number; reason?: string }) => void) => void
}

function liveUrl(): string {
  const base = API_BASE_URL.replace(/\/$/, '')
  const token = encodeURIComponent(String(uni.getStorageSync('yanlianAccessToken') || ''))
  const suffix = token ? `?token=${token}` : ''
  if (base.startsWith('https://')) return `wss://${base.slice(8)}/english/live${suffix}`
  if (base.startsWith('http://')) return `ws://${base.slice(7)}/english/live${suffix}`
  return `${base}/english/live${suffix}`
}

export class LiveClient {
  private socket: SocketTask | null = null
  private handlers: LiveHandlers
  private pending: string[] = []
  private openPromise: Promise<LiveEvent> | null = null
  private closedByUser = false
  private state: 'idle' | 'connecting' | 'open' | 'closed' = 'idle'

  constructor(handlers: LiveHandlers) {
    this.handlers = handlers
  }

  get connected(): boolean {
    return this.state === 'open'
  }

  connect(timeoutMs = 8000): Promise<LiveEvent> {
    if (this.openPromise) return this.openPromise
    this.closedByUser = false
    this.state = 'connecting'
    this.openPromise = new Promise<LiveEvent>((resolve, reject) => {
      let settled = false
      let task: SocketTask

      const fail = (message: string) => {
        if (settled) return
        settled = true
        clearTimeout(timer)
        this.state = 'closed'
        this.openPromise = null
        reject(new Error(message))
      }

      try {
        task = uni.connectSocket({ url: liveUrl(), complete: () => {} }) as unknown as SocketTask
      } catch (error) {
        fail((error as Error)?.message || '无法建立实时连接')
        return
      }
      this.socket = task

      const timer = setTimeout(() => {
        if (settled) return
        try {
          task.close({ code: 1000, reason: 'timeout' })
        } catch {
          /* ignore */
        }
        fail('连接实时服务超时，请确认后端已启动。')
      }, timeoutMs)

      task.onOpen(() => {
        this.state = 'open'
        this.handlers.onOpen?.()
        // 把排队指令补发出去
        while (this.pending.length) {
          const payload = this.pending.shift()
          if (payload) this.sendRaw(payload)
        }
      })

      task.onMessage((res) => {
        let data: LiveEvent
        try {
          data = JSON.parse(String(res?.data)) as LiveEvent
        } catch {
          return
        }
        if (!settled && data.type === 'ready') {
          settled = true
          clearTimeout(timer)
          resolve(data)
        }
        this.handlers.onEvent(data)
      })

      task.onError((err) => {
        fail(err?.errMsg || '实时服务连接失败，请确认后端已启动且端口为 8000。')
      })

      task.onClose((res) => {
        clearTimeout(timer)
        const wasSettled = settled
        this.state = 'closed'
        this.socket = null
        this.openPromise = null
        if (!wasSettled) {
          settled = true
          reject(new Error('实时服务已断开，请重新连接。'))
        }
        this.handlers.onClose?.(res?.code ?? 1006, res?.reason || '')
      })
    })
    return this.openPromise
  }

  private sendRaw(text: string): void {
    if (!this.socket) return
    try {
      this.socket.send({ data: text })
    } catch {
      /* 发送失败交给 onError / onClose 处理 */
    }
  }

  private raw(payload: Record<string, unknown>): void {
    const text = JSON.stringify(payload)
    if (this.state === 'open') {
      this.sendRaw(text)
    } else if (this.state === 'connecting') {
      this.pending.push(text)
    }
  }

  start(options: { level: string; mode: string; topic: string; enrich?: boolean }): void {
    this.raw({ type: 'start', ...options })
  }

  /** 请求 AI 先开口（接通时的第一句） */
  open(): void {
    this.raw({ type: 'open' })
  }

  sendAudio(pcm: ArrayBuffer): void {
    if (this.state !== 'open') return
    this.raw({ type: 'audio', pcm: arrayBufferToBase64(pcm) })
  }

  /** 直接送一段文字（手动输入，或前端其它识别结果） */
  sendText(text: string): void {
    this.raw({ type: 'text', text })
  }

  /** 通知服务端"这句说完了"，立刻定稿 */
  endOfSpeech(): void {
    this.raw({ type: 'eos' })
  }

  /** 打断：立刻停止 AI 继续生成 */
  interrupt(): void {
    this.raw({ type: 'interrupt' })
  }

  close(): void {
    this.closedByUser = true
    try {
      this.raw({ type: 'end' })
    } catch {
      /* ignore */
    }
    try {
      this.socket?.close({ code: 1000, reason: 'user' })
    } catch {
      /* ignore */
    }
    this.socket = null
    this.openPromise = null
    this.state = 'closed'
    this.pending = []
  }

  get wasClosedByUser(): boolean {
    return this.closedByUser
  }
}
