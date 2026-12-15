/**
 * H5 语音采集 + 语音活动检测（VAD）
 *
 * 为什么不用浏览器自带的 SpeechRecognition：
 * 它依赖 Google 服务器，在中国大陆网络下不可用（本项目实测不可达），
 * 因此识别放在后端，这里只负责"采音 + 判断有没有人在说话"。
 *
 * VAD 的作用有三个：
 * 1. 只有确认「人在说话」时才把音频发给后端；静音/环境噪声只进预录缓冲，不送给识别引擎
 * 2. 判断用户说完了（静音 320ms）→ 立刻通知后端定稿，省掉识别引擎自身的静音等待
 * 3. AI 回答/播报期间可整体挂起（setSuspended），避免手机扬声器里的 AI 声音被当成用户开口
 *
 * 输出格式：16kHz / 16bit / 单声道 PCM，按 20ms 一帧
 */

import { isMiniProgram } from './platform'
import { ensurePrivacyAuthorized } from './privacy'

const WORKLET_CODE = `
class YanlianCapture extends AudioWorkletProcessor {
  constructor(options) {
    super();
    const opts = (options && options.processorOptions) || {};
    this.frameSize = opts.frameSize || 320;
    this.buffer = new Float32Array(this.frameSize);
    this.count = 0;
  }
  process(inputs) {
    const input = inputs[0];
    if (!input || !input[0]) return true;
    const channel = input[0];
    for (let i = 0; i < channel.length; i += 1) {
      this.buffer[this.count] = channel[i];
      this.count += 1;
      if (this.count === this.frameSize) {
        const pcm = new Int16Array(this.frameSize);
        let sum = 0;
        for (let j = 0; j < this.frameSize; j += 1) {
          const s = Math.max(-1, Math.min(1, this.buffer[j]));
          pcm[j] = s < 0 ? s * 0x8000 : s * 0x7fff;
          sum += s * s;
        }
        this.port.postMessage(
          { pcm: pcm.buffer, rms: Math.sqrt(sum / this.frameSize) },
          [pcm.buffer]
        );
        this.count = 0;
      }
    }
    return true;
  }
}
registerProcessor('yanlian-capture', YanlianCapture);
`;

export type VoiceFrame = { pcm: ArrayBuffer; rms: number };

export type VoiceCaptureHandlers = {
  onFrame: (frame: VoiceFrame) => void;
  onLevel?: (level: number) => void;
  onSpeechStart?: () => void;
  onSpeechEnd?: () => void;
  onError?: (message: string) => void;
};

type CaptureConfig = {
  frameMs: number;
  silenceMs: number;
  minThreshold: number;
  prerollFrames: number;
};

const DEFAULTS: CaptureConfig = {
  frameMs: 20,
  silenceMs: 320,
  minThreshold: 0.015,
  prerollFrames: 15, // 约 300ms，用于打断时补回首字
};

/** 微信小程序原生录音管理器的最小接口（uni 的类型定义里没有 onFrameRecorded） */
type MiniRecorderManager = {
  start: (options: Record<string, unknown>) => void;
  stop: () => void;
  onStart: (cb: () => void) => void;
  onStop: (cb: (res: { tempFilePath?: string; duration?: number }) => void) => void;
  onError: (cb: (err: { errMsg?: string }) => void) => void;
  onFrameRecorded: (cb: (res: { frameBuffer: ArrayBuffer; isLastFrame: boolean }) => void) => void;
};

export class VoiceCapture {
  private stream: MediaStream | null = null;
  private context: AudioContext | null = null;
  private source: MediaStreamAudioSourceNode | null = null;
  private node: AudioWorkletNode | null = null;
  /** 静音输出让 Web Audio 持续驱动 Worklet，同时避免麦克风回放到扬声器。 */
  private sink: GainNode | null = null;
  private config: CaptureConfig;
  private handlers: VoiceCaptureHandlers;

  private noiseFloor = 0.004;
  private calibrationFrames = 0;
  private calibrationSum = 0;
  private speechRun = 0;
  private silenceRun = 0;
  private speaking = false;
  private boost = 1;
  /** AI 说话/回答期间暂停人声检测：既不上传音频，也不把扬声器声音判成用户开口 */
  private suspended = false;
  private preroll: ArrayBuffer[] = [];
  private running = false;
  private extracting = false;
  /** 小程序侧状态 */
  private recorder: MiniRecorderManager | null = null;
  private miniBackend = false;
  /** 小程序回调给的是 1KB 左右的整块 PCM，需要自己切成 20ms 帧再进 VAD */
  private leftover = new Uint8Array(0);

  constructor(handlers: VoiceCaptureHandlers, config: Partial<CaptureConfig> = {}) {
    this.handlers = handlers;
    this.config = { ...DEFAULTS, ...config };
  }

  get isSpeaking(): boolean {
    return this.speaking;
  }

  get isRunning(): boolean {
    return this.running;
  }

  /** AI 说话期间提高人声判定门槛，降低被自己扬声器回声误触发的概率 */
  setBoost(multiplier: number): void {
    this.boost = Math.max(1, multiplier);
  }

  /**
   * 挂起/恢复人声检测。
   * AI 正在回答或播报时挂起：清空进行中的语音状态，避免把手机扬声器回声当成用户抢话。
   */
  setSuspended(value: boolean): void {
    if (this.suspended === value) return;
    this.suspended = value;
    if (value) {
      this.speaking = false;
      this.speechRun = 0;
      this.silenceRun = 0;
      this.preroll = [];
    }
  }

  async start(): Promise<void> {
    if (this.running) return;
    if (isMiniProgram()) {
      // 微信要求录音前先取得隐私授权，否则 start() 会静默失败
      await ensurePrivacyAuthorized();
      return this.startMiniProgram();
    }
    this.miniBackend = false;
    if (!navigator.mediaDevices?.getUserMedia) {
      throw new Error('当前浏览器不支持麦克风采集，请更换 Chrome 或 Edge。');
    }
    this.stream = await navigator.mediaDevices.getUserMedia({
      audio: {
        echoCancellation: true,
        noiseSuppression: true,
        autoGainControl: true,
        channelCount: 1,
      },
    });

    // 尽量让浏览器直接以 16k 采样，避免额外重采样带来的音质与对齐问题
    const AudioContextCtor =
      (window as unknown as { AudioContext?: typeof AudioContext; webkitAudioContext?: typeof AudioContext }).AudioContext ||
      (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
    if (!AudioContextCtor) {
      throw new Error('当前浏览器不支持音频采集，请使用 Chrome 或 Edge。');
    }
    this.context = new AudioContextCtor({ sampleRate: 16000 });
    if (this.context.state === 'suspended') {
      await this.context.resume();
    }

    const blobUrl = URL.createObjectURL(new Blob([WORKLET_CODE], { type: 'application/javascript' }));
    try {
      await this.context.audioWorklet.addModule(blobUrl);
    } finally {
      URL.revokeObjectURL(blobUrl);
    }

    this.source = this.context.createMediaStreamSource(this.stream);
    this.sink = this.context.createGain();
    this.sink.gain.value = 0;
    this.sink.connect(this.context.destination);
    const frameSize = Math.round((this.context.sampleRate * this.config.frameMs) / 1000);
    this.node = new AudioWorkletNode(this.context, 'yanlian-capture', {
      numberOfInputs: 1,
      numberOfOutputs: 1,
      processorOptions: { frameSize },
    });
    this.node.port.onmessage = (event: MessageEvent) => {
      this.handleFrame(event.data as VoiceFrame);
    };
    this.source.connect(this.node);
    this.node.connect(this.sink);
    this.running = true;
  }

  /**
   * 小程序采集：wx.getRecorderManager + format:'PCM'。
   *
   * 微信的 PCM 输出正好是 16kHz / 16bit / 单声道，和后端识别引擎要的格式一致，
   * 所以不用转码，只要把 ~1KB 的整块回调切成 20ms 小帧再喂给同一套 VAD 即可。
   */
  private startMiniProgram(): Promise<void> {
    this.miniBackend = true;
    this.leftover = new Uint8Array(0);
    return new Promise<void>((resolve, reject) => {
      let settled = false;
      let timer: ReturnType<typeof setTimeout> | null = null;
      const settle = (fn: () => void) => {
        if (settled) return;
        settled = true;
        if (timer) clearTimeout(timer);
        fn();
      };

      let manager: MiniRecorderManager;
      try {
        manager = (uni as unknown as { getRecorderManager: () => MiniRecorderManager }).getRecorderManager();
      } catch {
        reject(new Error('当前环境不支持录音'));
        return;
      }
      this.recorder = manager;

      manager.onFrameRecorded((res) => {
        if (!this.running || !res?.frameBuffer) return;
        this.consumeMiniBuffer(res.frameBuffer);
      });

      manager.onError((err) => {
        const message = err?.errMsg || '';
        this.running = false;
        this.recorder = null;
        const denied = /auth|permission|deny|denied/i.test(message);
        const error = new Error(
          denied
            ? '需要麦克风权限：请点右上角「···」→ 设置 → 允许录音，然后重试'
            : message || '录音启动失败，请重试',
        );
        this.handlers.onError?.(error.message);
        settle(() => reject(error));
      });

      manager.onStart(() => {
        this.running = true;
        settle(() => resolve());
      });

      try {
        manager.start({
          duration: 600000,
          sampleRate: 16000,
          numberOfChannels: 1,
          encodeBitRate: 48000,
          format: 'PCM',
          // 单位 KB。微信的 PCM 单帧下限约 1024 个采样点（16k/16bit 正好 2KB ≈ 64ms），
          // 取 2 是在不触底的前提下把"打断"的感知延迟压到最小。
          frameSize: 2,
        });
      } catch (error) {
        settle(() => reject(new Error((error as Error)?.message || '录音启动失败')));
        return;
      }

      timer = setTimeout(() => {
        if (this.running) return;
        const error = new Error('录音启动超时，请检查麦克风权限后重试');
        this.handlers.onError?.(error.message);
        settle(() => reject(error));
      }, 5000);
    });
  }

  /** 把小程序整块 PCM 按 20ms 切成小帧，逐帧过 VAD */
  private consumeMiniBuffer(buffer: ArrayBuffer): void {
    const bytesPerFrame = Math.round((16000 * 2 * this.config.frameMs) / 1000); // 640 字节
    const incoming = new Uint8Array(buffer);
    let merged: Uint8Array;
    if (this.leftover.length) {
      merged = new Uint8Array(this.leftover.length + incoming.length);
      merged.set(this.leftover, 0);
      merged.set(incoming, this.leftover.length);
    } else {
      merged = incoming;
    }

    let offset = 0;
    while (merged.length - offset >= bytesPerFrame) {
      const slice = merged.subarray(offset, offset + bytesPerFrame);
      offset += bytesPerFrame;
      // 必须复制：subarray 与原 buffer 共享内存，异步发送时会串数据
      const framePcm = slice.slice().buffer;
      this.handleFrame({ pcm: framePcm, rms: rmsOfPcm(framePcm) });
    }
    this.leftover = offset >= merged.length ? new Uint8Array(0) : merged.slice(offset);
  }

  /** 取出打断瞬间之前的若干帧，保证用户抢话的第一个字不被吞掉 */
  takePreroll(): ArrayBuffer[] {
    const frames = this.preroll.slice();
    this.preroll = [];
    return frames;
  }

  stop(): void {
    this.running = false;
    if (this.miniBackend) {
      const manager = this.recorder;
      this.recorder = null;
      this.leftover = new Uint8Array(0);
      try {
        manager?.stop();
      } catch {
        /* 已经停了 */
      }
      this.speaking = false;
      this.preroll = [];
      return;
    }
    if (this.node) {
      this.node.port.onmessage = null;
      try {
        this.node.disconnect();
      } catch {
        /* ignore */
      }
      this.node = null;
    }
    if (this.source) {
      try {
        this.source.disconnect();
      } catch {
        /* ignore */
      }
      this.source = null;
    }
    if (this.sink) {
      try {
        this.sink.disconnect();
      } catch {
        /* ignore */
      }
      this.sink = null;
    }
    if (this.context) {
      void this.context.close();
      this.context = null;
    }
    if (this.stream) {
      this.stream.getTracks().forEach((track) => track.stop());
      this.stream = null;
    }
    this.speaking = false;
    this.preroll = [];
  }

  private handleFrame(frame: VoiceFrame): void {
    const rms = frame.rms;
    if (this.suspended) {
      // AI 占线期间只回传电平给界面，不做 VAD、不产生任何待上传音频
      this.handlers.onLevel?.(0);
      return;
    }
    // 前 500ms 视为环境噪声标定（限制上限，避免用户先说话把门槛拉得太高）
    if (this.calibrationFrames < 25) {
      this.calibrationSum += rms;
      this.calibrationFrames += 1;
      const avg = this.calibrationSum / this.calibrationFrames;
      this.noiseFloor = Math.min(0.03, Math.max(0.002, avg));
    }

    const threshold = Math.max(this.config.minThreshold, this.noiseFloor * 2.5) * this.boost;
    const loud = rms >= threshold;

    const level = Math.min(1, rms / Math.max(threshold * 2.2, 0.02));
    this.handlers.onLevel?.(level);

    // 浏览器可能忽略 AudioContext 的 16k 请求，发送前统一重采样。
    const sampleRate = this.context?.sampleRate ?? 16000;
    const normalized = sampleRate === 16000
      ? frame
      : { ...frame, pcm: resampleTo16k(frame.pcm, sampleRate) };

    // 只有确认「正在说话」才把音频交给上层上传；静音/环境噪声只进预录缓冲，
    // 不送给后端 Vosk，避免空房间噪声被识别成几个词后自动触发 AI 回复。
    if (!this.speaking) {
      this.speechRun = loud ? this.speechRun + 1 : 0;
      // 连续 4 帧（80ms）超过门槛才算开口，过滤手机轻微碰撞/瞬时杂音
      if (this.speechRun >= 4) {
        this.speaking = true;
        this.silenceRun = 0;
        this.handlers.onSpeechStart?.();
        this.handlers.onFrame(normalized);
        return;
      }
      this.preroll.push(normalized.pcm);
      if (this.preroll.length > this.config.prerollFrames) {
        this.preroll.shift();
      }
      return;
    }

    this.handlers.onFrame(normalized);
    this.silenceRun = loud ? 0 : this.silenceRun + 1;
    const silenceFrames = Math.round(this.config.silenceMs / this.config.frameMs);
    if (this.silenceRun >= silenceFrames) {
      this.speaking = false;
      this.speechRun = 0;
      this.silenceRun = 0;
      this.handlers.onSpeechEnd?.();
    }
  }
}

/** 从一帧 16bit PCM 计算 RMS（0-1），口径与 AudioWorklet 侧一致 */
export function rmsOfPcm(pcm: ArrayBuffer): number {
  const samples = new Int16Array(pcm);
  if (!samples.length) return 0;
  // 采样步进：20ms 帧只有 320 个点，全量算也很快；大块时才抽样
  const step = samples.length > 4000 ? 4 : 1;
  let sum = 0;
  let count = 0;
  for (let i = 0; i < samples.length; i += step) {
    const value = samples[i] / 32768;
    sum += value * value;
    count += 1;
  }
  return Math.sqrt(sum / Math.max(1, count));
}

/** 把任意采样率的 PCM 帧线性重采样到 16k（仅在浏览器未按 16k 输出时使用） */
export function resampleTo16k(pcm: ArrayBuffer, fromRate: number): ArrayBuffer {
  if (fromRate === 16000) return pcm;
  const source = new Int16Array(pcm);
  const ratio = fromRate / 16000;
  const length = Math.floor(source.length / ratio);
  const target = new Int16Array(length);
  for (let i = 0; i < length; i += 1) {
    const position = i * ratio;
    const index = Math.floor(position);
    const fraction = position - index;
    const a = source[index] ?? 0;
    const b = source[index + 1] ?? a;
    target[i] = Math.round(a + (b - a) * fraction);
  }
  return target.buffer;
}
