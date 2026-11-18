/**
 * H5 语音采集 + 语音活动检测（VAD）
 *
 * 为什么不用浏览器自带的 SpeechRecognition：
 * 它依赖 Google 服务器，在中国大陆网络下不可用（本项目实测不可达），
 * 因此识别放在后端，这里只负责"采音 + 判断有没有人在说话"。
 *
 * VAD 的作用有三个：
 * 1. 决定什么时候把音频发给后端（AI 说话时不发，避免把自己的声音识别成用户）
 * 2. 判断用户说完了（静音 320ms）→ 立刻通知后端定稿，省掉识别引擎自身的静音等待
 * 3. 在 AI 说话时检测到人声 → 立即触发打断（barge-in）
 *
 * 输出格式：16kHz / 16bit / 单声道 PCM，按 20ms 一帧
 */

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
  minThreshold: 0.008,
  prerollFrames: 15, // 约 300ms，用于打断时补回首字
};

export class VoiceCapture {
  private stream: MediaStream | null = null;
  private context: AudioContext | null = null;
  private source: MediaStreamAudioSourceNode | null = null;
  private node: AudioWorkletNode | null = null;
  private config: CaptureConfig;
  private handlers: VoiceCaptureHandlers;

  private noiseFloor = 0.004;
  private calibrationFrames = 0;
  private calibrationSum = 0;
  private speechRun = 0;
  private silenceRun = 0;
  private speaking = false;
  private boost = 1;
  private preroll: ArrayBuffer[] = [];
  private running = false;
  private extracting = false;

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

  async start(): Promise<void> {
    if (this.running) return;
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
    const AudioContextCtor: typeof AudioContext =
      (window as unknown as { AudioContext: typeof AudioContext }).AudioContext;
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
    const frameSize = Math.round((this.context.sampleRate * this.config.frameMs) / 1000);
    this.node = new AudioWorkletNode(this.context, 'yanlian-capture', {
      numberOfInputs: 1,
      numberOfOutputs: 0,
      processorOptions: { frameSize },
    });
    this.node.port.onmessage = (event: MessageEvent) => {
      this.handleFrame(event.data as VoiceFrame);
    };
    this.source.connect(this.node);
    this.running = true;
  }

  /** 取出打断瞬间之前的若干帧，保证用户抢话的第一个字不被吞掉 */
  takePreroll(): ArrayBuffer[] {
    const frames = this.preroll.slice();
    this.preroll = [];
    return frames;
  }

  stop(): void {
    this.running = false;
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
    // 前 500ms 视为环境噪声标定
    if (this.calibrationFrames < 25) {
      this.calibrationSum += rms;
      this.calibrationFrames += 1;
      this.noiseFloor = Math.max(0.002, this.calibrationSum / this.calibrationFrames);
    }

    const threshold = Math.max(this.config.minThreshold, this.noiseFloor * 3) * this.boost;
    const loud = rms >= threshold;

    const level = Math.min(1, rms / Math.max(threshold * 2.2, 0.02));
    this.handlers.onLevel?.(level);

    // 每帧都交给上层：由页面决定此刻是否要上传（AI 说话期间会丢弃，避免自听）
    this.handlers.onFrame(frame);

    if (!this.speaking) {
      // 维护预录音环形缓冲
      this.preroll.push(frame.pcm);
      if (this.preroll.length > this.config.prerollFrames) {
        this.preroll.shift();
      }
      this.speechRun = loud ? this.speechRun + 1 : 0;
      if (this.speechRun >= 3) {
        this.speaking = true;
        this.silenceRun = 0;
        this.handlers.onSpeechStart?.();
      }
      return;
    }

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
