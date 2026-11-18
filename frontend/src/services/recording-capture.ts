/**
 * 训练录音采集：16kHz 单声道 PCM，按固定节奏切片回调。
 *
 * 为什么不用 uni.getRecorderManager：H5 下它只能录成 mp3/webm，
 * 而本地识别引擎要的是裸 PCM；且我们需要"边录边传"来把识别耗时
 * 摊到说话过程中，避免说完还要等几十秒。
 */
import { resampleTo16k } from './voice-capture'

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

  constructor(handlers: RecordingHandlers = {}) {
    this.handlers = handlers
  }

  get duration(): number {
    return this.totalSamples / 16000
  }

  async start(): Promise<void> {
    if (this.running) return
    if (typeof navigator === 'undefined' || !navigator.mediaDevices?.getUserMedia) {
      throw new Error('当前环境不支持麦克风采集，请使用 Chrome / Edge 浏览器')
    }
    this.stream = await navigator.mediaDevices.getUserMedia({
      audio: {
        channelCount: 1,
        echoCancellation: true,
        noiseSuppression: true,
        autoGainControl: true,
      },
    })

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
      floatData = new Float32Array(resampleTo16k(frame.pcm, rate))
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

  async stop(): Promise<void> {
    if (!this.running) return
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

export function floatTo16BitPCM(input: Float32Array): ArrayBuffer {
  const buffer = new ArrayBuffer(input.length * 2)
  const view = new DataView(buffer)
  for (let i = 0; i < input.length; i += 1) {
    const sample = Math.max(-1, Math.min(1, input[i]))
    view.setInt16(i * 2, sample < 0 ? sample * 0x8000 : sample * 0x7fff, true)
  }
  return buffer
}

export function arrayBufferToBase64(buffer: ArrayBuffer): string {
  const bytes = new Uint8Array(buffer)
  let binary = ''
  const step = 0x8000
  for (let i = 0; i < bytes.length; i += step) {
    binary += String.fromCharCode.apply(null, Array.from(bytes.subarray(i, i + step)) as unknown as number[])
  }
  return btoa(binary)
}
