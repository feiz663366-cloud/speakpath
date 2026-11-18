/**
 * 实时通话客户端：一条 WebSocket 承载整通电话。
 *
 * 只做协议收发与断线处理，不含任何业务状态，方便单独测试。
 */
import { API_BASE_URL } from './api';

export type AsrStatus = {
  provider: string;
  model_ready: boolean;
  model_dir?: string;
  load_error?: string | null;
};

export type LiveEvent =
  | { type: 'ready'; asr: AsrStatus; sample_rate: number; level?: string; mode?: string; topic?: string }
  | { type: 'asr'; partial?: string; final?: string }
  | { type: 'reply_start'; turn: number }
  | { type: 'reply_delta'; text: string }
  | { type: 'reply_sentence'; text: string }
  | { type: 'reply_done'; text: string; interrupted: boolean }
  | { type: 'enrich'; translation?: string; correction?: string; phrases?: string[] }
  | { type: 'error'; message: string; fatal?: string };

export type LiveHandlers = {
  onEvent: (event: LiveEvent) => void;
  onClose?: (code: number, reason: string) => void;
  onOpen?: () => void;
};

function liveUrl(): string {
  const base = API_BASE_URL.replace(/\/$/, '');
  if (base.startsWith('https://')) return `wss://${base.slice(8)}/english/live`;
  if (base.startsWith('http://')) return `ws://${base.slice(7)}/english/live`;
  return `${base}/english/live`;
}

function toBase64(buffer: ArrayBuffer): string {
  const bytes = new Uint8Array(buffer);
  let binary = '';
  const chunkSize = 0x8000;
  for (let offset = 0; offset < bytes.length; offset += chunkSize) {
    const slice = bytes.subarray(offset, offset + chunkSize);
    binary += String.fromCharCode(...Array.from(slice));
  }
  return btoa(binary);
}

export class LiveClient {
  private socket: WebSocket | null = null;
  private handlers: LiveHandlers;
  private pending: string[] = [];
  private openPromise: Promise<LiveEvent> | null = null;
  private closedByUser = false;

  constructor(handlers: LiveHandlers) {
    this.handlers = handlers;
  }

  get connected(): boolean {
    return this.socket?.readyState === WebSocket.OPEN;
  }

  connect(timeoutMs = 8000): Promise<LiveEvent> {
    if (this.openPromise) return this.openPromise;
    this.openPromise = new Promise<LiveEvent>((resolve, reject) => {
      let settled = false;
      const socket = new WebSocket(liveUrl());
      this.socket = socket;

      const timer = setTimeout(() => {
        if (!settled) {
          settled = true;
          reject(new Error('连接实时服务超时，请确认后端已启动。'));
          try {
            socket.close();
          } catch {
            /* ignore */
          }
        }
      }, timeoutMs);

      socket.onopen = () => {
        this.handlers.onOpen?.();
        // 把排队指令补发出去
        while (this.pending.length) {
          const payload = this.pending.shift();
          if (payload) socket.send(payload);
        }
      };

      socket.onmessage = (event: MessageEvent) => {
        let data: LiveEvent;
        try {
          data = JSON.parse(String(event.data)) as LiveEvent;
        } catch {
          return;
        }
        if (!settled && data.type === 'ready') {
          settled = true;
          clearTimeout(timer);
          resolve(data);
        }
        this.handlers.onEvent(data);
      };

      socket.onerror = () => {
        if (!settled) {
          settled = true;
          clearTimeout(timer);
          reject(new Error('实时服务连接失败，请确认后端已启动且端口为 8000。'));
        }
      };

      socket.onclose = (event: CloseEvent) => {
        clearTimeout(timer);
        if (!settled) {
          settled = true;
          reject(new Error('实时服务已断开，请重新连接。'));
        }
        this.socket = null;
        this.openPromise = null;
        this.handlers.onClose?.(event.code, event.reason || '');
      };
    });
    return this.openPromise;
  }

  private raw(payload: Record<string, unknown>): void {
    const text = JSON.stringify(payload);
    if (this.socket?.readyState === WebSocket.OPEN) {
      this.socket.send(text);
    } else if (this.socket?.readyState === WebSocket.CONNECTING) {
      this.pending.push(text);
    }
  }

  start(options: { level: string; mode: string; topic: string; enrich?: boolean }): void {
    this.raw({ type: 'start', ...options });
  }

  /** 请求 AI 先开口（接通时的第一句） */
  open(): void {
    this.raw({ type: 'open' });
  }

  sendAudio(pcm: ArrayBuffer): void {
    if (!this.socket || this.socket.readyState !== WebSocket.OPEN) return;
    this.raw({ type: 'audio', pcm: toBase64(pcm) });
  }

  /** 直接送一段文字（手动输入，或前端其它识别结果） */
  sendText(text: string): void {
    this.raw({ type: 'text', text });
  }

  /** 通知服务端"这句说完了"，立刻定稿 */
  endOfSpeech(): void {
    this.raw({ type: 'eos' });
  }

  /** 打断：立刻停止 AI 继续生成 */
  interrupt(): void {
    this.raw({ type: 'interrupt' });
  }

  close(): void {
    this.closedByUser = true;
    try {
      this.raw({ type: 'end' });
    } catch {
      /* ignore */
    }
    try {
      this.socket?.close();
    } catch {
      /* ignore */
    }
    this.socket = null;
    this.openPromise = null;
  }

  get wasClosedByUser(): boolean {
    return this.closedByUser;
  }
}
