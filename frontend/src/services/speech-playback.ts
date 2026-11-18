/**
 * 语音播报队列。
 *
 * 设计目标：
 * 1. 逐句入队、逐句朗读 —— 服务端说到第一句就开始播，不必等整段生成完
 * 2. 可被瞬间打断 —— interrupt() 立刻静音并清空队列，延迟在 10ms 量级
 * 3. 不依赖外网 —— 走浏览器本地语音合成（Windows 上是 SAPI 的 en-US 音色），
 *    比云端 TTS 少了 1 秒以上的网络往返，这是"通话感"的关键
 * 4. 无可用音色时自动降级为"按字数估算时长"的静默模式，保证队列不会卡死
 */

export type SpeechHandlers = {
  onSpeakingChange?: (speaking: boolean) => void;
  onSentenceStart?: (text: string, index: number) => void;
};

export class SpeechPlayer {
  private queue: string[] = [];
  private active = false;
  private generation = 0;
  private voice: SpeechSynthesisVoice | null = null;
  private handlers: SpeechHandlers;
  private rate = 0.95;
  private watchdog: ReturnType<typeof setTimeout> | null = null;
  private spokenCount = 0;

  constructor(handlers: SpeechHandlers = {}) {
    this.handlers = handlers;
    this.pickVoice();
    if (typeof window !== 'undefined' && 'speechSynthesis' in window) {
      window.speechSynthesis.onvoiceschanged = () => this.pickVoice();
    }
  }

  get speaking(): boolean {
    return this.active || this.queue.length > 0;
  }

  get hasLocalVoice(): boolean {
    return !!this.voice;
  }

  setRate(rate: number): void {
    this.rate = Math.min(1.4, Math.max(0.6, rate));
  }

  private pickVoice(): void {
    if (typeof window === 'undefined' || !('speechSynthesis' in window)) return;
    const voices = window.speechSynthesis.getVoices() || [];
    if (!voices.length) return;
    const preferred = [
      'Microsoft Zira',
      'Microsoft Aria',
      'Microsoft Jenny',
      'Google US English',
      'Samantha',
    ];
    for (const name of preferred) {
      const hit = voices.find((item) => item.name.includes(name));
      if (hit) {
        this.voice = hit;
        return;
      }
    }
    this.voice =
      voices.find((item) => item.lang === 'en-US') ||
      voices.find((item) => item.lang?.startsWith('en')) ||
      null;
  }

  /** 入队一句，立即尝试开始朗读 */
  enqueue(text: string): void {
    const sentence = (text || '').trim();
    if (!sentence) return;
    this.queue.push(sentence);
    this.pump();
  }

  /** 打断：立刻停止播放并丢弃尚未朗读的内容 */
  interrupt(): void {
    this.generation += 1;
    this.queue = [];
    this.clearWatchdog();
    if (typeof window !== 'undefined' && 'speechSynthesis' in window) {
      try {
        window.speechSynthesis.cancel();
      } catch {
        /* ignore */
      }
    }
    const wasActive = this.active;
    this.active = false;
    if (wasActive) this.handlers.onSpeakingChange?.(false);
  }

  dispose(): void {
    this.interrupt();
    if (typeof window !== 'undefined' && 'speechSynthesis' in window) {
      window.speechSynthesis.onvoiceschanged = null;
    }
  }

  private pump(): void {
    if (this.active) return;
    const next = this.queue.shift();
    if (next === undefined) {
      if (this.active) return;
      return;
    }
    this.active = true;
    this.handlers.onSpeakingChange?.(true);
    const index = this.spokenCount;
    this.spokenCount += 1;
    this.handlers.onSentenceStart?.(next, index);
    this.speak(next, this.generation);
  }

  private speak(text: string, token: number): void {
    const estimatedMs = Math.max(700, (text.split(/\s+/).length / 2.6) * 1000);

    const finish = () => {
      if (token !== this.generation) return;
      this.clearWatchdog();
      this.active = false;
      if (this.queue.length) {
        this.pump();
      } else {
        this.handlers.onSpeakingChange?.(false);
      }
    };

    const supported =
      typeof window !== 'undefined' &&
      'speechSynthesis' in window &&
      typeof SpeechSynthesisUtterance !== 'undefined';

    if (!supported) {
      // 静默模式：按估算时长推进队列，保证流水线不中断
      this.watchdog = setTimeout(finish, estimatedMs);
      return;
    }

    try {
      window.speechSynthesis.cancel();
      const utterance = new SpeechSynthesisUtterance(text);
      utterance.lang = 'en-US';
      utterance.rate = this.rate;
      utterance.pitch = 1;
      if (this.voice) utterance.voice = this.voice;
      utterance.onend = finish;
      utterance.onerror = finish;
      // 看门狗：某些环境（无音色/标签页切后台）onend 不触发，避免队列卡死
      this.watchdog = setTimeout(finish, estimatedMs * 1.8 + 1500);
      window.speechSynthesis.speak(utterance);
    } catch {
      this.watchdog = setTimeout(finish, 300);
    }
  }

  private clearWatchdog(): void {
    if (this.watchdog) {
      clearTimeout(this.watchdog);
      this.watchdog = null;
    }
  }
}
