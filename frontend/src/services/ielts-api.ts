/**
 * 雅思口语模块 · 前端数据契约层
 *
 * 依据：docs/IA_AND_FLOWS.md §6.3「字段级数据契约」。
 *
 * 后端已具备完整评分能力（见 backend/app/services/ielts_service.py）：
 * 三维 band（fc / lr / gra）、总分换算、英文词数与 wpm、15 秒语速滑窗、
 * Part 2 分段、免费额度、偏好同步。因此本文件不再有「字段留空等后端」的分支，
 * 而是**如实映射**后端返回，并把「后端确实没给」的东西显式表达为空状态。
 *
 * 一条仍然成立的原则：发音维度永远返回 `status: 'unavailable'`。
 * 这不是缺字段，是事实——没有音素引擎就算不出发音分，给个数字才是骗人。
 * 相应地总分是三维估算，报告里必须带 `meta.band_estimated` 标记。
 */
import { audioUrl as buildAudioUrl, type PracticeReport } from './practice-api'
import { authRequest } from './http'

/* ------------------------------------------------------------------ *
 * 1. 类型契约
 * ------------------------------------------------------------------ */

export type Band = number // 1–9，0.5 步进
export type DimensionKey = 'fc' | 'lr' | 'gra'
export type IeltsMode = 'mock' | 'drill_p1' | 'drill_p2' | 'drill_p3'
/** 首页入口只区分这两种 */
export type DrillMode = 'drill_p2' | 'mock'

export type IeltsDimension = {
  key: DimensionKey
  label_en: string
  label_cn: string
  band?: Band
  /** assessed = 仅 AI 文本评估；assessed+measured = 含声学测量 */
  source: 'assessed' | 'assessed+measured'
  comment?: string
  evidence?: string[]
}

export type IeltsOverall = {
  band?: Band
  mean?: number
  rule?: string
  descriptor?: string
  target_band?: Band
  gap?: number
  /** 参与计算的维度数。3 = 不含发音 */
  dimension_count?: number
  excludes?: string[]
}

export type IeltsPronunciation = {
  /** 永不出现数值 */
  status: 'unavailable'
  reason_code?: string
  note?: string
  metrics?: {
    wpm?: number
    long_pause_count?: number
    /** 0–1 */
    speech_ratio?: number
  }
}

export type IeltsMeasured = {
  wpm_avg?: number
  wpm_min_15s?: number
  wpm_max_15s?: number
  pause_long_count?: number
  pause_max_ms?: number
  speech_ratio?: number
  words?: number
  duration_sec?: number
  speech_span_sec?: number
}

export type IeltsPart2 = {
  speak_sec?: number
  target_sec?: number
  gap_markers?: { at_sec: number; ms: number }[]
  prep_sec_used?: number
}

export type CorrectionType = 'grammar' | 'vocab' | 'coherence'

export type IeltsCorrection = {
  part?: string
  original: string
  revised: string
  reason: string
  type?: CorrectionType
  at_sec?: number
}

export type IeltsNextTask = {
  text: string
  script_id?: string
  mode?: IeltsMode
}

export type IeltsReportMeta = {
  asr?: string
  assessor?: string
  rubric_version?: string
  prompt_version?: string
  text_mode?: boolean
  synced?: boolean
  preview?: boolean
  /** true = 总分是三维估算（不含发音） */
  band_estimated?: boolean
  dimension_count?: number
}

/** 答题骨架里的一步：中文讲「做什么」，英文句是可直接套用的模板（含 ___ 空位） */
export type AnswerFrameStep = { cn: string; en: string }

/**
 * 答题骨架：这类问题分三步怎么答 + 一个填好的英文范例。
 * 来自后端静态骨架库（按问句类型判定），不是模型现写，所以同一类问题每次一样。
 * 只有 Part 1 / Part 3 快练有；模考与 Part 2 是 null。
 */
export type AnswerFrame = {
  key: string
  name_cn: string
  name_en?: string
  /** 这次问到的第一题，用来告诉用户「这个骨架配的是哪道题」 */
  question?: string
  steps: AnswerFrameStep[]
  example: string
  /** 这类问题最常见的错法，一句话 */
  trap?: string
}

/** 同义替换提示：考生用过 used，真题里出现过 alts 这些说法 */
export type VocabHint = {
  used: string
  alts: string[]
  zh?: string
  /** listening / reading —— 来源是听力还是阅读的同义替换表 */
  src?: string
  /** 剑几，如 C14 */
  book?: string
}

export type IeltsReport = {
  id?: string
  mode?: IeltsMode
  created_at?: string
  duration_sec?: number
  topic?: string
  transcript?: string
  audio_url?: string | null
  overall?: IeltsOverall
  dimensions?: IeltsDimension[]
  pronunciation?: IeltsPronunciation
  measured?: IeltsMeasured
  part2?: IeltsPart2
  corrections?: IeltsCorrection[]
  highlights?: string[]
  improvements?: string[]
  sample_answer?: string | null
  /** 教研范文（机经库给这道题配的高分示范，非模型输出）；没配就没有 */
  reference_answer?: string | null
  /** 答题骨架（仅 Part 1 / Part 3 快练）；没有就是 null */
  answer_frame?: AnswerFrame | null
  /** 同义替换提示（剑 10–20 真题里的说法）；没命中就是空数组 */
  vocab_hints?: VocabHint[]
  meta?: IeltsReportMeta
  next_task?: IeltsNextTask
}

/** 题库里的一张 cue card 摘要 */
export type TopicCard = {
  id: string
  title: string
  question_text?: string
  questions?: string[]
  answers?: string[]
  cue_card?: string[]
  sample_answer?: string | null
  challenge: DimensionKey[]
}

export type TopicFamily = {
  key: string
  name_en: string
  name_cn: string
  part1_count: number
  part2_count: number
  part3_count: number
  part2: TopicCard[]
  part1?: TopicCard[]
  part3?: TopicCard[]
}

/** 场景词汇（听力场景词，按场景 → 小节分组） */
export type VocabItem = { en: string; zh: string }
export type VocabTheme = { key: string; name_en: string; name_cn: string; items: VocabItem[] }
export type VocabScene = { key: string; name_en: string; name_cn: string; themes: VocabTheme[] }
export type VocabLibrary = { version?: string; total: number; scenes: VocabScene[] }

export type TopicLibrary = {
  version?: string
  prep_sec: number
  speak_sec: number
  /** 当前会员可练的 Part 列表（如 ['p1','p2']）。缺省视为全量，兼容旧后端。 */
  scope?: string[]
  families: TopicFamily[]
}

/** 后端下发的练习脚本。题面一律来自这里，前端不再内置题目。 */
export type IeltsScript = {
  script_id: string
  mode: IeltsMode
  title?: string
  topic?: string
  cue_card?: string[]
  questions?: string[]
  prep_sec: number
  speak_sec: number
  family_key?: string
  family_cn?: string
  /** 最近几次里最弱的维度，用来解释「为什么给你这道题」 */
  weak_dimension?: DimensionKey | null
  part1?: { id: string; topic: string; questions: string[] }
  part3?: { id: string; asks: string[] }
}

/* ------------------------------------------------------------------ *
 * 2. 展示用换算（纯展示，不改数据）
 * ------------------------------------------------------------------ */

const BAND_DESCRIPTORS = [
  'Non User',
  'Intermittent User',
  'Extremely Limited User',
  'Limited User',
  'Modest User',
  'Competent User',
  'Good User',
  'Very Good User',
  'Expert User',
]

/**
 * band → 雅思官方 descriptor 词汇。
 * 后端 `overall.descriptor` 优先；这个函数只作为后端缺失时的展示兜底。
 */
export function bandDescriptor(band?: number | null): string {
  if (band == null || Number.isNaN(band)) return ''
  const idx = Math.min(9, Math.max(1, Math.floor(band)))
  return BAND_DESCRIPTORS[idx - 1]
}

/** 1–9 档位 → 百分比位置，与 BandBar 的坐标映射保持一致：(b-1)/8 */
export function bandPos(band: number): number {
  return ((Math.min(9, Math.max(1, band)) - 1) / 8) * 100
}

/** 秒 → m:ss */
export function fmtClock(seconds?: number | null): string {
  if (seconds == null || Number.isNaN(seconds) || seconds < 0) return ''
  const total = Math.floor(seconds)
  return `${Math.floor(total / 60)}:${String(total % 60).padStart(2, '0')}`
}

/* ------------------------------------------------------------------ *
 * 2b. 示范答案的两道闸（词数 / 中文）
 *
 * 正则与后端 `ielts_service.count_english_words` / `has_cjk` **逐字相同**。
 * 前端再实现一份不是重复造轮子：报告页还要渲染**历史归档**记录，
 * 那是加闸之前写进库的，后端不会回头清洗。两处不一致会变成
 * 「后端说合格、前端说不行」的鬼打墙，所以改一处必须同时改另一处。
 * ------------------------------------------------------------------ */

const WORD_RE = /[A-Za-z0-9]+(?:['\u2019-][A-Za-z0-9]+)*/g
const CJK_RE = /[\u4e00-\u9fff]/

/** 英文词数。中文汉字不计入——与后端同一口径，不能拿中文字数当英文词数。 */
export function countEnglishWords(text?: string | null): number {
  if (!text) return 0
  return text.match(WORD_RE)?.length ?? 0
}

/** 文本里是否出现中文。英文场景出现中文，说明链路或模型选错了。 */
export function hasCJK(text?: string | null): boolean {
  return CJK_RE.test(text || '')
}

/**
 * 示范答案的合法长度（英文词），按 mode 分开。与后端 `SAMPLE_WORDS` 同一组数字。
 * 这是闸不是目标：目标长度按 mode 写在评分 prompt 里（`_SAMPLE_HINT`），
 * 这里定义的是「短到没示范 / 长到教错人」的两条边界。
 */
const SAMPLE_WORDS: Record<string, [number, number]> = {
  drill_p1: [25, 100],
  drill_p3: [25, 140],
  drill_p2: [90, 400],
  mock: [90, 400],
}
const SAMPLE_WORDS_DEFAULT: [number, number] = [25, 400]

/** 按 mode 取示范答案的期望词数区间。mode 未知时用最宽松区间，不误杀。 */
export function sampleWordRange(mode?: string | null): [number, number] {
  return SAMPLE_WORDS[String(mode || '')] || SAMPLE_WORDS_DEFAULT
}

/* ------------------------------------------------------------------ *
 * 3. 接口层
 * ------------------------------------------------------------------ */

export const ieltsApi = {
  /** 模块可用性（英文识别模型是否就绪）。模型没装时页面要提前告知，而不是点了没反应 */
  status: () => authRequest<{ en_model_ready: boolean; topics_version?: string; open_mode?: boolean }>({
    path: '/ielts/status',
    needAuth: false,
  }),

  /** 题库总览：训练内容，必须登录且已激活。 */
  topics: () => authRequest<TopicLibrary>({ path: '/ielts/topics' }),

  topicDetail: (familyKey: string) =>
    authRequest<Record<string, unknown> & { key: string; name_cn: string; part2: TopicCard[] }>({
      path: `/ielts/topics/${encodeURIComponent(familyKey)}`,
    }),

  /**
   * 取练习脚本。传 scriptId 就用指定题目（题库页点进来的路径），
   * 不传则由后端按「最近最弱维度 + 日期」挑一道。
   */
  script: (opts: { mode: IeltsMode; family?: string; scriptId?: string }) => {
    const query = [`mode=${opts.mode}`]
    if (opts.family) query.push(`family=${encodeURIComponent(opts.family)}`)
    if (opts.scriptId) query.push(`script_id=${encodeURIComponent(opts.scriptId)}`)
    return authRequest<IeltsScript>({ path: `/ielts/scripts?${query.join('&')}` })
  },

  /** 场景词汇。静态内容资产，一次全给，前端本地搜索 */
  vocab: () => authRequest<VocabLibrary>({ path: '/ielts/vocab' }),

  /** 英文识别会话。必须走 /ielts 这条，/practice 那条是中文模型 */
  createSession: () =>
    authRequest<{ session_id: string; sample_rate: number }>({
      path: '/ielts/asr/session',
      method: 'POST',
      data: {},
    }),

  feedChunk: (sessionId: string, pcmBase64: string) =>
    authRequest<{ partial: string; duration_sec: number; words: number }>({
      path: `/ielts/asr/session/${sessionId}/chunk`,
      method: 'POST',
      data: { pcm_base64: pcmBase64 },
    }),

  finishSession: (sessionId: string) =>
    authRequest<{
      transcript: string
      words: { word: string; start: number; end: number }[]
      duration_sec: number
      audio_url: string | null
      hint?: string
    }>({
      path: `/ielts/asr/session/${sessionId}/finish`,
      method: 'POST',
      data: {},
    }),

  /**
   * 评分。把**会话 ID** 交给后端而不是自己算指标——
   * 客观测量必须留在服务端，否则同一段录音在两端能算出两个 wpm。
   */
  evaluate: (payload: EvaluatePayload) =>
    authRequest<EvaluateResult>({
      path: '/ielts/evaluate',
      method: 'POST',
      data: payload,
    }),

  stats: () => authRequest<{
    days_practiced: number
    current_band: Band | null
    total_records: number
    last_mode: IeltsMode | null
  }>({ path: '/ielts/stats' }),

  favorites: () => authRequest<{ items: { mode: IeltsMode; script_id: string; created_at: string }[] }>({ path: '/ielts/favorites' }),

  setFavorite: (mode: IeltsMode, scriptId: string, favorite: boolean) =>
    authRequest<{ ok: boolean }>({
      path: `/ielts/favorites/${mode}/${encodeURIComponent(scriptId)}`,
      method: favorite ? 'POST' : 'DELETE',
    }),

  records: (limit = 30) =>
    authRequest<{ items: IeltsRecordBrief[] }>({ path: `/ielts/records?limit=${limit}` }),

  record: (recordId: string) =>
    authRequest<{ report: IeltsReport }>({
      path: `/ielts/records/${encodeURIComponent(recordId)}`,
    }),

  getPrefs: () => authRequest<IeltsPrefs>({ path: '/ielts/prefs' }),

  savePrefs: (patch: IeltsPrefs) =>
    authRequest<IeltsPrefs>({ path: '/ielts/prefs', method: 'PUT', data: patch }),

  quota: () => authRequest<QuotaSnapshot>({ path: '/ielts/quota' }),
}

export type IeltsRecordBrief = {
  id: string
  created_at: string
  mode: IeltsMode
  topic?: string
  band?: number
  duration_sec?: number
}

export type SessionPartInput = {
  session_id: string
  part: 1 | 2 | 3
}

export type EvaluatePayload = {
  mode: IeltsMode
  topic?: string
  script_id?: string
  question_context?: string[]
  sessions?: SessionPartInput[]
  /** 用户改过的转写文本；不传则用会话识别结果 */
  transcript?: string
  duration_sec?: number
  prep_sec_used?: number
  text_mode?: boolean
  save?: boolean
}

export type EvaluateResult = {
  record_id: string | null
  report: IeltsReport
  quota: QuotaSnapshot
}

/* ------------------------------------------------------------------ *
 * 4. 报告读取
 * ------------------------------------------------------------------ */

export type LoadReportResult = {
  report: IeltsReport | null
  /** 是否来自本地缓存（未同步） */
  local: boolean
}

export const REPORT_CACHE_KEY = 'yanlianIeltsReport'

/**
 * 报告页唯一的数据入口。
 * 优先级：record_id（归档只读） → 本地缓存（刚练完） → 空。
 * 错误不吞：交给调用方决定是跳激活页还是提示。
 */
export async function fetchIeltsReport(recordId?: string): Promise<LoadReportResult> {
  if (recordId) {
    const data = await ieltsApi.record(recordId)
    return { report: normalizeReport(data.report), local: false }
  }
  const stored = uni.getStorageSync(REPORT_CACHE_KEY) as IeltsReport | ''
  if (!stored || typeof stored !== 'object') return { report: null, local: true }
  return { report: normalizeReport(stored), local: true }
}

/**
 * 把后端报告规整成契约结构。
 *
 * 做两件小事，都不改数据：
 * 1. 保证 `pronunciation.status` 一定是 'unavailable'——防止哪天后端误加了发音分数
 *    被前端照单全收，那等于用假数字骗用户。
 * 2. 补 `band_estimated` 标记。三维估算的成绩单在界面上必须标出来。
 */
function normalizeReport(raw: IeltsReport | null | undefined): IeltsReport | null {
  if (!raw || typeof raw !== 'object') return null
  const report: IeltsReport = { ...raw }
  report.pronunciation = {
    ...(raw.pronunciation || {}),
    status: 'unavailable',
    reason_code: raw.pronunciation?.reason_code || 'no_phoneme_engine',
  }
  report.meta = {
    ...(raw.meta || {}),
    band_estimated: raw.overall?.band != null,
    dimension_count: raw.overall?.dimension_count ?? raw.dimensions?.length ?? 0,
  }
  return report
}

/** 报告回放地址（带令牌，走 practice-api 的既有实现，不重复造） */
export function reportAudioUrl(path?: string | null): string {
  return path ? buildAudioUrl(path) : ''
}

/** 旧版中文报告映射。历史记录里可能还有旧结构，保留只读兼容，新链路不再产生。 */
export function fromPracticeReport(src: PracticeReport, createdAt = ''): IeltsReport {
  return {
    id: src.record_id ?? undefined,
    created_at: createdAt || undefined,
    duration_sec: src.metrics?.duration_sec,
    transcript: src.transcript,
    audio_url: src.audio_url ?? null,
    pronunciation: {
      status: 'unavailable',
      reason_code: 'no_phoneme_engine',
      metrics: {
        wpm: undefined,
        long_pause_count: src.metrics?.long_pause_count,
        speech_ratio:
          typeof src.metrics?.silence_ratio === 'number'
            ? Math.max(0, Math.min(1, 1 - src.metrics.silence_ratio))
            : undefined,
      },
    },
    corrections: (src.suggestions || []).map((item) => ({
      original: item.original || '',
      revised: item.revised || '',
      reason: item.reason || '',
    })),
    meta: { synced: !!src.record_id, text_mode: false },
  }
}

/* ------------------------------------------------------------------ *
 * 5. 用户偏好（考试日期 / 目标分）
 *
 * 后端 `/ielts/prefs` 是唯一权威，本地只做缓存：
 * 首屏 0 等待先读缓存渲染，再异步拉后端覆盖。
 * ------------------------------------------------------------------ */

const PREFS_KEY = 'yanlianIeltsPrefs'

export type IeltsPrefs = {
  exam_date?: string // YYYY-MM-DD
  target_band?: Band
}

export function loadPrefs(): IeltsPrefs {
  try {
    const raw = uni.getStorageSync(PREFS_KEY) as IeltsPrefs | ''
    return raw && typeof raw === 'object' ? raw : {}
  } catch {
    return {}
  }
}

function writePrefsCache(next: IeltsPrefs): IeltsPrefs {
  try {
    uni.setStorageSync(PREFS_KEY, next)
  } catch {
    /* 存储失败不阻塞 UI，下次进入沿用旧值 */
  }
  return next
}

/**
 * 写偏好：先落本地（立刻生效、离线也不丢），再推后端。
 * 后端失败时**不抛错也不回滚**——本地已经有了，下次进入会再试一次同步。
 */
export async function savePrefs(patch: IeltsPrefs): Promise<IeltsPrefs> {
  const next = writePrefsCache({ ...loadPrefs(), ...patch })
  try {
    const remote = await ieltsApi.savePrefs(patch)
    return writePrefsCache({ ...next, ...remote })
  } catch {
    return next
  }
}

/** 从后端拉最新偏好并覆盖本地缓存。未登录/未激活时静默失败。 */
export async function syncPrefs(): Promise<IeltsPrefs> {
  try {
    const remote = await ieltsApi.getPrefs()
    return writePrefsCache({ ...loadPrefs(), ...remote })
  } catch {
    return loadPrefs()
  }
}

/** 距考试天数：今天之后为正，当天 0，已过为负；未设置返回 null */
export function daysToExam(examDate?: string): number | null {
  if (!examDate) return null
  const target = new Date(`${examDate}T00:00:00`)
  if (Number.isNaN(target.getTime())) return null
  const today = new Date()
  today.setHours(0, 0, 0, 0)
  return Math.round((target.getTime() - today.getTime()) / 86400000)
}

/* ------------------------------------------------------------------ *
 * 6. 免费额度
 *
 * 后端 `/ielts/quota` 是唯一权威。未激活 = 1 次模考 + 2 次快练；
 * 已激活 = 不限次数。前端的 total 只用于「还剩 N 次」的展示。
 * ------------------------------------------------------------------ */

export type QuotaSnapshot = {
  activated: boolean
  unlimited: boolean
  /** 当前会员可练的 Part（['p1','p2']）。缺省视为全量，兼容旧后端 */
  scope?: string[]
  mock_total: number | null
  mock_left: number | null
  drill_total: number | null
  drill_left: number | null
}

/** 页面展示用的统一视图 */
export type QuotaView = {
  left: number
  total: number
  activated: boolean
  unlimited: boolean
}

export function quotaView(snapshot: QuotaSnapshot | null, mode: DrillMode = 'drill_p2'): QuotaView {
  if (!snapshot) return { left: 0, total: 0, activated: false, unlimited: false }
  if (snapshot.unlimited) {
    return { left: Number.POSITIVE_INFINITY, total: Number.POSITIVE_INFINITY, activated: true, unlimited: true }
  }
  if (mode === 'mock') {
    return {
      left: snapshot.mock_left ?? 0,
      total: snapshot.mock_total ?? 0,
      activated: snapshot.activated,
      unlimited: false,
    }
  }
  return {
    left: snapshot.drill_left ?? 0,
    total: snapshot.drill_total ?? 0,
    activated: snapshot.activated,
    unlimited: false,
  }
}

/* ------------------------------------------------------------------ *
 * 7. 预览数据（仅预发布构建 + 显式 ?preview=1，用于视觉自检）
 *
 * 下面每一个数字都是**前端编的示例**，不是任何真实用户的数据；
 * 页面在 preview 模式下会显示「示例数据」标记，避免被误读成成绩。
 *
 * 为什么必须是构建开关而不是 URL 参数：
 * 只靠 `?preview=1` 控制的正式包里，用户手动加参数就能生成一份「7.5 分成绩单」，
 * 而「示例数据」标记随手可以裁掉再截图转发 —— 分数可信是品牌级资产，不能这么开洞。
 * 所以默认构建里 `__ENABLE_PREVIEW__` 是字面量 false，整段数据和调用点一起被摇掉，
 * 产物里连这段文案都不存在（验收方式：dist 里 grep 示例文案必须 0 处）。
 * ------------------------------------------------------------------ */

/**
 * 预览通道是否可用。默认 false；只有 `VITE_ENABLE_PREVIEW=1` 构建时为 true。
 * 这是一个**构建期常量**，不是运行时开关。
 */
export const PREVIEW_ENABLED = __ENABLE_PREVIEW__ === true

/**
 * 唯一的 preview 判定入口：构建开关 **且** 显式 `?preview=1`，缺一不可。
 * 页面不要自己解析参数后绕过这里，否则等于绕过构建开关。
 */
export function isPreviewRequest(query?: Record<string, unknown>): boolean {
  return PREVIEW_ENABLED && String(query?.preview || '') === '1'
}

/* 预览数据拆到 @preview/data（构建开关决定指向真实数据还是空壳）：
   小程序构建 preserveModules，导出常量不会因分支死掉而被删，
   所以必须让含示例数据的模块在默认构建里根本不进依赖图。 */
export { PREVIEW_REPORT, previewReport } from '@preview/data'
