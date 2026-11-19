/** 中文口才训练相关的接口封装。 */
import { API_BASE_URL, TOKEN_KEY } from './api'
import { authRequest } from './http'

const ORIGIN = API_BASE_URL.replace(/\/api\/v1$/, '')

export function absoluteUrl(path?: string | null): string {
  if (!path) return ''
  if (/^https?:\/\//.test(path)) return path
  return `${ORIGIN}${path}`
}

/**
 * 录音回放地址，额外拼上登录令牌。
 * 播放音频用的是 <audio> / uni.createInnerAudioContext，走浏览器原生请求，
 * 不会带 Authorization 头，所以令牌只能放在查询参数里。
 */
export function audioUrl(path?: string | null): string {
  const url = absoluteUrl(path)
  if (!url) return ''
  let token = ''
  try {
    token = uni.getStorageSync(TOKEN_KEY) || ''
  } catch {
    token = ''
  }
  if (!token) return url
  return `${url}${url.includes('?') ? '&' : '?'}token=${encodeURIComponent(token)}`
}

/**
 * 公开接口：不需要登录、不需要激活。
 * 素材浏览必须公开——审核员和第一次进来的用户没有激活码，
 * 如果连板块和范文都看不到，会判「功能不完整」直接驳回。
 */
const PUBLIC_PATHS = ['/practice/boards', '/practice/materials', '/practice/asr/status']

function isPublic(path: string): boolean {
  const clean = path.split('?')[0]
  return PUBLIC_PATHS.some((item) => clean === item || clean.startsWith(`${item}/`))
}

function request<T>(path: string, method: 'GET' | 'POST' = 'GET', data?: unknown): Promise<T> {
  return authRequest<T>({ path, method, data, needAuth: !isPublic(path) })
}

export type Board = { key: string; name: string; desc: string; count?: number; hint?: string }
export type MaterialBrief = {
  id: string
  board: string
  title: string
  scenario: string
  tags: string[]
  est_seconds: number
  word_count: number
}
export type MaterialDetail = MaterialBrief & { text: string; tips: string[] }

export type GeneratedTopic = {
  title: string
  prompt: string
  outline: string[]
  hint: string
  phrases: string[]
  focus: string
  board: string
  duration_sec: number
}

export type Dimension = { name: string; score: number; comment: string; evidence: string }
export type PracticeReport = {
  record_id?: string | null
  transcript: string
  audio_url?: string | null
  total_score: number
  overall_comment: string
  dimensions: Dimension[]
  highlights: string[]
  improvements: string[]
  missed?: string[]
  suggestions?: { original: string; revised: string; reason: string }[]
  sample_answer?: string
  retry_task?: string
  weak_points: string[]
  practice_type: string
  metrics: {
    char_count: number
    duration_sec: number
    speech_span_sec: number
    speech_rate: number
    avg_pause_ms: number
    long_pause_count: number
    max_pause_ms: number
    silence_ratio: number
  }
}

export type PracticeRecord = {
  id: string
  created_at: string
  practice_type: string
  board?: string
  title: string
  duration_sec: number
  speech_rate: number
  total_score: number
  audio_url?: string
  weak_points: string[]
}

export type GrowthStats = {
  total_count: number
  avg_score: number
  total_duration_sec: number
  best_score: number
  recent_scores: { date: string; score: number }[]
  weak_keywords: { text: string; count: number }[]
  latest: { date: string; score: number } | null
}

export const practiceApi = {
  boards: () => request<{ boards: Board[]; free_boards: Board[] }>('/practice/boards'),
  materials: (board?: string) =>
    request<{ items: MaterialBrief[] }>(`/practice/materials${board ? `?board=${board}` : ''}`),
  material: (id: string) => request<MaterialDetail>(`/practice/materials/${id}`),
  generate: (payload: { topic_hint: string; board: string; duration_sec: number }) =>
    request<GeneratedTopic>('/practice/generate', 'POST', payload),
  createSession: () => request<{ session_id: string; sample_rate: number }>('/practice/asr/session', 'POST', {}),
  feedChunk: (sessionId: string, pcmBase64: string) =>
    request<{ partial: string; duration_sec: number; words: number }>(
      `/practice/asr/session/${sessionId}/chunk`,
      'POST',
      { pcm_base64: pcmBase64 },
    ),
  finishSession: (sessionId: string) =>
    request<{ transcript: string; duration_sec: number; audio_url: string; hint?: string }>(
      `/practice/asr/session/${sessionId}/finish`,
      'POST',
      {},
    ),
  /** 整段识别：语音输入话题等短音频场景，一次上传 */
  transcribe: (pcmBase64: string) =>
    request<{ transcript: string; duration_sec: number }>('/practice/transcribe', 'POST', {
      pcm_base64: pcmBase64,
    }),
  /** 给识别文本补标点（不阻塞主流程） */
  punctuate: (text: string) => request<{ text: string }>('/practice/punctuate', 'POST', { text }),
  evaluate: (payload: {
    session_id?: string | null
    transcript?: string
    practice_type: 'reading' | 'free'
    prompt: string
    material_id?: string | null
    board?: string | null
    duration_target_sec: number
  }) => request<PracticeReport>('/practice/evaluate', 'POST', payload),
  records: (type = 'all') => request<{ items: PracticeRecord[] }>(`/practice/records?practice_type=${type}`),
  record: (id: string) =>
    request<{
      id: string
      created_at: string
      title: string
      transcript: string
      audio_url?: string
      report: PracticeReport
    }>(`/practice/records/${id}`),
  stats: (type = 'all') => request<GrowthStats>(`/practice/stats?practice_type=${type}`),
}
