/**
 * 雅思口语模块 · 前端数据契约层
 *
 * 依据：docs/IA_AND_FLOWS.md §6.3「字段级数据契约」。
 *
 * ⚠️ 现状（必须知道）：后端目前给不出雅思字段。band rubric（B1）、总分换算（B2）、
 * 发音空结构（B3）、报告分区字段（B4）、分段转写（B7）、额度（B8）、偏好（B9）
 * 全部未排期。所以本文件做三件事，且只做这三件事：
 *
 * 1. 按契约把类型定义完整（后端补齐后前端不用改结构）；
 * 2. 真实链路（`fetchIeltsReport`）只映射后端**确实返回**的字段，
 *    其余一律留 `undefined`，并逐项标 `// TODO(backend): 字段名`；
 * 3. 提供一份**显式的**预览数据（`PREVIEW_REPORT`），只在页面带 `?preview=1` 时使用，
 *    页面上会打出「示例数据」标记。它不参与真实链路，绝不冒充后端数据。
 *
 * 不做的事（重要）：不把后端五维百分制线性映射成 band（那是 IA §15 明确禁止的
 * 「降级伪造」）；不把中文「字/分」当成英文 wpm；不静默 catch 成空对象后假装成功。
 * 拿不到就不给，页面据此渲染空状态或整块不渲染（IA §6.5）。
 */

import { audioUrl as buildAudioUrl, practiceApi, type PracticeReport } from './practice-api'

/* ------------------------------------------------------------------ *
 * 1. 类型契约
 * ------------------------------------------------------------------ */

export type Band = number // 1–9，0.5 步进
export type DimensionKey = 'fc' | 'lr' | 'gra'
export type IeltsMode = 'mock' | 'drill_p1' | 'drill_p2' | 'drill_p3'

export type IeltsDimension = {
  key: DimensionKey
  label_en: string
  label_cn: string
  /** AI 评估出的 band；后端未提供时为 undefined */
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
}

export type IeltsPronunciation = {
  /** 永不出现数值 */
  status: 'unavailable'
  reason_code?: string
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
}

export type IeltsPart2 = {
  speak_sec?: number
  target_sec?: number
  gap_markers?: { at_sec: number; ms: number }[]
  notes_used?: boolean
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
  user_edited_transcript?: boolean
  edited_spans?: number
  /** true = 键盘作答降级（无语音测量数据） */
  text_mode?: boolean
  /** 是否已经落到后端记录（false = 仅本地缓存） */
  synced?: boolean
  /** true = 前端预览数据，不是后端返回。仅 ?preview=1 时出现 */
  preview?: boolean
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
  meta?: IeltsReportMeta
  next_task?: IeltsNextTask
}

/* ------------------------------------------------------------------ *
 * 2. 展示用换算（口径写死在前端，只做展示，不改数据）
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
 * TODO(backend): B2 约定 descriptor 由后端按档位下发（6.5 落在 Competent/Good 的边界
 * 由后端定档），前端这里的 floor 只用于后端缺失时的展示兜底。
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
 * 3. 真实链路：后端数据 → 契约
 * ------------------------------------------------------------------ */

/**
 * 后端原句改写（五维百分制报告里的 suggestions）映射。
 * original / revised / reason 是后端真实字段；
 * type（语法/词汇/连贯）与 at_sec 后端没有 → 留空，页面就不显示类型标签。
 * TODO(backend): corrections[].type / corrections[].at_sec / corrections[].part
 */
function mapCorrections(src?: { original: string; revised: string; reason: string }[]): IeltsCorrection[] | undefined {
  if (!src?.length) return undefined
  return src
    .filter((item) => item?.original || item?.revised)
    .map((item) => ({
      original: item.original || '',
      revised: item.revised || '',
      reason: item.reason || '',
    }))
}

/**
 * 把当前后端（中文口才五维百分制）的报告适配成契约结构。
 * 只搬运真实存在的字段，不做任何数值换算。
 */
export function fromPracticeReport(src: PracticeReport, createdAt = ''): IeltsReport {
  const m = src.metrics
  const speechRatio =
    typeof m?.silence_ratio === 'number' ? Math.max(0, Math.min(1, 1 - m.silence_ratio)) : undefined

  return {
    id: src.record_id ?? undefined,
    created_at: createdAt || undefined,
    duration_sec: m?.duration_sec,
    transcript: src.transcript,
    audio_url: src.audio_url ?? null,

    // TODO(backend): B5 mode（mock / drill_p2）；topic 需脚本下发
    mode: undefined,
    topic: undefined,

    // TODO(backend): B1 三维 band rubric + B2 总分换算（mean / rule / descriptor / gap）
    // 绝不用 «1 + score/100*8» 之类线性映射冒充 band（IA §15 明确禁止上线）
    overall: undefined,
    dimensions: undefined,

    // B3：结构可以现在就给，因为「没有发音分」是事实，不是缺字段
    pronunciation: {
      status: 'unavailable',
      reason_code: 'no_phoneme_engine',
      metrics: {
        // TODO(backend): B3 metrics.wpm —— 后端现在给的是中文「字/分」，不能当 wpm 用
        wpm: undefined,
        long_pause_count: m?.long_pause_count,
        speech_ratio: speechRatio,
      },
    },

    measured: {
      // TODO(backend): B4 wpm_avg / wpm_min_15s / wpm_max_15s（需要英文词数 + 15s 滑窗）
      wpm_avg: undefined,
      pause_long_count: m?.long_pause_count,
      pause_max_ms: m?.max_pause_ms,
      speech_ratio: speechRatio,
      // TODO(backend): B4 words（英文词数；现在是中文字数 char_count）
      words: undefined,
      duration_sec: m?.duration_sec,
    },

    // TODO(backend): B7 分段转写（speak_sec / gap_markers / prep_sec_used）
    part2: undefined,

    corrections: mapCorrections(src.suggestions),

    // TODO(backend): B4 meta.asr / assessor / rubric_version / user_edited_transcript
    meta: {
      synced: !!src.record_id,
      text_mode: false,
    },

    next_task: src.retry_task ? { text: src.retry_task } : undefined,
  }
}

export type LoadReportResult = {
  report: IeltsReport | null
  /** 是否来自本地缓存（未同步） */
  local: boolean
}

/**
 * 报告页唯一的数据入口。
 * 优先级：record_id（归档只读） → 本地缓存（刚练完） → 空。
 * 错误不吞：交给调用方决定是跳激活页还是 toast。
 */
export async function fetchIeltsReport(recordId?: string): Promise<LoadReportResult> {
  if (recordId) {
    const data = await practiceApi.record(recordId)
    return { report: fromPracticeReport(data.report, data.created_at), local: false }
  }
  const stored = uni.getStorageSync('yanlianPracticeReport') as PracticeReport | ''
  if (!stored || typeof stored !== 'object') return { report: null, local: true }
  return { report: fromPracticeReport(stored, nowStamp()), local: true }
}

export function nowStamp(): string {
  const d = new Date()
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`
}

/** 报告回放地址（带令牌，走 practice-api 的既有实现，不重复造） */
export function reportAudioUrl(path?: string | null): string {
  return path ? buildAudioUrl(path) : ''
}

/* ------------------------------------------------------------------ *
 * 4. 用户偏好（考试日期 / 目标分）
 * TODO(backend): B9 偏好应由账号同步；当前按 IA 要求先用本地存储兜底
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

export function savePrefs(patch: IeltsPrefs): IeltsPrefs {
  const next = { ...loadPrefs(), ...patch }
  try {
    uni.setStorageSync(PREFS_KEY, next)
  } catch {
    /* 存储失败不阻塞 UI，下次进入沿用旧值 */
  }
  return next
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
 * 5. 免费额度
 * TODO(backend): B8 free_quota { mock_total: 1, mock_left, drill_total: 2, drill_left }
 * 现状：后端没有额度模型，这里用**本地真实计数**兜底（已用次数 = 本机成功落库的报告数），
 * 不是编造的假数字，但也只在单设备上准。
 * ------------------------------------------------------------------ */

export const FREE_QUOTA_TOTAL = 3 // 1 次模考 + 2 次快练

export type QuotaView = {
  left: number
  total: number
}

export function quotaFromUsed(used: number): QuotaView {
  const safeUsed = Math.max(0, Math.min(FREE_QUOTA_TOTAL, Math.floor(used || 0)))
  return { left: FREE_QUOTA_TOTAL - safeUsed, total: FREE_QUOTA_TOTAL }
}

/* ------------------------------------------------------------------ *
 * 6. 练习任务（进练习页前的参数落盘）
 * 沿用既有 practice-train 的 storage 契约，不改服务层。
 * TODO(next-batch): 练习页换成 pages/exam/exam?mode=drill_p2|mock 后，本函数删除
 * ------------------------------------------------------------------ */

export type DrillMode = 'drill_p2' | 'mock'

export type PracticeTaskSeed = {
  practice_type: 'free'
  material_id: null
  title: string
  prompt: string
  reference: null
  board: null
  duration_target_sec: number
}

/**
 * 默认题目。IA §13.12 要求题面全部来自后端脚本（B5/B6），后端未就绪前先用前端常量，
 * 这样首屏 0 等待，不阻塞视觉验收。
 * TODO(backend): B6 题库 / B5 模考脚本，替换为服务端下发的 script。
 */
export const DEFAULT_SCRIPTS: Record<DrillMode, { title: string; prompt: string; targetSec: number }> = {
  drill_p2: {
    title: 'Describe a place you like to spend time in',
    prompt:
      'Describe a place you like to spend time in. You should say: where it is, how often you go there, what you do there, and explain why you like it.',
    targetSec: 120,
  },
  mock: {
    title: 'IELTS Speaking · Full Mock',
    prompt:
      'Part 1: Hometown and daily routine. Part 2: Describe a decision that changed your life. Part 3: Why do people find big decisions difficult?',
    targetSec: 720,
  },
}

export function seedPracticeTask(mode: DrillMode): PracticeTaskSeed {
  const script = DEFAULT_SCRIPTS[mode]
  const task: PracticeTaskSeed = {
    practice_type: 'free',
    material_id: null,
    title: script.title,
    prompt: script.prompt,
    reference: null,
    board: null,
    duration_target_sec: script.targetSec,
  }
  try {
    uni.setStorageSync('yanlianPracticeTask', task)
  } catch {
    /* 忽略：练习页会提示任务失效 */
  }
  return task
}

/* ------------------------------------------------------------------ *
 * 7. 预览数据（仅 ?preview=1，用于视觉/交互自检）
 *
 * 下面每一个数字都是**前端编的示例**，不是任何真实用户的数据；
 * 页面在 preview 模式下会显示「示例数据」标记，避免被误读成成绩。
 * 正式环境（不带 preview 参数）永远拿不到这份数据。
 * ------------------------------------------------------------------ */

export const PREVIEW_REPORT: IeltsReport = {
  id: 'r_preview_0001',
  mode: 'mock',
  created_at: '2025-03-14 21:08',
  duration_sec: 761,
  topic: 'A decision that changed your life',
  transcript: '',
  audio_url: null,
  overall: {
    band: 6.5,
    mean: 6.42,
    rule: '3dims_round_half',
    descriptor: 'Competent User',
    target_band: 7.0,
    gap: 0.5,
  },
  dimensions: [
    {
      key: 'fc',
      label_en: 'FLUENCY & COHERENCE',
      label_cn: '流利度与连贯性',
      band: 6.5,
      source: 'assessed+measured',
      comment:
        '你几乎没有非必要停顿，但连接词集中在 however 和 so 两个。第二段有两次自我纠正打断了原本完整的因果链，把「因为」说完再补充细节会更顺。',
    },
    {
      key: 'lr',
      label_en: 'LEXICAL RESOURCE',
      label_cn: '词汇多样性',
      band: 6.0,
      source: 'assessed',
      comment:
        '描述感受时反复用 good 和 very nice。换成 rewarding、make me feel settled 这一类具体词，能把 6 分推到 6.5。',
    },
    {
      key: 'gra',
      label_en: 'GRAMMATICAL RANGE & ACCURACY',
      label_cn: '语法多样性与准确性',
      band: 6.5,
      source: 'assessed',
      comment:
        '时态基本稳定，条件句只用了一次。多加两处 if I had… I would have… 的虚拟语气，句式宽度会明显变好。',
    },
  ],
  pronunciation: {
    status: 'unavailable',
    reason_code: 'no_phoneme_engine',
    metrics: { wpm: 128, long_pause_count: 4, speech_ratio: 0.82 },
  },
  measured: {
    wpm_avg: 128,
    wpm_min_15s: 96,
    wpm_max_15s: 168,
    pause_long_count: 4,
    pause_max_ms: 3200,
    speech_ratio: 0.82,
    words: 214,
    duration_sec: 761,
  },
  part2: {
    speak_sec: 72,
    target_sec: 120,
    gap_markers: [{ at_sec: 40, ms: 2600 }],
    notes_used: false,
    prep_sec_used: 60,
  },
  corrections: [
    {
      part: 'p2',
      original: 'I want to talk about a decision what changed my life.',
      revised: 'I want to talk about a decision that changed my life.',
      reason: '先行词是物时关系代词用 that，不用 what。',
      type: 'grammar',
      at_sec: 8,
    },
    {
      part: 'p2',
      original: 'It was very good for me.',
      revised: 'It was genuinely rewarding for me.',
      reason: 'good 属于泛化评价词，换成具体的感受描述能提高词汇项。',
      type: 'vocab',
      at_sec: 33,
    },
    {
      part: 'p2',
      original: 'So, er, and then I decided to move.',
      revised: 'So I decided to move.',
      reason: '连接词叠加（so + and then）会让听者等待句子重心。',
      type: 'coherence',
      at_sec: 51,
    },
  ],
  meta: {
    asr: 'vosk-en-0.15',
    assessor: 'deepseek-v3',
    rubric_version: 'ielts_speaking_v1',
    user_edited_transcript: true,
    edited_spans: 3,
    text_mode: false,
    synced: true,
    preview: true,
  },
  next_task: {
    text: '重录 Part 2 同一题，先说满 1 分 50 秒，中间允许一次停顿，不要自我纠正。',
    script_id: 's_preview_1024',
    mode: 'drill_p2',
  },
}

/** 预览报告（深拷贝一份，避免页面改动污染常量） */
export function previewReport(): IeltsReport {
  return JSON.parse(JSON.stringify(PREVIEW_REPORT)) as IeltsReport
}
