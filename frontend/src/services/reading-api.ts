/**
 * 朗读打分接口封装（`docs/READING_MODULE.md` §7 接口清单）。
 *
 * 与 `practice-api.ts` 同一套 `authRequest`、同一套 `absoluteUrl` / `audioUrl` 工具，
 * 直接复用不重写——令牌、403 未激活、超时三条平台差异都在 `http.ts` 里封好了。
 *
 * 不加 PUBLIC_PATHS：`/reading/options` 虽然只返回枚举，但返回体带模型就绪状态，
 * 未激活用户看了也不能用；统一走鉴权，少一条分支少一处漏测。
 *
 * 类型严格照后端返回写（`backend/app/api/reading_routes.py` +
 * `services/reading_service.py`），不改名、不发明字段：
 *   · `asr[lang]` 由 `asr_*_service.asr_status()` 给出，字段是
 *     `model_present` / `loaded` / `error` / `sample_rate`，**不是** `model_ready` / `load_error`。
 *   · `dimensions[].score` 只有 pronunciation 恒为 null，其余都是数字。
 *   · `alignment.errors` 后端已截到前 8 条，`error_total` 是截断前的总数。
 */
import { authRequest } from './http'

export type ReadingLanguage = 'zh' | 'en'
export type ReadingLevel = 'a2' | 'b1' | 'b2' | 'c1'
export type ReadingLength = 'short' | 'medium' | 'long'
export type ReadingStyle = 'narrative' | 'expository' | 'argumentative'

/** 识别模型状态，两种语言同形状（后端刻意对齐的，别按语言写分支） */
export type ReadingAsrStatus = {
  provider: string
  language: string
  model_dir: string
  model_present: boolean
  loaded: boolean
  error: string | null
  sample_rate: number
  [key: string]: unknown
}

export type ReadingOptions = {
  languages: { key: ReadingLanguage; label: string; unit: string; sample_rate: string }[]
  levels: { key: ReadingLevel; label: string; cefr: string; desc: string }[]
  topics: { key: string; label: string; label_en: string }[]
  lengths: { key: ReadingLength; zh: number; en: number; minutes: number }[]
  styles: { key: ReadingStyle; label: string; label_en: string }[]
  asr: Record<string, ReadingAsrStatus>
}

export type GeneratePayload = {
  language: ReadingLanguage
  topic: string
  level: ReadingLevel
  length: ReadingLength
  style: ReadingStyle
  topic_hint: string
}

export type ReadingPassage = {
  passage_id: string
  language: ReadingLanguage
  topic: string
  topic_label: string
  level: ReadingLevel
  level_label: string
  cefr: string
  style: string
  title: string
  body: string
  word_count: number
  unit: string
  target_count: number
  keywords: string[]
  difficulty_note: string
  estimated_duration_sec: number
}

export type ReadingDimensionKey = 'accuracy' | 'fluency' | 'completeness' | 'pronunciation'

/**
 * source 的三种取值：
 *   measured    = 算出来的
 *   partial     = 只有部分数据（如无词级时间戳时流利度只有语速）
 *   unavailable = 没有这项能力，`score` 恒为 null —— 页面必须按「缺席」渲染，
 *                 不要 `score ?? 0`（0 分和没有这项能力是两件事）
 */
export type ReadingDimension = {
  key: ReadingDimensionKey
  name: string
  name_en: string
  score: number | null
  weight: number
  source: 'measured' | 'partial' | 'unavailable'
  note: string
}

export type ReadingAlignmentError = {
  type: 'miss' | 'extra' | 'wrong'
  expected: string
  expected_len: number
  heard: string
  index: number
  truncated: boolean
}

export type ReadingStats = {
  available: boolean
  duration_sec: number
  unit_per_min: number
  long_pause_count: number | null
  max_pause_ms: number | null
  avg_pause_ms?: number | null
  silence_ratio: number | null
  speech_span_sec?: number
  reason?: string
}

export type ReadingReview = {
  summary: string
  fixes: string[]
  focus_word: string
  available: boolean
}

export type ReadingReport = {
  record_id: string | null
  language: ReadingLanguage
  passage: {
    title: string
    cefr: string
    level: string
    word_count: number
    unit: string
    keywords: string[]
  }
  audio_url: string | null
  best_before: number | null
  total: number
  grade: 'excellent' | 'good' | 'fair' | 'weak'
  grade_label: string
  dimensions: ReadingDimension[]
  stats: ReadingStats
  alignment: {
    ref_count: number
    spoken_count: number
    matched_count: number
    dropped_count: number
    errors: ReadingAlignmentError[]
    error_total: number
  }
  transcript: string
  review: ReadingReview
}

export type ReadingRecordDetail = {
  id: string
  created_at: string
  user_id?: string
  language: ReadingLanguage
  title: string
  passage: string
  passage_hash: string
  level: string
  topic: string
  word_count: number
  transcript: string
  duration_sec: number
  total_score: number
  accuracy: number | null
  fluency: number | null
  completeness: number | null
  report: Omit<ReadingReport, 'record_id' | 'best_before' | 'review'>
  review: ReadingReview
  audio_url: string | null
}

export type ReadingRecordBrief = {
  id: string
  created_at: string
  language: ReadingLanguage
  title: string
  word_count: number
  duration_sec: number
  total: number
  dimensions: { accuracy: number | null; fluency: number | null; completeness: number | null }
  audio_url: string | null
}

export type ReadingStatsOverview = {
  sessions: number
  averages: {
    total: number | null
    accuracy: number | null
    fluency: number | null
    completeness: number | null
  } | null
  recent: ReadingRecordBrief[]
}

export const readingApi = {
  options: () => authRequest<ReadingOptions>({ path: '/reading/options' }),
  generate: (payload: GeneratePayload) =>
    authRequest<ReadingPassage>({ path: '/reading/generate', method: 'POST', data: payload }),
  /** 后端不再接受空 body 做默认，必须显式传 language */
  createSession: (language: ReadingLanguage) =>
    authRequest<{ session_id: string; sample_rate: number }>({
      path: '/reading/session',
      method: 'POST',
      data: { language },
    }),
  /** 返回里**没有** partial 字段：朗读不做实时字幕，只用来推进度 */
  feedChunk: (sessionId: string, pcmBase64: string) =>
    authRequest<{ duration_sec: number; words: number }>({
      path: `/reading/session/${sessionId}/chunk`,
      method: 'POST',
      data: { pcm_base64: pcmBase64 },
    }),
  /** 评分只用这一次调用：内部会 finish 会话、落 WAV、算分、写点评 */
  evaluate: (payload: {
    language: ReadingLanguage
    passage_id: string
    session_id?: string | null
    transcript?: string
    save?: boolean
  }) =>
    authRequest<ReadingReport>({
      path: '/reading/evaluate',
      method: 'POST',
      data: { save: true, ...payload },
    }),
  records: (language: ReadingLanguage | 'all' = 'all') =>
    authRequest<{ items: ReadingRecordBrief[] }>({
      path: `/reading/records?language=${encodeURIComponent(language)}`,
    }),
  record: (id: string) => authRequest<ReadingRecordDetail>({ path: `/reading/records/${id}` }),
  stats: () => authRequest<ReadingStatsOverview>({ path: '/reading/stats' }),
}

/** 秒 → `m:ss`，报告与录音页共用一处，避免两处算法漂移 */
export function fmtDuration(seconds?: number | null): string {
  const total = Math.max(0, Math.round(Number(seconds) || 0))
  return `${Math.floor(total / 60)}:${String(total % 60).padStart(2, '0')}`
}
