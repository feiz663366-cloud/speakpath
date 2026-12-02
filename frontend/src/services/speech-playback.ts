/**
 * 语音播报队列。
 *
 * 设计目标：
 * 1. 逐句入队、逐句朗读 —— 服务端说到第一句就开始播，不必等整段生成完
 * 2. 可被瞬间打断 —— interrupt() 立刻静音并清空队列，延迟在 10ms 量级
 * 3. 音色优先走服务端 —— 后端用 Edge TTS 的英式神经语音（en-GB-RyanNeural），
 *    是真人录音级的音色；浏览器内置的 speechSynthesis 在 Windows 上是 SAPI 逐词
 *    拼接出来的电子音，用户听感非常"机械"，只作兜底，不作首选。
 * 4. 任何环境都不断流 —— 远端和本地都不可用时降级为"按字数估算时长"的静默模式，
 *    字幕照常推进，队列不会卡死
 *
 * 平台差异：
 * - H5：远端合成拿到 base64 → 拼 `data:audio/mpeg;base64,...` 交给 `HTMLAudioElement`
 *   播放（不落盘，<audio> 不需要 CORS）。兜底才是 `window.speechSynthesis`。
 * - 小程序：小程序侧没有本地合成能力，只能请求后端 TTS 拿 MP3，写入本地临时文件后
 *   交给 `InnerAudioContext` 播放（小程序播放器只能吃路径，不能带请求头）。
 *
 * 鉴权：两条链路都必须带 Authorization。开发环境后端会匿名放行，所以这里漏加
 * 请求头在本地永远测不出来，上线后直接 401 —— 必须显式带上。
 */

import { API_BASE_URL } from './env'
import { readToken } from './account'

export type SpeechHandlers = {
  onSpeakingChange?: (speaking: boolean) => void
  onSentenceStart?: (text: string, index: number) => void
  /** 当前环境无法出声时回调一次，页面可以据此提示"本次仅显示文字" */
  onUnavailable?: (reason: string) => void
}

type Backend = 'remote' | 'browser' | 'silent'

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

/** 浏览器本地语音合成是否可用（只当兜底，音色偏电子） */
function hasBrowserSynthesis(): boolean {
  return (
    typeof window !== 'undefined' &&
    'speechSynthesis' in window &&
    typeof SpeechSynthesisUtterance !== 'undefined'
  )
}

/** uni 的音频播放能力（H5 与小程序都有；纯浏览器环境可能没有） */
function hasUniAudio(): boolean {
  return (
    typeof uni !== 'undefined' &&
    typeof (uni as unknown as Record<string, unknown>).createInnerAudioContext === 'function'
  )
}

/** 能不能直接用 <audio> 播 data URI —— 只有真正的浏览器环境才行 */
function hasHtmlAudio(): boolean {
  return typeof window !== 'undefined' && typeof Audio !== 'undefined'
}

function detectBackend(): Backend {
  // 首选远端神经语音：只要网络和后端在，音色就是雅思听力的水准
  if (hasUniAudio()) return 'remote'
  if (hasBrowserSynthesis()) return 'browser'
  return 'silent'
}

/** 语速 → 后端 TTS 的 level（后端按 level 调语速） */
function levelOfRate(rate: number): string {
  if (rate <= 0.85) return 'beginner'
  if (rate <= 0.95) return 'elementary'
  if (rate <= 1.08) return 'intermediate'
  return 'advanced'
}

/**
 * 正常语速档。**预热和播放必须用同一个 level，否则缓存永远不命中。**
 *
 * 后端缓存键是 `(text, level)` 二元组。历史上页面自己传 level 去预热，
 * 一旦与播放档不一致，预热就是白跑——
 * 冷启动那 2–4 秒照样要等，而且不报错，只在真机上表现为「第一句特别慢」。
 * 所以默认档只在这里定义一次，页面不再手写字面量。
 */
export const DEFAULT_SPEECH_LEVEL = 'intermediate'

export class SpeechPlayer {
  private queue: string[] = []
  private active = false
  private generation = 0
  private handlers: SpeechHandlers
  /**
   * 默认语速必须是「正常」，不是「放慢」。
   *
   * 原来这里是 0.95，而 levelOfRate(0.95) 恰好落在 elementary 档，后端按 -8% 朗读——
   * 也就是说考官一直在用**放慢的**语速读题，而它同时又是「示范答案」的音源（读者按
   * 这个速度模仿）。两件事都错：真题考官是正常语速，Part 3 尤其快；放慢练习会给
   * 人「我听得懂考官」的错觉，进考场第一句就崩。
   *
   * 需要放慢的地方自己显式调 setRate —— 慢是特例，不该是默认。
   */
  private rate = 1.0
  private level = DEFAULT_SPEECH_LEVEL
  private watchdog: ReturnType<typeof setTimeout> | null = null
  private spokenCount = 0
  private backend: Backend
  private browserVoice: SpeechSynthesisVoice | null = null
  private audio: AudioContextLike | null = null
  /** H5 的播放器（data URI 直接喂给它，不落盘） */
  private audioEl: HTMLAudioElement | null = null
  /** 小程序端当前正在播放的临时音频文件，播完/打断后要删掉 */
  private tempFile: string | null = null
  private unavailableNotified = false
  /** 远端合成连续失败次数，超过阈值就本句改用浏览器音色（避免每句都等一次超时） */
  private remoteFailures = 0
  private disposed = false

  constructor(handlers: SpeechHandlers = {}) {
    this.handlers = handlers
    this.backend = detectBackend()
    if (hasBrowserSynthesis()) {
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
    if (this.backend === 'remote') return this.remoteFailures < 2 || !!this.browserVoice
    if (this.backend === 'browser') return !!this.browserVoice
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

  /**
   * 预热：让后端先把这段文本合成好，点播放时不用等。
   *
   * **必须走这个方法，不要在外面自己拼 level。** 后端缓存键是 `(text, level)`，
   * 播放时用的是 `this.level`；只要预热传了别的档，缓存就 100% 不命中，
   * 表现为「第一句特别慢」而不报任何错。把 level 收进来，这类错配就写不出来。
   */
  warm(texts: string[]): void {
    for (const text of texts) {
      const trimmed = (text || '').trim()
      if (!trimmed) continue
      void this.requestAudio(trimmed, this.level).catch(() => undefined)
    }
  }

  private pickVoice(): void {
    if (typeof window === 'undefined' || !('speechSynthesis' in window)) return
    const voices = window.speechSynthesis.getVoices() || []
    if (!voices.length) return
    // 兜底也尽量挑英式/接近雅思口音的音色，但这里只影响"远端挂了"的场景
    const preferred = [
      'Google UK English Male',
      'Microsoft Ryan',
      'Microsoft George',
      'Google UK English Female',
      'Microsoft Hazel',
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
      voices.find((item) => item.lang === 'en-GB') ||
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
    if (typeof window !== 'undefined' && 'speechSynthesis' in window) {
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
    if (typeof window !== 'undefined' && 'speechSynthesis' in window) {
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

    // 远端优先；连续失败 2 次后本句改用浏览器音色，保证"至少能出声"
    if (this.backend === 'remote' && this.remoteFailures < 2) {
      this.speakRemote(text, estimatedMs, finish)
      return
    }
    if (hasBrowserSynthesis()) {
      this.speakBrowser(text, estimatedMs, finish)
      return
    }
    // 静默模式：按估算时长推进队列，保证流水线不中断
    this.watchdog = setTimeout(finish, estimatedMs)
  }

  private speakBrowser(text: string, estimatedMs: number, finish: () => void): void {
    try {
      window.speechSynthesis.cancel()
      const utterance = new SpeechSynthesisUtterance(text)
      utterance.lang = this.browserVoice?.lang || 'en-GB'
      utterance.rate = this.rate
      utterance.pitch = 1
      if (this.browserVoice) utterance.voice = this.browserVoice
      utterance.onend = finish
      utterance.onerror = finish
      // 看门狗：某些无音色/标签页切后台时 onend 不触发，避免队列卡死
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

    // 网络 + 合成 + 起播，耗时会明显超过播放时长，看门狗给足冗余
    this.watchdog = setTimeout(done, estimatedMs * 1.8 + 8000)
    void this.playRemote(text, done)
  }

  /**
   * 远端播放的总入口：先拿 base64，再按平台分流。
   * - 浏览器：拼 data URI 交给 `<audio>`，零落盘、零 CORS
   * - 小程序：写本地临时文件，再交给 InnerAudioContext
   */
  /** 请求一段音频（base64）。预热与播放共用同一个入口，level 由调用方保证一致。 */
  private requestAudio(text: string, level: string): Promise<string> {
    const token = readToken()
    return new Promise<string>((resolve, reject) => {
      uni.request({
        url: `${API_BASE_URL}/speech/synthesize-english`,
        method: 'POST',
        header: token ? { Authorization: `Bearer ${token}` } : {},
        data: { text, level },
        timeout: 20000,
        success: (res) => {
          if (res.statusCode >= 200 && res.statusCode < 300) {
            const base64 = (res.data as { audio_base64?: string })?.audio_base64
            if (base64) resolve(base64)
            else reject(new Error('语音合成没有返回音频'))
            return
          }
          const detail = (res.data as { detail?: string })?.detail
          reject(new Error(detail || `语音合成失败（${res.statusCode}）`))
        },
        fail: (err) => reject(new Error(err?.errMsg || '语音合成请求失败')),
      })
    })
  }

  private async playRemote(text: string, done: () => void): Promise<void> {
    // 合成期间用户可能已经打断（generation 递增），此时不能再出声
    const gen = this.generation
    const aborted = () => this.disposed || gen !== this.generation
    try {
      const base64 = await this.requestAudio(text, this.level)
      if (aborted()) {
        done()
        return
      }

      if (hasHtmlAudio()) {
        await this.playWebAudio(base64, done, aborted)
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
        this.markRemoteFailure('当前环境无法播放语音，本次只显示文字。')
        done()
      })
      audio.src = filePath
      audio.play()
    } catch (error) {
      this.markRemoteFailure('语音播报未开启，AI 回复将以文字显示。')
      done()
    }
  }

  /** H5 播放：base64 → data URI → HTMLAudioElement */
  private playWebAudio(base64: string, done: () => void, aborted: () => boolean): Promise<void> {
    return new Promise<void>((resolve) => {
      if (aborted()) {
        resolve()
        done()
        return
      }
      const audio = new Audio(`data:audio/mpeg;base64,${base64}`)
      this.audioEl = audio
      let settled = false
      const settle = (failed: boolean, reason?: string) => {
        if (settled) return
        settled = true
        if (this.audioEl === audio) this.audioEl = null
        if (failed && reason) this.markRemoteFailure(reason)
        resolve()
        done()
      }
      audio.onended = () => settle(false)
      audio.onerror = () => settle(true, '语音播报未能播放，本次只显示文字。')
      audio.play().catch((error: Error) => {
        // 浏览器自动播放策略拦截：这不是后端的问题，不要计成远端失败，
        // 否则用户点一下页面就能好的事，会被误判成"后端挂了"再也不用好音色。
        if (error?.name === 'NotAllowedError') {
          settle(true, '浏览器拦截了自动播放，请先点一下页面再试。')
          return
        }
        settle(true, '语音播报未能播放，本次只显示文字。')
      })
    })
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

  /** 记录一次远端失败；连续 2 次后本句起改用浏览器音色，并只提示一次 */
  private markRemoteFailure(reason: string): void {
    this.remoteFailures += 1
    if (this.remoteFailures >= 2 && !this.unavailableNotified) {
      this.unavailableNotified = true
      if (!hasBrowserSynthesis()) this.backend = 'silent'
      this.handlers.onUnavailable?.(reason)
    }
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
    const el = this.audioEl
    this.audioEl = null
    if (el) {
      try {
        el.onended = null
        el.onerror = null
        el.pause()
        el.removeAttribute('src')
        el.load()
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
