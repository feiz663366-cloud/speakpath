/**
 * 训练录音采集：统一输出 16kHz / 16bit / 单声道裸 PCM，按约 1 秒切片回调。
 *
 * 两端差异很大，所以在类内部做平台分流：
 * - H5：AudioWorklet 直采 Float32，再转 16bit PCM（浏览器没有别的低延迟办法）
 * - 小程序：wx.getRecorderManager 的 format:'PCM' + onFrameRecorded 直接给裸 PCM，
 *   采样率 16k、单声道，正好是后端 Vosk 要的格式，不需要任何转码。
 *
 * 这样上层（practice-train / practice-free）完全不用关心平台。
 */

import { isMiniProgram } from './platform'
import { ensurePrivacyAuthorized } from './privacy'

const WORKLET_CODE = `
class RecProcessor extends AudioWorkletProcessor {
  process(inputs) {
    const channel = inputs[0] && inputs[0][0]
    if (!channel || channel.length === 0) return true
    const copy = new Float32Array(channel.length)
    copy.set(channel)
    let sum = 0
    for (let i = 0; i < channel.length; i += 1) sum += channel[i] * channel[i]
    this.port.postMessage({ pcm: copy.buffer, rms: Math.sqrt(sum / channel.length) }, [copy.buffer])
    return true
  }
}
registerProcessor('yanlian-rec', RecProcessor)
`

/** 微信小程序原生录音管理器的宽类型（uni 的类型定义里没有 onFrameRecorded） */
type MiniRecorderManager = {
  start: (options: Record<string, unknown>) => void
  stop: () => void
  pause?: () => void
  resume?: () => void
  onStart: (cb: () => void) => void
  onStop: (cb: (res: { tempFilePath?: string; duration?: number }) => void) => void
  onError: (cb: (err: { errMsg?: string }) => void) => void
  onFrameRecorded: (cb: (res: { frameBuffer: ArrayBuffer; isLastFrame: boolean }) => void) => void
}

/** 小程序里 PCM 是固定的 16000 采样 × 2 字节/采样 */
const MP_BYTES_PER_SECOND = 16000 * 2

/** 从一帧 16bit PCM 里估算音量（抽样，避免整帧遍历） */
function pcmLevel(buffer: ArrayBuffer): number {
  try {
    const samples = new Int16Array(buffer)
    if (!samples.length) return 0
    const step = samples.length > 4000 ? 4 : 1
    let sum = 0
    let count = 0
    for (let i = 0; i < samples.length; i += step) {
      const value = samples[i] / 32768
      sum += value * value
      count += 1
    }
    const rms = Math.sqrt(sum / Math.max(1, count))
    // 与 H5 侧保持同一量纲，0.12 大致对应正常说话音量
    return Math.min(1, rms / 0.12)
  } catch {
    return 0
  }
}

export type RecordingHandlers = {
  /** 每积累约 1 秒音频回调一次 */
  onChunk?: (pcm: ArrayBuffer, seconds: number) => void
  /** 实时音量 0-1，用于波形动画 */
  onLevel?: (level: number) => void
  onError?: (message: string) => void
}

export class RecordingCapture {
  private stream: MediaStream | null = null
  private context: AudioContext | null = null
  private source: MediaStreamAudioSourceNode | null = null
  private node: AudioWorkletNode | null = null
  private handlers: RecordingHandlers
  private pending: Float32Array[] = []
  private pendingSamples = 0
  private totalSamples = 0
  private running = false
  private workletUrl: string | null = null
  /** 小程序侧状态 */
  private recorder: MiniRecorderManager | null = null
  private mpBytes = 0
  private backend: 'worklet' | 'mini' = 'worklet'

  constructor(handlers: RecordingHandlers = {}) {
    this.handlers = handlers
  }

  get duration(): number {
    if (this.backend === 'mini') return this.mpBytes / MP_BYTES_PER_SECOND
    return this.totalSamples / 16000
  }

  async start(): Promise<void> {
    if (this.running) return
    if (isMiniProgram()) {
      // 微信要求录音前先取得隐私授权，否则 start() 会静默失败
      await ensurePrivacyAuthorized()
      return this.startMiniProgram()
    }

    this.backend = 'worklet'
    if (typeof navigator === 'undefined' || !navigator.mediaDevices?.getUserMedia) {
      throw new Error('当前环境不支持麦克风采集，请使用 Chrome / Edge 浏览器')
    }
    try {
      this.stream = await navigator.mediaDevices.getUserMedia({
        audio: {
          channelCount: 1,
          echoCancellation: true,
          noiseSuppression: true,
          autoGainControl: true,
        },
      })
    } catch (error) {
      const name = (error as Error)?.name || ''
      if (name === 'NotAllowedError' || name === 'SecurityError') {
        throw new Error('麦克风权限被拒绝：请点地址栏左侧的图标，把麦克风改为「允许」后重试')
      }
      if (name === 'NotFoundError' || name === 'DevicesNotFoundError') {
        throw new Error('没有检测到麦克风，请确认设备已连接后重试')
      }
      throw new Error(`麦克风启动失败：${(error as Error)?.message || name || '未知原因'}`)
    }

    const Ctx = window.AudioContext || (window as any).webkitAudioContext
    this.context = new Ctx({ sampleRate: 16000 })
    if (this.context.state === 'suspended') await this.context.resume()

    const blob = new Blob([WORKLET_CODE], { type: 'application/javascript' })
    this.workletUrl = URL.createObjectURL(blob)
    await this.context.audioWorklet.addModule(this.workletUrl)

    this.source = this.context.createMediaStreamSource(this.stream)
    this.node = new AudioWorkletNode(this.context, 'yanlian-rec', {
      numberOfInputs: 1,
      numberOfOutputs: 1,
      channelCount: 1,
    })
    this.node.port.onmessage = (event: MessageEvent) => this.handleFrame(event.data as { pcm: ArrayBuffer; rms: number })
    this.source.connect(this.node)
    // 不连接到 destination，避免自己的声音被放出来产生回声
    this.running = true
  }

  private handleFrame(frame: { pcm: ArrayBuffer; rms: number }): void {
    if (!this.running) return
    const level = Math.min(1, frame.rms / 0.12)
    this.handlers.onLevel?.(level)

    let floatData = new Float32Array(frame.pcm)
    const rate = this.context?.sampleRate ?? 16000
    if (Math.round(rate) !== 16000) {
      floatData = resampleFloatTo16k(floatData, rate)
    }
    this.pending.push(floatData)
    this.pendingSamples += floatData.length
    this.totalSamples += floatData.length

    // 约 1 秒切一块上传，兼顾请求频率与识别进度
    if (this.pendingSamples >= 16000) this.flush()
  }

  private flush(): void {
    if (this.pendingSamples === 0) return
    const merged = new Float32Array(this.pendingSamples)
    let offset = 0
    for (const item of this.pending) {
      merged.set(item, offset)
      offset += item.length
    }
    this.pending = []
    this.pendingSamples = 0

    const pcm = floatTo16BitPCM(merged)
    this.handlers.onChunk?.(pcm, this.totalSamples / 16000)
  }

  /* ------------------------------------------------------------ 小程序采集 */
  private startMiniProgram(): Promise<void> {
    this.backend = 'mini'
    this.mpBytes = 0
    return new Promise<void>((resolve, reject) => {
      let settled = false
      const settle = (fn: () => void) => {
        if (settled) return
        settled = true
        if (timer) clearTimeout(timer)
        fn()
      }
      let timer: ReturnType<typeof setTimeout> | null = null

      let manager: MiniRecorderManager
      try {
        manager = (uni as unknown as { getRecorderManager: () => MiniRecorderManager }).getRecorderManager()
      } catch {
        reject(new Error('当前环境不支持录音'))
        return
      }
      this.recorder = manager

      // format:'PCM' 时 frameBuffer 就是裸 PCM（无 wav 头），可直接送后端识别
      manager.onFrameRecorded((res) => {
        if (!this.running || !res?.frameBuffer) return
        const buffer = res.frameBuffer
        if (!buffer.byteLength) return
        this.mpBytes += buffer.byteLength
        this.handlers.onLevel?.(pcmLevel(buffer))
        this.handlers.onChunk?.(buffer, this.mpBytes / MP_BYTES_PER_SECOND)
      })

      manager.onError((err) => {
        const message = err?.errMsg || ''
        this.running = false
        this.recorder = null
        const denied = /auth|permission|deny|denied/i.test(message)
        const error = new Error(
          denied
            ? '需要麦克风权限：请点右上角「···」→ 设置 → 允许录音，然后重试'
            : message || '录音启动失败，请重试',
        )
        this.handlers.onError?.(error.message)
        settle(() => reject(error))
      })

      manager.onStart(() => {
        this.running = true
        settle(() => resolve())
      })

      try {
        manager.start({
          duration: 600000, // 微信上限 10 分钟，实际由页面按训练时长提前停止
          sampleRate: 16000,
          numberOfChannels: 1,
          encodeBitRate: 48000,
          format: 'PCM',
          // 单位 KB。30KB ≈ 0.96 秒，与 H5 侧切片节奏保持一致
          frameSize: 30,
        })
      } catch (error) {
        settle(() => reject(new Error((error as Error)?.message || '录音启动失败')))
        return
      }

      // 兜底：个别机型既不触发 onStart 也不触发 onError，别让页面一直转圈
      timer = setTimeout(() => {
        if (this.running) return
        const error = new Error('录音启动超时，请检查麦克风权限后重试')
        this.handlers.onError?.(error.message)
        settle(() => reject(error))
      }, 5000)
    })
  }

  private stopMiniProgram(): Promise<void> {
    const manager = this.recorder
    this.recorder = null
    if (!manager) {
      this.running = false
      return Promise.resolve()
    }
    return new Promise<void>((resolve) => {
      let settled = false
      const finish = () => {
        if (settled) return
        settled = true
        this.running = false
        resolve()
      }
      // 先挂 onStop 再停，保证最后一帧音频不会丢
      manager.onStop(() => finish())
      try {
        manager.stop()
      } catch {
        finish()
      }
      // 兜底：某些机型 onStop 不回调
      setTimeout(finish, 2500)
    })
  }

  async stop(): Promise<void> {
    if (!this.running) return
    if (this.backend === 'mini') {
      await this.stopMiniProgram()
      return
    }
    this.running = false
    this.flush()
    try {
      this.node?.port.close()
      this.source?.disconnect()
      this.node?.disconnect()
      this.stream?.getTracks().forEach((track) => track.stop())
      await this.context?.close()
    } catch {
      /* 关闭失败不影响已经采集的数据 */
    }
    if (this.workletUrl) {
      URL.revokeObjectURL(this.workletUrl)
      this.workletUrl = null
    }
    this.context = null
    this.node = null
    this.source = null
    this.stream = null
  }
}

function resampleFloatTo16k(input: Float32Array, fromRate: number): Float32Array {
  if (fromRate === 16000) return input
  const ratio = fromRate / 16000
  const output = new Float32Array(Math.floor(input.length / ratio))
  for (let i = 0; i < output.length; i += 1) {
    const position = i * ratio
    const index = Math.floor(position)
    const fraction = position - index
    const a = input[index] ?? 0
    const b = input[index + 1] ?? a
    output[i] = a + (b - a) * fraction
  }
  return output
}

export function floatTo16BitPCM(input: Float32Array): ArrayBuffer {
  const buffer = new ArrayBuffer(input.length * 2)
  const view = new DataView(buffer)
  for (let i = 0; i < input.length; i += 1) {
    const sample = Math.max(-1, Math.min(1, input[i]))
    view.setInt16(i * 2, sample < 0 ? sample * 0x8000 : sample * 0x7fff, true)
  }
  return buffer
}

/** 兼容旧引用：编码实现已抽到 services/base64.ts，两端共用一份 */
export { arrayBufferToBase64 } from './base64'
