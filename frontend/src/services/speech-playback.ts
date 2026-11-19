/**
 * 语音播报队列。
 *
 * 设计目标：
 * 1. 逐句入队、逐句朗读 —— 服务端说到第一句就开始播，不必等整段生成完
 * 2. 可被瞬间打断 —— interrupt() 立刻静音并清空队列，延迟在 10ms 量级
 * 3. 优先零网络路径 —— H5 走浏览器本地语音合成（Windows 上是 SAPI 音色），
 *    比云端 TTS 少了 1 秒以上的网络往返，这是"通话感"的关键
 * 4. 任何环境都不断流 —— 没有可用音色时降级为"按字数估算时长"的静默模式，
 *    字幕照常推进，队列不会卡死
 *
 * 平台差异：
 * - H5：`window.speechSynthesis`（微信小程序**没有这个 API**）
 * - 小程序：小程序侧没有本地合成能力，只能请求后端 TTS 拿 MP3，再交给
 *   `InnerAudioContext` 播放。所以后端提供了 `GET /speech/tts` 直接返回音频流
 *   —— 小程序的播放器只能吃 URL，不能带请求头。
 * - 后端未配置腾讯云语音凭证时，远端合成返回 503，这里自动转入静默模式并
 *   通过 onUnavailable 通知页面（只通知一次，不反复弹窗）。
 */

import { API_BASE_URL } from './api'

export type SpeechHandlers = {
  onSpeakingChange?: (speaking: boolean) => void
  onSentenceStart?: (text: string, index: number) => void
  /** 当前环境无法出声时回调一次，页面可以据此提示"本次仅显示文字" */
  onUnavailable?: (reason: string) => void
}

type Backend = 'browser' | 'remote' | 'silent'

/** 小程序 InnerAudioContext 的最小接口（uni 的类型定义跨端不一致，自己收窄） */
type AudioContextLike = {
  src: string
  volume: number
  playbackRate?: number
  autoplay: boolean
  play: () => void
  stop: () => void
  pause: () => void
  destroy: () => void
  onEnded: (cb: () => void) => void
  onError: (cb: (err: { errMsg?: string; errCode?: number }) => void) => void
  onCanplay?: (cb: () => void) => void
}

function detectBackend(): Backend {
  if (
    typeof window !== 'undefined' &&
    'speechSynthesis' in window &&
    typeof SpeechSynthesisUtterance !== 'undefined'
  ) {
    return 'browser'
  }
  if (typeof uni !== 'undefined' && typeof (uni as unknown as Record<string, unknown>).createInnerAudioContext === 'function') {
    return 'remote'
  }
  return 'silent'
}

/** 语速 → 后端 TTS 的 level（后端按 level 调语速，取值 -1 / -0.5 / 0 / 0.3） */
function levelOfRate(rate: number): string {
  if (rate <= 0.85) return 'beginner'
  if (rate <= 0.95) return 'elementary'
  if (rate <= 1.08) return 'intermediate'
  return 'advanced'
}

export class SpeechPlayer {
  private queue: string[] = []
  private active = false
  private generation = 0
  private handlers: SpeechHandlers
  private rate = 0.95
  private level = 'elementary'
  private watchdog: ReturnType<typeof setTimeout> | null = null
  private spokenCount = 0
  private backend: Backend
  private browserVoice: SpeechSynthesisVoice | null = null
  private audio: AudioContextLike | null = null
  /** 小程序端当前正在播放的临时音频文件，播完/打断后要删掉 */
  private tempFile: string | null = null
  private unavailableNotified = false
  /** 远端合成连续失败次数，超过阈值就不再尝试（避免每句都等一次超时） */
  private remoteFailures = 0
  private disposed = false

  constructor(handlers: SpeechHandlers = {}) {
    this.handlers = handlers
    this.backend = detectBackend()
    if (this.backend === 'browser') {
      this.pickVoice()
      try {
        window.speechSynthesis.onvoiceschanged = () => this.pickVoice()
      } catch {
        /* 某些浏览器只读，忽略 */
      }
    }
  }

  get speaking(): boolean {
    return this.active || this.queue.length > 0
  }

  /** 当前环境是否真的能出声（false 表示只能看字幕） */
  get hasLocalVoice(): boolean {
    if (this.backend === 'browser') return !!this.browserVoice
    if (this.backend === 'remote') return this.remoteFailures === 0
    return false
  }

  get mode(): Backend {
    return this.backend
  }

  setRate(rate: number): void {
    this.rate = Math.min(1.4, Math.max(0.6, rate))
    this.level = levelOfRate(this.rate)
  }

  /** 直接指定后端 TTS 的 level（优先于由语速推导） */
  setLevel(level: string): void {
    if (level) this.level = level
  }

  private pickVoice(): void {
    if (typeof window === 'undefined' || !('speechSynthesis' in window)) return
    const voices = window.speechSynthesis.getVoices() || []
    if (!voices.length) return
    const preferred = [
      'Microsoft Zira',
      'Microsoft Aria',
      'Microsoft Jenny',
      'Google US English',
      'Samantha',
    ]
    for (const name of preferred) {
      const hit = voices.find((item) => item.name.includes(name))
      if (hit) {
        this.browserVoice = hit
        return
      }
    }
    this.browserVoice =
      voices.find((item) => item.lang === 'en-US') ||
      voices.find((item) => item.lang?.startsWith('en')) ||
      null
  }

  /** 入队一句，立即尝试开始朗读 */
  enqueue(text: string): void {
    if (this.disposed) return
    const sentence = (text || '').trim()
    if (!sentence) return
    this.queue.push(sentence)
    this.pump()
  }

  /** 打断：立刻停止播放并丢弃尚未朗读的内容 */
  interrupt(): void {
    this.generation += 1
    this.queue = []
    this.clearWatchdog()
    if (this.backend === 'browser' && typeof window !== 'undefined' && 'speechSynthesis' in window) {
      try {
        window.speechSynthesis.cancel()
      } catch {
        /* ignore */
      }
    }
    this.stopRemoteAudio()
    const wasActive = this.active
    this.active = false
    if (wasActive) this.handlers.onSpeakingChange?.(false)
  }

  dispose(): void {
    this.interrupt()
    this.disposed = true
    if (this.backend === 'browser' && typeof window !== 'undefined' && 'speechSynthesis' in window) {
      try {
        window.speechSynthesis.onvoiceschanged = null
      } catch {
        /* ignore */
      }
    }
  }

  private pump(): void {
    if (this.active) return
    const next = this.queue.shift()
    if (next === undefined) return
    this.active = true
    this.handlers.onSpeakingChange?.(true)
    const index = this.spokenCount
    this.spokenCount += 1
    this.handlers.onSentenceStart?.(next, index)
    this.speak(next, this.generation)
  }

  private speak(text: string, token: number): void {
    // 英文按词数估算；中文按字估算。两者取合理值，只用于"看门狗"兜底。
    const words = text.split(/\s+/).filter(Boolean).length
    const chars = text.length
    const estimatedMs = Math.max(700, (Math.max(words / 2.6, chars / 5.2)) * 1000)

    const finish = () => {
      if (token !== this.generation) return
      this.clearWatchdog()
      this.active = false
      if (this.queue.length) {
        this.pump()
      } else {
        this.handlers.onSpeakingChange?.(false)
      }
    }

    if (this.backend === 'browser') {
      this.speakBrowser(text, estimatedMs, finish)
      return
    }
    if (this.backend === 'remote' && this.remoteFailures < 2) {
      this.speakRemote(text, estimatedMs, finish)
      return
    }
    // 静默模式：按估算时长推进队列，保证流水线不中断
    this.watchdog = setTimeout(finish, estimatedMs)
  }

  private speakBrowser(text: string, estimatedMs: number, finish: () => void): void {
    try {
      window.speechSynthesis.cancel()
      const utterance = new SpeechSynthesisUtterance(text)
      utterance.lang = 'en-US'
      utterance.rate = this.rate
      utterance.pitch = 1
      if (this.browserVoice) utterance.voice = this.browserVoice
      utterance.onend = finish
      utterance.onerror = finish
      // 看门狗：某些环境（无音色/标签页切后台）onend 不触发，避免队列卡死
      this.watchdog = setTimeout(finish, estimatedMs * 1.8 + 1500)
      window.speechSynthesis.speak(utterance)
    } catch {
      this.watchdog = setTimeout(finish, 300)
    }
  }

  private speakRemote(text: string, estimatedMs: number, finish: () => void): void {
    let settled = false
    const done = () => {
      if (settled) return
      settled = true
      this.clearWatchdog()
      this.stopRemoteAudio()
      finish()
    }

    // 网络 + 合成 + 落盘 + 起播，耗时会明显超过播放时长，看门狗给足冗余
    this.watchdog = setTimeout(done, estimatedMs * 1.8 + 8000)
    void this.playRemote(text, done)
  }

  /**
   * 小程序播放链路：POST 拿 base64 → 写入本地临时文件 → InnerAudioContext 播本地路径 → 播完删文件。
   *
   * 为什么不直接把网络地址丢给播放器：音频播放走的是媒体通道，域名校验行为随基础库
   * 版本有差异，而 `uni.request` 的域名白名单是确定的（只要配了 request 合法域名就能用）。
   * 项目里英文对话页已有同样的成熟做法，这里保持同一条路径，减少踩坑面。
   */
  private async playRemote(text: string, done: () => void): Promise<void> {
    // 合成期间用户可能已经打断（generation 递增），此时不能再出声
    const gen = this.generation
    const aborted = () => this.disposed || gen !== this.generation
    try {
      const result = await new Promise<{ audio_base64?: string; codec?: string; detail?: string }>(
        (resolve, reject) => {
          uni.request({
            url: `${API_BASE_URL}/speech/synthesize-english`,
            method: 'POST',
            data: { text, level: this.level },
            timeout: 20000,
            success: (res) => {
              if (res.statusCode >= 200 && res.statusCode < 300) {
                resolve(res.data as { audio_base64?: string })
                return
              }
              const detail = (res.data as { detail?: string })?.detail
              reject(new Error(detail || `语音合成失败（${res.statusCode}）`))
            },
            fail: (err) => reject(new Error(err?.errMsg || '语音合成请求失败')),
          })
        },
      )
      const base64 = result?.audio_base64
      if (!base64) throw new Error('语音合成没有返回音频')
      if (aborted()) {
        done()
        return
      }

      const filePath = await this.writeTempAudio(base64)
      if (aborted()) {
        this.removeTempAudio(filePath)
        done()
        return
      }
      this.tempFile = filePath

      const audio = (uni as unknown as { createInnerAudioContext: () => AudioContextLike }).createInnerAudioContext()
      this.audio = audio
      audio.autoplay = false
      audio.volume = 1
      audio.onEnded(done)
      audio.onError(() => {
        this.remoteFailures += 1
        if (this.remoteFailures >= 2 && !this.unavailableNotified) {
          this.unavailableNotified = true
          this.backend = 'silent'
          this.handlers.onUnavailable?.('当前环境无法播放语音，本次只显示文字。')
        }
        done()
      })
      audio.src = filePath
      audio.play()
    } catch (error) {
      // 最常见的原因是后端没配腾讯云 TTS（返回 503）。不弹窗打断对话，只降级。
      this.remoteFailures += 1
      if (this.remoteFailures >= 2 && !this.unavailableNotified) {
        this.unavailableNotified = true
        this.backend = 'silent'
        this.handlers.onUnavailable?.('语音播报未开启，AI 回复将以文字显示。')
      }
      done()
    }
  }

  /** 把 base64 音频写成小程序本地临时文件，返回文件路径 */
  private writeTempAudio(base64: string): Promise<string> {
    return new Promise<string>((resolve, reject) => {
      const root = (globalThis as unknown as { wx?: { env?: { USER_DATA_PATH?: string } } }).wx?.env?.USER_DATA_PATH
      const manager = (uni as unknown as {
        getFileSystemManager?: () => {
          writeFile: (options: Record<string, unknown>) => void
        }
      }).getFileSystemManager?.()
      if (!root || !manager) {
        reject(new Error('当前环境不支持写入音频文件'))
        return
      }
      const filePath = `${root}/yanlian-tts-${Date.now()}-${Math.floor(Math.random() * 1000)}.mp3`
      manager.writeFile({
        filePath,
        data: base64,
        encoding: 'base64',
        success: () => resolve(filePath),
        fail: (err: { errMsg?: string }) => reject(new Error(err?.errMsg || '音频文件写入失败')),
      })
    })
  }

  private removeTempAudio(filePath: string | null): void {
    if (!filePath) return
    try {
      const manager = (uni as unknown as {
        getFileSystemManager?: () => { unlink: (options: Record<string, unknown>) => void }
      }).getFileSystemManager?.()
      manager?.unlink({ filePath, fail: () => undefined })
    } catch {
      /* 清理失败不影响功能 */
    }
    if (this.tempFile === filePath) this.tempFile = null
  }

  private stopRemoteAudio(): void {
    const audio = this.audio
    this.audio = null
    if (audio) {
      try {
        audio.stop()
      } catch {
        /* ignore */
      }
      try {
        audio.destroy()
      } catch {
        /* ignore */
      }
    }
    this.removeTempAudio(this.tempFile)
  }

  private clearWatchdog(): void {
    if (this.watchdog) {
      clearTimeout(this.watchdog)
      this.watchdog = null
    }
  }
}
