<script setup lang="ts">
/**
 * exam · 完整模考 / 单 Part 快练（IA §4 状态机 M0–M12、§5 差异）
 *
 * 三个反直觉决定（IA §4 开头，不要"优化"掉）：
 *   1. 不提供暂停。真实考场不会暂停，节奏感是模考唯一不可替代的价值。
 *   2. **不显示实时转写。** 屏幕上出现转写，用户会开始看自己说得对不对，
 *      语速与停顿全部失真，F&C 的声学测量随之失效。录音结束后统一校对一次。
 *   3. Part 3 追问是脚本预置的，不实时生成（不可复现、不可评分、首字延迟打断节奏）。
 *
 * 工程边界：
 *   · `recording-capture` / `voice-capture` / `practice-api` 一行不改，只做编排。
 *   · 节奏由本页状态机驱动，不等后端——每题一次网络往返会破坏考场感。
 *   · 每题单独录音、单独上送、单独转写；评分在全部结束后一次性提交
 *     （评分需要整段语境，逐题评会把 Part 3 的深度讨论打碎）。
 *   · ASR 失败允许补录 **1 次**，且"补录过"这个事实随评分一起上送，
 *     否则用户会反复补录刷分而评分方无法察觉。
 */
import { computed, ref } from 'vue'
import { onBackPress, onHide, onLoad, onUnload } from '@dcloudio/uni-app'
import { ieltsApi, fmtClock, REPORT_CACHE_KEY, type QuotaSnapshot, type SessionPartInput } from '../../services/ielts-api'
import { handleActivationError, handleScopeError } from '../../services/http'
import { RecordingCapture, arrayBufferToBase64 } from '../../services/recording-capture'
import { SpeechPlayer } from '../../services/speech-playback'
import { emptyScript, fetchExamScript, type ExamScript } from '../../services/exam-scripts'
import { trackEvent } from '../../services/analytics'

/* ---------------------------------------------------------------- 类型 */
type Mode = 'mock' | 'drill_p1' | 'drill_p2' | 'drill_p3'
type Phase =
  | 'brief'
  | 'quota'
  | 'prompt'
  | 'prep'
  | 'live'
  | 'bridge'
  | 'review'
  | 'analyzing'
  | 'mic_denied'
  | 'error'
type SlotStatus = 'pending' | 'ok' | 'asr_failed' | 'no_audio' | 'skipped' | 'interrupted'

type Slot = {
  key: string
  part: 1 | 2 | 3
  /** 等宽 label，如 PART 1 · 2 / 5 */
  label: string
  en: string
  cn: string
  limitSec: number
  isFollowUp: boolean
  seconds: number
  transcript: string
  audioUrl?: string
  status: SlotStatus
  /** 补录过（上限 1 次，随评分上送） */
  retried: boolean
}

const DRAFT_KEY = 'yanlianExamDraft'
const DRAFT_TTL = 24 * 60 * 60 * 1000

/* ---------------------------------------------------------------- 状态 */
const mode = ref<Mode>('mock')
const script = ref<ExamScript>(emptyScript())
const queue = ref<Slot[]>([])
const queueIndex = ref(0)
const phase = ref<Phase>('brief')
const errorText = ref('')
/**
 * 失败发生在哪一步。
 * 'load' = 题面没取到，重试要去重新取题；'evaluate' = 录音评不上分，重试要重新提交评分。
 * 之前两种情况共用一个「重试」按钮，题面挂了点重试还是在评分，不可能成功。
 */
const errorKind = ref<'load' | 'evaluate'>('evaluate')
const errorTitle = computed(() => (errorKind.value === 'load' ? '题目没有加载出来' : '评分没有完成'))
const errorHint = computed(() =>
  errorKind.value === 'load'
    ? '题面由服务端下发，加载失败通常是网络问题，重试一次即可。'
    : '录音已保存在本地，可以稍后重试。',
)
const hintText = ref('')
const showCn = ref(false)
const showNotes = ref(false)
const outline = ref<string[]>(['', '', '', ''])
const textMode = ref(false)
const textDraft = ref('')
const ttsSpeaking = ref(false)
const level = ref(0)
const elapsedMs = ref(0)
const prepLeft = ref(60)
const caption = ref('')
const analyzingNote = ref('')

/**
 * 激活闸（2026-12-02 起统一口径）。
 *
 * 以前这里是「额度闸」：免费 1 次诊断 + 2 次快练，用完才拦。
 * 现在没有任何免费试用，所以只剩一个状态：没激活 → 拦在开始之前。
 * 拦住的位置刻意留在「进考场之前」：让人认真说完 9 分钟再告诉他不行，
 * 是这一页最贵的一处浪费。
 */
const gateTitle = computed(() => '需要激活')
const gateLines = ['进入训练前需要先激活。', '输入激活码即可解锁全部功能，包括完整模考与单部分快练。']

const sbHeight = ref(0)
try {
  sbHeight.value = (uni.getSystemInfoSync() as { statusBarHeight?: number }).statusBarHeight || 0
} catch {
  sbHeight.value = 0
}
const sbStyle = computed(() => ({ height: `${sbHeight.value}px` }))

const current = computed<Slot | null>(() => queue.value[queueIndex.value] || null)
const isMock = computed(() => mode.value === 'mock')
const partNow = computed(() => current.value?.part ?? 1)
const elapsedSec = computed(() => Math.floor(elapsedMs.value / 1000))

const modeLabel = computed(() => (isMock.value ? 'FULL MOCK' : 'PART DRILL'))
const progressLabel = computed(() => current.value?.label || '')

/** Part 2 独白上限 2:00 */
const P2_SPEAK_SEC = 120
/** Part 2 准备 60s（全站唯一的倒计时，IA §4.3） */
const P2_PREP_SEC = 60

/* ---------------------------------------------------------------- 录音与计时 */
let capture: RecordingCapture | null = null
let chain: Promise<void> = Promise.resolve()
let sessionId = ''
let ticker: ReturnType<typeof setInterval> | null = null
let startedAt = 0
let prepStartedAt = 0
let silentSec = 0
let peakLevel = 0
let nudged = false
let finishing = false
let pendingTimers: ReturnType<typeof setTimeout>[] = []
let speech: SpeechPlayer | null = null
/**
 * 已完成的录音会话，按 Part 归属。
 * 评分时把这些 session_id 交给后端，由后端拉取词级时间戳自行计算语速/停顿——
 * 客观测量必须留在服务端，前端只负责告诉它「哪几段录音、各属哪个 Part」。
 */
let recordedSessions: SessionPartInput[] = []
/** Part 2 实际用掉的准备时间（秒）。真实准备时长会影响流利度判断的解释。 */
let prepSecUsed: number | null = null

const later = (fn: () => void, ms: number) => {
  const id = setTimeout(() => {
    pendingTimers = pendingTimers.filter((item) => item !== id)
    fn()
  }, ms)
  pendingTimers.push(id)
}

const clearTimers = () => {
  pendingTimers.forEach((id) => clearTimeout(id))
  pendingTimers = []
}

const stopTicker = () => {
  if (ticker) clearInterval(ticker)
  ticker = null
}

const getSpeech = (): SpeechPlayer => {
  if (!speech) {
    speech = new SpeechPlayer({
      onSpeakingChange: (speaking) => (ttsSpeaking.value = speaking),
    })
  }
  return speech
}

/* ---------------------------------------------------------------- 队列 */
const makeSlot = (
  part: 1 | 2 | 3,
  id: string,
  label: string,
  en: string,
  cn: string,
  limitSec: number,
  isFollowUp = false,
): Slot => ({
  key: id,
  part,
  label,
  en,
  cn,
  limitSec,
  isFollowUp,
  seconds: 0,
  transcript: '',
  status: 'pending',
  retried: false,
})

const buildQueue = (src: ExamScript, m: Mode): Slot[] => {
  const out: Slot[] = []
  const pushQuestions = (part: 1 | 3, items: ExamScript['part1']) => {
    items.forEach((q, index) => {
      out.push(makeSlot(part, q.id, `PART ${part} · ${index + 1} / ${items.length}`, q.en, q.cn, q.limitSec))
      if (q.followUp) {
        out.push(makeSlot(part, `${q.id}_f`, `PART ${part} · 追问`, q.followUp, '', q.limitSec, true))
      }
    })
  }

  if (m === 'mock' || m === 'drill_p1') pushQuestions(1, src.part1)
  if (m === 'mock' || m === 'drill_p2') {
    out.push(
      makeSlot(2, 'p2', 'PART 2 · CUE CARD', src.part2.title, src.part2.cn, src.speakSec || P2_SPEAK_SEC),
    )
  }
  if (m === 'mock' || m === 'drill_p3') pushQuestions(3, src.part3)

  // 题干预热：神经语音一次合成要 2–4 秒，提前合成好，用户点播放时后端命中缓存。
  //
  // 预热必须与播放同档，否则后端 (text, level) 缓存键不命中，冷启动照样等 2–4 秒；
  // 走 warm() 而不是自己拼 level，档位只存在播放器里，外面想传错都传不了。
  //
  // 整场全热，不要截成前 4 条：mock 队列的顺序是 Part 1 四题 → Part 2 的 cue card
  // → Part 3 三题，cue card 正好排在第 5 个，而它是全场最长、合成最慢、用户会盯着
  // 等出声的那一条。截前 4 条恰好把它漏在外面——省下的请求是最不值钱的，漏掉的是最贵的。
  getSpeech().warm(out.map((slot) => slot.en))
  return out
}

/* ---------------------------------------------------------------- 题面 / 播报 */
const speakPrompt = () => {
  const slot = current.value
  if (!slot) return
  const player = getSpeech()
  player.interrupt()
  player.enqueue(slot.en)
  // TTS 播完 300ms 自动进入作答（IA §4.1 M2）；播报失败静默降级，1s 后照样进
  // 远端合成要 2–4 秒（预热命中则几乎无感），所以这里加一个硬上限：
  // 合成接口卡死时不能让考生一直盯着题面等。
  const startedAt = Date.now()
  const wait = () => {
    if (player.speaking && Date.now() - startedAt < 15000) {
      later(wait, 200)
      return
    }
    later(() => {
      if (phase.value === 'prompt' && current.value?.key === slot.key) enterAnswer()
    }, 300)
  }
  later(wait, 300)
}

const skipPrompt = () => {
  clearTimers()
  getSpeech().interrupt()
  enterAnswer()
}

/* ---------------------------------------------------------------- 进入各阶段 */
const enterPrompt = () => {
  phase.value = 'prompt'
  showCn.value = false
  hintText.value = ''
  if (current.value?.part === 2) return // cue card 不自动播报，由「开始准备」驱动
  speakPrompt()
}

const enterPrep = () => {
  phase.value = 'prep'
  const prepSec = script.value.prepSec || P2_PREP_SEC
  prepLeft.value = prepSec
  prepStartedAt = Date.now()
  caption.value = ''
  stopTicker()
  // 切后台计时继续（真实考场不停）：用时间戳算，不靠累加
  ticker = setInterval(() => {
    const left = prepSec - Math.floor((Date.now() - prepStartedAt) / 1000)
    prepLeft.value = Math.max(0, left)
    caption.value = left <= 10 ? '还剩 10 秒' : left <= 30 ? '还剩 30 秒' : ''
    if (left <= 0) {
      stopTicker()
      // 60s 到 → 自动进入独白（M7）
      caption.value = ''
      enterAnswer()
    }
  }, 200)
}

const enterAnswer = () => {
  phase.value = 'live'
  hintText.value = ''
  caption.value = ''
  elapsedMs.value = 0
  // Part 2 的准备时长如实记录：跳过准备和用满 60 秒，对流利度的解释不一样
  if (current.value?.part === 2) {
    prepSecUsed = prepStartedAt ? Math.round((Date.now() - prepStartedAt) / 1000) : 0
  }
  prepStartedAt = 0
  silentSec = 0
  peakLevel = 0
  nudged = false
  finishing = false
  textDraft.value = current.value?.transcript || ''
  startedAt = Date.now()

  if (textMode.value) {
    startTicker()
    return
  }
  void startCapture()
}

const startTicker = () => {
  stopTicker()
  ticker = setInterval(() => {
    const slot = current.value
    if (!slot) return
    elapsedMs.value = Date.now() - startedAt
    const used = Math.floor(elapsedMs.value / 1000)
    const limit = slot.limitSec

    if (used >= limit) {
      caption.value = '时间到'
      void finishAnswer('timeup')
      return
    }
    // 静默判定：录音中才有意义
    if (!textMode.value) {
      if (level.value < 0.03) silentSec += 1
      else silentSec = 0
      peakLevel = Math.max(peakLevel, level.value)
      const neverHeard = peakLevel < 0.03
      if (slot.part === 2) {
        if (silentSec >= 8 && !nudged) {
          nudged = true
          hintText.value = `还有 ${fmtClock(Math.max(0, limit - used))}，可以继续`
        }
      } else if (neverHeard && silentSec >= 10) {
        hintText.value = '没有听到声音，请检查麦克风'
      }
    }
  }, 1000)
}

const startCapture = async () => {
  try {
    // 必须走 /ielts/asr/session（英文模型）。/practice 那条是中文模型，
    // 用它识别英文会得到同音汉字，报告再准用户也不会信。
    const session = await ieltsApi.createSession()
    sessionId = session.session_id
  } catch (error) {
    if (handleScopeError(error)) return
    if (handleActivationError(error)) return
    errorText.value = `识别服务未就绪：${(error as Error).message}`
    hintText.value = errorText.value
    phase.value = 'error'
    return
  }

  try {
    capture = new RecordingCapture({
      onChunk: (pcm) => enqueueChunk(pcm),
      onLevel: (value) => (level.value = value),
    })
    await capture.start()
    startTicker()
  } catch (error) {
    capture = null
    stopTicker()
    errorText.value = (error as Error).message || '麦克风启动失败'
    phase.value = 'mic_denied'
  }
}

const enqueueChunk = (pcm: ArrayBuffer) => {
  if (!sessionId) return
  const base64 = arrayBufferToBase64(pcm)
  const sid = sessionId
  chain = chain
    .then(async () => {
      await ieltsApi.feedChunk(sid, base64)
    })
    .catch(() => {
      /* 单块失败不影响整体，结束时以最终结果为准 */
    })
}

const stopCapture = async () => {
  stopTicker()
  if (!capture) return
  const active = capture
  capture = null
  try {
    await active.stop()
  } catch {
    /* 关闭异常不影响已采集数据 */
  }
  elapsedMs.value = Math.max(elapsedMs.value, Math.round(active.duration * 1000))
  try {
    await chain
  } catch {
    /* 忽略 */
  }
}

/* ---------------------------------------------------------------- 收尾 */
const finalizeSlot = async (slot: Slot) => {
  slot.seconds = Math.round(elapsedMs.value / 1000)

  if (textMode.value) {
    const text = textDraft.value.trim()
    slot.transcript = text
    slot.status = text ? 'ok' : 'no_audio'
    return
  }

  const sid = sessionId
  sessionId = ''
  if (!sid) {
    slot.status = slot.transcript ? 'ok' : 'no_audio'
    return
  }
  try {
    const res = await ieltsApi.finishSession(sid)
    slot.transcript = res.transcript || ''
    slot.audioUrl = res.audio_url || undefined
    slot.status = slot.transcript ? 'ok' : slot.seconds < 2 ? 'no_audio' : 'asr_failed'
    if (slot.transcript) {
      // 记下这次会话，评分时交给后端算客观指标。
      // 不做标点补全：中文标点模型会给英文句子插句号，反而把转写搞脏。
      recordedSessions.push({ session_id: sid, part: slot.part })
    }
  } catch (error) {
    if (handleScopeError(error)) return
    if (handleActivationError(error)) return
    // 转写失败不阻塞流程（IA §4.1 M4）：标记后继续下一题，可在校对页补录 1 次
    slot.status = 'asr_failed'
  }
}

const finishAnswer = async (reason: 'manual' | 'timeup' | 'silence' | 'interrupt') => {
  if (finishing) return
  finishing = true
  stopTicker()
  const slot = current.value
  if (!slot) {
    finishing = false
    return
  }

  if (reason === 'timeup') {
    // §4.3 到点：数字停止 + 一行 caption「时间到」，1.2s 后转场。不震动、不蜂鸣
    caption.value = '时间到'
    await new Promise<void>((resolve) => later(resolve, 1200))
  }

  await stopCapture()
  await finalizeSlot(slot)
  finishing = false

  if (reason === 'interrupt') {
    slot.status = slot.status === 'ok' ? 'interrupted' : slot.status
    return
  }
  advance()
}

const advance = () => {
  caption.value = ''
  hintText.value = ''
  const nextIndex = queueIndex.value + 1
  if (nextIndex >= queue.value.length) {
    phase.value = 'review'
    return
  }
  const prev = current.value
  queueIndex.value = nextIndex
  const next = queue.value[nextIndex]
  // Part 1 → Part 3 之间插入过渡（M8），只在完整模考出现
  if (prev && prev.part !== next.part && prev.part < next.part && isMock.value && next.part === 3) {
    phase.value = 'bridge'
    getSpeech().interrupt()
    getSpeech().enqueue('接下来是 Part 3，我会就刚才的话题追问几个问题。')
    return
  }
  enterPrompt()
}

const continueBridge = () => {
  getSpeech().interrupt()
  enterPrompt()
}

/* ---------------------------------------------------------------- 校对 */
const wordCount = (text: string) => {
  const clean = text.trim()
  if (!clean) return 0
  return clean.split(/\s+/).filter(Boolean).length
}

const tooShortCount = computed(() => queue.value.filter((slot) => wordCount(slot.transcript) < 10).length)
const allTooShort = computed(() => queue.value.length > 0 && tooShortCount.value === queue.value.length)
const reviewMeta = computed(() => {
  const totalWords = queue.value.reduce((sum, slot) => sum + wordCount(slot.transcript), 0)
  return `已提交 ${queue.value.filter((slot) => slot.transcript).length} 段 · 共 ${totalWords} 词`
})

const canRetry = (slot: Slot) =>
  (slot.status === 'asr_failed' || slot.status === 'no_audio' || slot.status === 'interrupted') && !slot.retried

const retrySlot = (slot: Slot) => {
  const index = queue.value.findIndex((item) => item.key === slot.key)
  if (index < 0) return
  slot.retried = true
  slot.transcript = ''
  slot.status = 'pending'
  queueIndex.value = index
  textDraft.value = ''
  enterAnswer()
}


/* ---------------------------------------------------------------- 生成成绩单 */
const combinedTranscript = () => queue.value.map((slot) => slot.transcript.trim()).filter(Boolean).join('\n')

/** 所有作答的总秒数。后端在拿不到词级时间戳时用它兜底算语速。 */
const totalSeconds = () => queue.value.reduce((sum, slot) => sum + (slot.seconds || 0), 0)

const generate = async () => {
  if (allTooShort.value) return
  phase.value = 'analyzing'
  analyzingNote.value = ''
  stopTicker()
  getSpeech().interrupt()
  const startedAnalyze = Date.now()
  const noteTimer = setInterval(() => {
    if (Date.now() - startedAnalyze > 25000) analyzingNote.value = '逐句批改比较慢，请稍等'
  }, 1000)

  try {
    const result = await ieltsApi.evaluate({
      mode: mode.value,
      // 报告顶部那一行「这次练的是哪道题」就是它。逐模式取：
      // Part 2/模考的题面在 cue card 标题上，Part 1/3 在 topic / 首条问题上，
      // 以前一律取 part2.title，Part 1 的报告里就退化成 script id 这种 slug。
      topic: script.value.topic || script.value.part2.title || script.value.id,
      script_id: script.value.id || undefined,
      question_context: queue.value
        .filter((slot) => slot.status === 'ok')
        .flatMap((slot) => [
          `Part ${slot.part}: ${slot.en}`,
          ...(slot.part === 2 && !slot.isFollowUp ? script.value.cue_card || [] : []),
        ]),
      sessions: recordedSessions,
      // 始终以页面上的最终文本为准：校对步骤允许用户改错字，
      // 改了却还按原始识别结果评分，用户会觉得「我的修改没生效」。
      // 客观指标仍由后端用 session 里的词级时间戳算，不受这段文本影响。
      transcript: combinedTranscript(),
      duration_sec: totalSeconds(),
      prep_sec_used: prepSecUsed ?? undefined,
      text_mode: textMode.value,
      save: true,
    })
    clearInterval(noteTimer)
    // 评分成功 = 这次练习真正完成（运营看板完成率用）
    trackEvent('complete')
    uni.setStorageSync(REPORT_CACHE_KEY, result.report)
    // 报告页据此区分 ESTIMATED BAND / PART 2 · ESTIMATE（IA §15 禁止单 Part 冒充总分）
    uni.setStorageSync('yanlianExamMode', mode.value)
    try {
      uni.removeStorageSync(DRAFT_KEY)
    } catch {
      /* 忽略 */
    }
    uni.redirectTo({ url: '/pages/report/report' })
  } catch (error) {
    clearInterval(noteTimer)
    if (handleScopeError(error)) return
    if (handleActivationError(error)) return
    phase.value = 'error'
    errorKind.value = 'evaluate'
    errorText.value = (error as Error).message || '评分失败，请重试'
  }
}

/* ---------------------------------------------------------------- 异常 */
const reloadScript = async () => {
  phase.value = 'brief'
  errorText.value = ''
  try {
    script.value = await fetchExamScript(mode.value, requestedScriptId)
    queue.value = buildQueue(script.value, mode.value)
    queueIndex.value = 0
    phase.value = 'brief'
  } catch (error) {
    if (handleScopeError(error)) return
    if (handleActivationError(error)) return
    phase.value = 'error'
    errorKind.value = 'load'
    errorText.value = `题目加载失败：${(error as Error).message || '请检查网络后重试'}`
  }
}

/** 失败页的「重试」按失败类型分流：题面没取到就重新取题，评分失败才重新评分 */
const retryFailed = () => {
  if (errorKind.value === 'load') void reloadScript()
  else void generate()
}

const onMicDeniedRetry = () => {
  phase.value = 'live'
  void startCapture()
}

const onMicDeniedText = () => {
  textMode.value = true
  phase.value = 'live'
  startTicker()
  uni.showToast({ title: '本次为文字作答', icon: 'none' })
}

/**
 * 收尾运行时资源。每一步单独 try：
 * 任何一个环节抛错都不能挡住「离开」——用户点了回首页却原地不动，
 * 是这个页面最难排查的故障（没有任何提示，看起来就是卡死）。
 */
const cleanupRuntime = () => {
  try {
    stopTicker()
  } catch {
    /* 忽略 */
  }
  try {
    clearTimers()
  } catch {
    /* 忽略 */
  }
  try {
    capture?.stop()
  } catch {
    /* 忽略 */
  }
  capture = null
  try {
    getSpeech().interrupt()
  } catch {
    /* 忽略：H5 上语音播放在没有 AudioContext 时会抛 */
  }
}

const goHome = () => {
  cleanupRuntime()
  // 一律 reLaunch，不用 navigateBack：
  // 从题库、报告页（redirectTo 过来的）进入时页面栈可能只有一层，
  // navigateBack 会静默失败，用户就永远留在这一页。
  uni.reLaunch({ url: '/pages/index/index' })
}

const leaveWithoutSaving = () => goHome()

const saveDraft = () => {
  try {
    uni.setStorageSync(DRAFT_KEY, {
      mode: mode.value,
      scriptId: script.value.id,
      script: script.value,
      queue: queue.value,
      queueIndex: queueIndex.value,
      textMode: textMode.value,
      savedAt: Date.now(),
    })
  } catch {
    /* storage 满了也不影响离开 */
  }
}

const askLeave = () => {
  const started = queue.value.some((slot) => slot.status !== 'pending')
  // 还没开始 / 已经失败：没有值得挽留的东西，直接走
  if (!started || phase.value === 'error') {
    leaveWithoutSaving()
    return
  }
  uni.showModal({
    title: '要离开吗？',
    content: '已完成的 Part 会保存，24 小时内可以继续。',
    // 按钮语义必须是「确定 = 离开」。
    // 之前是「确定 = 继续练习」，用户想退出时自然会点确定，结果什么也没发生，
    // 看起来就是「点了返回没反应、卡死在考场里」。
    confirmText: '离开',
    cancelText: '继续练习',
    success: (res) => {
      if (!res.confirm) return
      saveDraft()
      leaveWithoutSaving()
    },
  })
}

const goBack = () => askLeave()

/* ---------------------------------------------------------------- 切后台（E5） */
onHide(() => {
  if (phase.value === 'live' && !textMode.value) {
    // 录音自动暂停 + 断点：先收尾，回前台允许重录当前这一题
    void finishAnswer('interrupt')
  }
})

/* ---------------------------------------------------------------- 进入页面 */
const applyDraft = (draft: any): boolean => {
  if (!draft || typeof draft !== 'object') return false
  if (Date.now() - Number(draft.savedAt || 0) > DRAFT_TTL) return false
  if (String(draft.mode || '') !== mode.value) return false
  if (!Array.isArray(draft.queue) || !draft.queue.length) return false
  script.value = draft.script && typeof draft.script === 'object' ? draft.script : emptyScript()
  queue.value = draft.queue as Slot[]
  queueIndex.value = Math.min(Number(draft.queueIndex || 0), queue.value.length - 1)
  textMode.value = !!draft.textMode
  phase.value = queue.value[queueIndex.value].status === 'pending' ? 'prompt' : 'live'
  return true
}

/** 进页面时带的 script 参数，题面加载失败后重试要用它再取一次同一道题 */
let requestedScriptId: string | undefined

/**
 * 进考场前的激活预检。返回 true 表示已拦下（页面切到闸门）。
 *
 * 判断依据只有后端 `/ielts/quota` 的 `unlimited`：已激活 = 不限次数，
 * 未激活 = 恒为 0 次（没有任何免费试用，所以不需要再区分 mock / 快练）。
 *
 * 读不到状态一律放行：网络抖一下就把付费用户挡在门外，比让未激活用户
 * 多走一步更糟——后端 `/ielts/evaluate` 的 403 会兜住。
 */
const checkAccess = async (): Promise<boolean> => {
  let snapshot: QuotaSnapshot | null = null
  try {
    snapshot = await ieltsApi.quota()
  } catch {
    return false
  }
  if (!snapshot || snapshot.unlimited) return false

  phase.value = 'quota'
  return true
}

/** 闸门上的「去激活」：带 from=gate，激活成功后激活页会自动把人送回上一页 */
const goActivate = () => uni.navigateTo({ url: '/pages/activate/activate?from=gate' })

onLoad(async (options: any) => {
  const raw = String(options?.mode || '')
  if (raw === 'drill_p1' || raw === 'drill_p2' || raw === 'drill_p3') mode.value = raw
  else mode.value = 'mock'

  // 先查激活状态再取题面：没激活连题都不用给人看，否则「看到题面却进不去」更难受
  if (await checkAccess()) return

  // 题面一律向后端要。失败就明确报错——题面是内容资产，
  // 前端兜底一份内置题目等于把题库偷偷搬回代码里，发版才能换题。
  requestedScriptId = String(options?.script || '') || undefined
  phase.value = 'brief'
  try {
    script.value = await fetchExamScript(mode.value, requestedScriptId)
  } catch (error) {
    if (handleScopeError(error)) return
    if (handleActivationError(error)) return
    phase.value = 'error'
    errorKind.value = 'load'
    errorText.value = `题目加载失败：${(error as Error).message || '请检查网络后重试'}`
    return
  }

  let draft: any = null
  try {
    draft = uni.getStorageSync(DRAFT_KEY)
  } catch {
    draft = null
  }
  if (draft && Date.now() - Number(draft.savedAt || 0) <= DRAFT_TTL && String(draft.mode || '') === mode.value) {
    uni.showModal({
      title: '继续上次的模考？',
      content: '上次做到一半，可以接着来。',
      confirmText: '继续',
      cancelText: '重新开始',
      success: (res) => {
        if (res.confirm && applyDraft(draft)) {
          if (phase.value === 'prompt') enterPrompt()
          return
        }
        try {
          uni.removeStorageSync(DRAFT_KEY)
        } catch {
          /* 忽略 */
        }
        queue.value = buildQueue(script.value, mode.value)
        queueIndex.value = 0
        phase.value = 'brief'
      },
    })
    return
  }
  queue.value = buildQueue(script.value, mode.value)
  queueIndex.value = 0
  phase.value = 'brief'
})

onBackPress(() => {
  // 须知页、额度闸门和失败页没有需要挽留的内容，放行系统返回，
  // 否则浏览器/安卓返回键会被永久吞掉（H5 上表现为「怎么退都退不出去」）。
  if (phase.value === 'brief' || phase.value === 'quota' || phase.value === 'error') return false
  askLeave()
  return true
})

onUnload(() => {
  stopTicker()
  clearTimers()
  capture?.stop()
  capture = null
  speech?.dispose()
  speech = null
})

/* ---------------------------------------------------------------- 波形 */
const BARS = [0.32, 0.5, 0.4, 0.68, 0.55, 0.82, 0.62, 0.95, 0.72, 0.86, 0.6, 0.9, 0.74, 1, 0.66, 0.84, 0.52, 0.7, 0.44, 0.6, 0.36, 0.48]
const bars = computed(() => {
  const boost = 0.35 + level.value * 0.9
  return BARS.map((value) => Math.max(0.12, Math.min(1, value * boost)))
})

/* ---------------------------------------------------------------- 要点输入 */
const outlineTotal = computed(() => outline.value.reduce((sum, line) => sum + line.length, 0))
const onOutlineInput = (index: number, event: any) => {
  const raw = String(event?.detail?.value || '').slice(0, 30)
  const others = outline.value.reduce((sum, line, i) => (i === index ? sum : sum + line.length), 0)
  const room = Math.max(0, 60 - others)
  const next = outline.value.slice()
  next[index] = raw.slice(0, room)
  outline.value = next
}
const notesText = computed(() => outline.value.filter(Boolean))

/* ---------------------------------------------------------------- 文案 */
/**
 * 各 Part 的实际作答秒数（按当前队列求和）。
 *
 * 为什么不能写死：题库会变，mock 每族取几组也会变。写死「约 12 分钟」的那一版，
 * 实际只有 4×45 + 120 + 3×60 = 8 分钟作答（含 1 分钟准备 9 分钟）——
 * 对着用户承诺一个比真实长出三分之一的时长，和报告标题写成错的 Part 一样，
 * 属于「UI 上写着的东西和数据对不上」。
 */
const partSeconds = computed(() => {
  const sum = new Map<number, number>()
  for (const slot of queue.value) {
    sum.set(slot.part, (sum.get(slot.part) || 0) + (slot.limitSec || 0))
  }
  return sum
})

/** 一分钟以下的四舍五入会得到 0，至少要 1 分钟 */
const toMin = (sec: number) => Math.max(1, Math.round(sec / 60))

/** 整场时长 = 各 Part 作答 + Part 2 的准备时间 */
const mockMinutes = computed(() => {
  let total = 0
  partSeconds.value.forEach((sec) => {
    total += sec
  })
  if (partSeconds.value.has(2)) total += script.value?.prepSec || P2_PREP_SEC
  return Math.max(1, Math.round(total / 60))
})

/**
 * 开考页的说明行。
 * 快练要按实际 Part 说 —— 之前不分 Part 一律写「1 分钟准备，2 分钟独白」，
 * 进来做 Part 1 的人会以为自己走错了页面。
 */
const briefLines = computed(() => {
  if (isMock.value) {
    const prepMin = toMin(script.value?.prepSec || P2_PREP_SEC)
    const lines: string[] = []
    const p1 = partSeconds.value.get(1) || 0
    const p2 = partSeconds.value.get(2) || 0
    const p3 = partSeconds.value.get(3) || 0
    if (p1) lines.push(`Part 1 问答（约 ${toMin(p1)} 分钟）`)
    if (p2) lines.push(`Part 2 独白（${toMin(p2 + prepMin * 60)} 分钟，含 ${prepMin} 分钟准备）`)
    if (p3) lines.push(`Part 3 讨论（约 ${toMin(p3)} 分钟）`)
    return lines.length ? lines : ['准备好后可以随时开始', '中途不建议中断']
  }
  const first = queue.value[0]
  if (!first) return ['准备好后可以随时开始', '中途不建议中断']
  if (first.part === 2) {
    return ['1 分钟准备，2 分钟独白', '准备好后可以随时开始', '中途不建议中断']
  }
  const label = first.part === 3 ? 'Part 3 深入讨论' : 'Part 1 问答'
  return [
    `${label} · ${queue.value.length} 个问题`,
    `每题约 ${Math.round(first.limitSec)} 秒作答`,
    '中途不建议中断',
  ]
})

const statusText = computed(() => {
  if (phase.value !== 'live') return ''
  if (textMode.value) return '文字作答中'
  return '正在聆听'
})
</script>

<template>
  <view class="exam">
    <view :style="sbStyle" />

    <!-- 导航：左 ‹ + 等宽进度。考场里不显示可点的"退出"，返回走挽留 -->
    <view class="nav">
      <view class="nav__back" hover-class="nav__back--pressed" :hover-stay-time="80" @click="goBack">
        <view class="nav__chevron" />
      </view>
      <view class="nav__title">
        <text class="nav__label">{{ modeLabel }}</text>
        <text class="nav__cn">{{ progressLabel || '雅思口语' }}</text>
      </view>
      <view class="nav__space" />
    </view>

    <!-- ============================ M1 考场须知 ============================ -->
    <view v-if="phase === 'brief'" class="brief">
      <text class="brief__label">IELTS SPEAKING · {{ modeLabel }}</text>
      <text class="brief__title">{{ isMock ? '完整模考' : '单 Part 快练' }}</text>
      <view class="brief__lines">
        <text v-for="line in briefLines" :key="line" class="brief__line">{{ line }}</text>
      </view>
      <text class="brief__note">{{ isMock ? `全程约 ${mockMinutes} 分钟 · ${queue.length} 题，中途不建议中断。` : '随时可以开始，准备好再按。' }}</text>

      <view class="brief__cta">
        <yl-button kind="primary" block @press="enterPrompt">开始</yl-button>
      </view>
    </view>

    <!-- ==================== 额度闸门：进入前拦住，不是练完才 403 ==================== -->
    <view v-else-if="phase === 'quota'" class="gate">
      <text class="gate__label">IELTS SPEAKING · {{ modeLabel }}</text>
      <text class="gate__title">{{ gateTitle }}</text>
      <view class="gate__lines">
        <text v-for="line in gateLines" :key="line" class="gate__line">{{ line }}</text>
      </view>
      <view class="gate__cta">
        <yl-button kind="primary" block @press="goActivate">去激活</yl-button>
        <view class="gate__gap" />
        <yl-button kind="text" block @press="leaveWithoutSaving">先回首页</yl-button>
      </view>
    </view>

    <!-- ============================ M5 Part 2 题面 ============================ -->
    <view v-else-if="phase === 'prompt' && partNow === 2" class="prompt">
      <text class="prompt__label">{{ progressLabel }}</text>
      <view class="cue">
        <text class="cue__title">{{ script.part2.title }}</text>
        <text class="cue__lead">You should say:</text>
        <text v-for="(bullet, index) in script.part2.bullets" :key="index" class="cue__bullet">· {{ bullet }}</text>
        <text class="cue__closing">{{ script.part2.closing }}</text>
      </view>
      <view v-if="script.part2.cn" class="prompt__cn">
        <text class="prompt__cn-toggle" @click="showCn = !showCn">{{ showCn ? '收起中文' : '查看中文' }}</text>
        <text v-if="showCn" class="prompt__cn-text">{{ script.part2.cn }}</text>
      </view>
      <view class="prompt__cta">
        <yl-button kind="primary" block @press="enterPrep">开始准备</yl-button>
      </view>
    </view>

    <!-- ============================ M2 / M9 题面 ============================ -->
    <view v-else-if="phase === 'prompt'" class="prompt">
      <text class="prompt__label">{{ progressLabel }}</text>
      <yl-quote :text="current?.en || ''" />
      <view v-if="current?.cn" class="prompt__cn">
        <text class="prompt__cn-toggle" @click="showCn = !showCn">{{ showCn ? '收起中文' : '查看中文' }}</text>
        <text v-if="showCn" class="prompt__cn-text">{{ current.cn }}</text>
      </view>
      <text class="prompt__meta">{{ ttsSpeaking ? '考官正在提问' : ' ' }}</text>
      <view class="prompt__cta">
        <yl-button kind="secondary" block @press="skipPrompt">直接回答</yl-button>
      </view>
    </view>

    <!-- ============================ M6 Part 2 准备 60s ============================ -->
    <view v-else-if="phase === 'prep'" class="prep">
      <text class="prep__label">PART 2 · PREPARATION</text>
      <timer :seconds="prepLeft" :caption="caption" />
      <text class="prep__hint">可以用下面四行记要点，不用写完整句子。</text>

      <view class="notes">
        <view v-for="(line, index) in outline" :key="index" class="notes__row">
          <input
            class="notes__input"
            :value="line"
            :maxlength="30"
            placeholder=" "
            @input="onOutlineInput(index, $event)"
          />
          <view class="notes__rule" />
        </view>
      </view>
      <text class="notes__count">{{ outlineTotal }} / 60</text>

      <view class="prep__cta">
        <yl-button kind="secondary" block @press="enterAnswer">开始独白</yl-button>
      </view>
    </view>

    <!-- ============================ M3 / M7 / M9 作答 ============================ -->
    <view v-else-if="phase === 'live'" class="live">
      <text class="live__label">{{ progressLabel }}</text>
      <timer :seconds="elapsedSec" :caption="caption" />

      <!-- 上限刻度：满格一条发丝线 + 等宽上限值，不用百分比文字 -->
      <view class="live__limit">
        <view class="live__limit-rule" />
        <text class="live__limit-text">{{ fmtClock(current?.limitSec || 0) }}</text>
      </view>

      <view v-if="!textMode" class="wave">
        <view v-for="(h, index) in bars" :key="index" class="wave__bar" :style="{ height: h * 100 + '%' }" />
      </view>

      <view v-if="textMode" class="textbox">
        <textarea
          v-model="textDraft"
          class="textbox__area"
          placeholder="把你想说的写下来，说完再点完成。"
          :maxlength="2000"
        />
      </view>

      <view class="live__status">
        <view class="live__dot" />
        <text class="live__status-text">{{ statusText }}</text>
      </view>

      <text v-if="hintText" class="live__hint">{{ hintText }}</text>

      <!-- 要点：默认收起，展开后不遮挡计时（放在计时块下方） -->
      <view v-if="partNow === 2 && notesText.length" class="live__notes">
        <text class="live__notes-toggle" @click="showNotes = !showNotes">
          {{ showNotes ? '收起要点' : '查看要点' }}
        </text>
        <view v-if="showNotes" class="live__notes-card">
          <text v-for="(line, index) in notesText" :key="index" class="live__notes-line">{{ line }}</text>
        </view>
      </view>

      <view class="live__cta">
        <yl-button kind="primary" block @press="finishAnswer('manual')">
          {{ textMode ? '写完了' : '说完了' }}
        </yl-button>
      </view>
    </view>

    <!-- ============================ M8 Part 3 过渡 ============================ -->
    <view v-else-if="phase === 'bridge'" class="bridge">
      <text class="bridge__text">接下来是 Part 3，我会就刚才的话题追问几个问题。</text>
      <view class="bridge__cta">
        <yl-button kind="secondary" block @press="continueBridge">继续</yl-button>
      </view>
    </view>

    <!-- ============================ M10 转写校对 ============================ -->
    <view v-else-if="phase === 'review'" class="review">
      <text class="review__title">核对识别结果</text>
      <text class="review__note">只修正识别错误，不要补写没说过的话。</text>

      <view v-for="slot in queue" :key="slot.key" class="seg">
        <view class="seg__head">
          <text class="seg__label">{{ slot.label }}</text>
          <text class="seg__meta">{{ wordCount(slot.transcript) }} 词 · {{ fmtClock(slot.seconds) }}</text>
        </view>
        <textarea v-model="slot.transcript" class="seg__area" :maxlength="3000" />
        <view class="seg__foot">
          <text v-if="slot.retried" class="seg__flag">已补录 1 次</text>
          <text v-if="wordCount(slot.transcript) < 10" class="seg__warn">内容过短，该题将不计入评估</text>
          <text v-if="canRetry(slot)" class="seg__retry" @click="retrySlot(slot)">重录这题</text>
          <text v-else-if="slot.status === 'skipped'" class="seg__flag">未作答</text>
        </view>
      </view>

      <text v-if="allTooShort" class="review__warn">全部内容都过短，先补几句再生成成绩单。</text>

      <view class="review__cta">
        <yl-button kind="primary" block :disabled="allTooShort" @press="generate">生成成绩单</yl-button>
      </view>
    </view>

    <!-- ============================ M11 等待 ============================ -->
    <view v-else-if="phase === 'analyzing'" class="analyzing">
      <view class="analyzing__dots">
        <view class="analyzing__dot" />
        <view class="analyzing__dot" />
        <view class="analyzing__dot" />
      </view>
      <text class="analyzing__text">正在评估，约 15 秒</text>
      <text class="analyzing__meta">{{ reviewMeta }}</text>
      <text v-if="analyzingNote" class="analyzing__note">{{ analyzingNote }}</text>
    </view>

    <!-- ============================ E1 麦克风被拒（整屏，不是 toast） ============================ -->
    <view v-else-if="phase === 'mic_denied'" class="denied">
      <text class="denied__title">需要麦克风权限</text>
      <text class="denied__text">{{ errorText }}</text>
      <text class="denied__hint">没有录音，这一题就无法测量语速与停顿，报告会缺少实测数据。</text>
      <view class="denied__cta">
        <yl-button kind="primary" block @press="onMicDeniedRetry">重新授权</yl-button>
        <view class="denied__gap" />
        <yl-button kind="secondary" block @press="onMicDeniedText">先用文字作答</yl-button>
      </view>
    </view>

    <!-- ============================ 失败页 ============================ -->
    <view v-else class="error">
      <text class="error__title">{{ errorTitle }}</text>
      <text class="error__text">{{ errorText }}</text>
      <text class="error__hint">{{ errorHint }}</text>
      <view class="error__cta">
        <yl-button kind="primary" block @press="retryFailed">重试</yl-button>
        <view class="error__gap" />
        <yl-button kind="text" block @press="leaveWithoutSaving">先回首页</yl-button>
      </view>
    </view>

    <view class="foot-gap" />
  </view>
</template>

<style lang="scss" scoped>
.exam {
  @include page-shell;
  padding-bottom: $sp-9;
}

/* ---------------- 导航 ---------------- */
.nav {
  display: flex;
  align-items: center;
  height: $nav-h;
  padding: 0 $page-x;
}

.nav__back {
  width: 72rpx;
  height: 72rpx;
  display: flex;
  align-items: center;
  justify-content: center;
  margin-left: -$sp-3;
}

.nav__back--pressed {
  background-color: $paper-200;
}

.nav__chevron {
  width: 18rpx;
  height: 18rpx;
  border-left: 1px solid $ink-900;
  border-bottom: 1px solid $ink-900;
  transform: rotate(45deg);
}

.nav__title {
  flex: 1;
  display: flex;
  align-items: baseline;
  margin-left: $sp-2;
}

.nav__label {
  @include label;
}

.nav__cn {
  margin-left: $sp-3;
  @include meta;
  color: $ink-500;
}

.nav__space {
  width: 180rpx; /* 给微信胶囊让位 */
}

/* ---------------- M1 须知 ---------------- */
/* 每个 phase 的主面板 = 一张白卡；左右 $page-x 由 padding 改成 margin，
   让卡片四周留出蓝底，而不是卡片贴到屏幕边。 */
.brief {
  margin: $page-top $page-x 0;
  padding: $sp-6;
  background: $paper-000;
  border-radius: $r-0;
  box-shadow: $shadow-card;
}

.brief__label {
  @include label;
  display: block;
}

.brief__title {
  display: block;
  margin-top: $sp-3;
  font-family: $font-cn;
  font-size: $fs-h2;
  font-weight: $fw-semibold;
  line-height: 1.4;
  color: $ink-900;
}

.brief__lines {
  margin-top: $sp-6;
}

.brief__line {
  display: block;
  @include prose($fs-body-sm);
  line-height: $lh-body;
  color: $ink-700;
  margin-bottom: $sp-2;
}

.brief__note {
  display: block;
  margin-top: $sp-4;
  font-family: $font-cn;
  font-size: $fs-caption;
  line-height: 1.55;
  color: $ink-500;
}

.brief__cta {
  margin-top: $sp-8;
}

/* ---------------- 额度闸门 ---------------- */
/* 与须知卡同一几何（白卡 + $r-0 + $shadow-card），因为它是须知页的替代态：
   同一个位置、同样的信息密度，只是主按钮从「开始」换成「去激活」。
   标题用「诊断需激活」——这是第三态文案，不用「余额不足」这类站内支付措辞。 */
.gate {
  margin: $page-top $page-x 0;
  padding: $sp-6;
  background: $paper-000;
  border-radius: $r-0;
  box-shadow: $shadow-card;
}

.gate__label {
  @include label;
  display: block;
}

.gate__title {
  display: block;
  margin-top: $sp-3;
  font-family: $font-cn;
  font-size: $fs-h2;
  font-weight: $fw-semibold;
  line-height: 1.4;
  color: $ink-900;
}

.gate__lines {
  margin-top: $sp-6;
}

.gate__line {
  display: block;
  @include prose($fs-body-sm);
  line-height: $lh-body;
  color: $ink-700;
  margin-bottom: $sp-2;
}

.gate__cta {
  margin-top: $sp-8;
}

/* ---------------- 题面 ---------------- */
/* 面板卡片化。计时器（timer 组件）与录音按钮的规则不变：
   计时器仍恒定 400 / ink-900 / 139rpx 高，录音按钮仍是全站唯一的圆形主按钮。 */
.prompt {
  margin: $sp-5 $page-x 0;
  padding: $sp-6;
  background: $paper-000;
  border-radius: $r-0;
  box-shadow: $shadow-card;
  min-height: 60vh;
  display: flex;
  flex-direction: column;
}

.prompt__label {
  @include meta;
  text-transform: uppercase;
  letter-spacing: $ls-label;
  color: $ink-500;
  margin-bottom: $sp-4;
}

.cue {
  border-left: 3rpx solid $border-strong;
  padding-left: $sp-5;
}

.cue__title {
  display: block;
  @include prose($fs-body);
  font-weight: $fw-semibold;
  line-height: 1.6;
  max-width: $prose-max;
}

.cue__lead {
  display: block;
  margin-top: $sp-4;
  @include prose($fs-body-sm);
  color: $ink-700;
}

.cue__bullet {
  display: block;
  @include prose($fs-body-sm);
  color: $ink-700;
  margin-top: $sp-1;
}

.cue__closing {
  display: block;
  margin-top: $sp-4;
  @include prose($fs-body-sm);
  color: $ink-700;
}

.prompt__cn {
  margin-top: $sp-4;
}

.prompt__cn-toggle {
  @include meta;
  color: $ink-500;
  text-decoration: underline;
  text-underline-offset: 6rpx;
  text-decoration-thickness: 1px;
}

.prompt__cn-text {
  display: block;
  margin-top: $sp-3;
  @include prose($fs-body-sm);
  color: $ink-600;
}

.prompt__meta {
  display: block;
  margin-top: $sp-5;
  @include meta;
  color: $ink-500;
  min-height: 28rpx;
}

.prompt__cta {
  margin-top: auto;
  padding-top: $sp-8;
}

/* ---------------- Part 2 准备 ---------------- */
.prep {
  margin: $sp-5 $page-x 0;
  padding: $sp-6;
  background: $paper-000;
  border-radius: $r-0;
  box-shadow: $shadow-card;
}

.prep__label {
  @include meta;
  letter-spacing: $ls-label;
  color: $ink-500;
  margin-bottom: $sp-4;
}

.prep__hint {
  display: block;
  margin-top: $sp-5;
  font-family: $font-cn;
  font-size: $fs-caption;
  line-height: 1.55;
  color: $ink-500;
}

.notes {
  margin-top: $sp-4;
}

.notes__row {
  padding-top: $sp-4;
}

.notes__input {
  font-family: $font-cn;
  font-size: $fs-body-sm;
  line-height: 1.6;
  color: $ink-900;
  height: 48rpx;
}

.notes__rule {
  @include hairline($border-marker);
  width: 100%;
}

.notes__count {
  display: block;
  margin-top: $sp-3;
  @include meta;
  color: $ink-500;
}

.prep__cta {
  margin-top: $sp-7;
}

/* ---------------- 作答 ---------------- */
/* 答题区面板。录音中的朱砂圆点（.live__dot）与波形条保持原样：
   它们已经在白卡上，不需要额外描边或圆角。 */
.live {
  margin: $sp-5 $page-x 0;
  padding: $sp-6;
  background: $paper-000;
  border-radius: $r-0;
  box-shadow: $shadow-card;
  display: flex;
  flex-direction: column;
  align-items: center;
}

.live__label {
  @include meta;
  letter-spacing: $ls-label;
  color: $ink-500;
  margin-bottom: $sp-5;
}

.live__limit {
  width: 100%;
  margin-top: $sp-4;
}

.live__limit-rule {
  @include hairline($border-marker);
}

.live__limit-text {
  display: block;
  margin-top: $sp-1;
  @include meta;
  color: $ink-500;
  text-align: right;
}

.wave {
  width: 100%;
  height: 96rpx;
  margin-top: $sp-6;
  display: flex;
  align-items: center;
  justify-content: space-between;
}

.wave__bar {
  width: 1px;
  flex-shrink: 0;
  margin-right: 8rpx;
  background-color: $ink-700;
  /* ⚠ 有意豁免 hairline-v：波形条高度由内联 style 按实时音量设置，
     mixin 会强制写入 height:$h 把它覆盖掉。此处只借用「1px 盒 + scaleX(.5)」绘制方式。
     审计口径：手写 scaleX(.5) 全项目仅此一处，且必须有本注释——
     这是具名豁免，不是计数豁免。 */
  transform: scaleX(0.5);
  transform-origin: 50% 50%;
}

.wave__bar:last-child {
  margin-right: 0;
}

.textbox {
  width: 100%;
  margin-top: $sp-6;
}

.textbox__area {
  width: 100%;
  height: 260rpx;
  font-family: $font-cn;
  font-size: $fs-body-sm;
  line-height: $lh-body;
  color: $ink-900;
  background-color: $paper-050;
  /* 输入框圆角走 $r-2（控件半径），不是卡片半径，也不写死 24rpx */
  border-radius: $r-2;
  padding: $sp-3;
}

.live__status {
  display: flex;
  align-items: center;
  margin-top: $sp-4;
}

.live__dot {
  width: 10rpx;
  height: 10rpx;
  border-radius: $r-full;
  background-color: $accent-500; /* 录音中是朱砂白名单内的用途 */
  margin-right: $sp-2;
}

.live__status-text {
  @include meta;
  color: $ink-600;
}

.live__hint {
  display: block;
  margin-top: $sp-3;
  font-family: $font-cn;
  font-size: $fs-caption;
  line-height: 1.55;
  color: $ink-600;
  text-align: center;
}

.live__notes {
  width: 100%;
  margin-top: $sp-5;
}

.live__notes-toggle {
  @include meta;
  color: $ink-500;
  text-decoration: underline;
  text-underline-offset: 6rpx;
  text-decoration-thickness: 1px;
}

.live__notes-card {
  margin-top: $sp-2;
  padding: $sp-3;
  background-color: $paper-050;
  /* 卡内的次级面（要点小抄），用 $r-1 的小半径与主卡区分层级 */
  border-radius: $r-1;
}

.live__notes-line {
  display: block;
  font-family: $font-cn;
  font-size: $fs-body-sm;
  line-height: 1.7;
  color: $ink-700;
}

.live__cta {
  width: 100%;
  margin-top: $sp-7;
}

/* ---------------- 过渡 ---------------- */
.bridge {
  padding: $sp-8 $page-x 0;
}

.bridge__text {
  display: block;
  @include prose($fs-body);
  line-height: $lh-body;
  color: $ink-900;
}

.bridge__cta {
  margin-top: $sp-8;
}

/* ---------------- 校对 ---------------- */
.review {
  margin: $sp-5 $page-x 0;
  padding: $sp-6;
  background: $paper-000;
  border-radius: $r-0;
  box-shadow: $shadow-card;
}

.review__title {
  display: block;
  font-family: $font-cn;
  font-size: $fs-h2;
  font-weight: $fw-semibold;
  line-height: 1.4;
  color: $ink-900;
}

.review__note {
  display: block;
  margin-top: $sp-2;
  font-family: $font-cn;
  font-size: $fs-caption;
  line-height: 1.55;
  color: $ink-500;
}

.seg {
  margin-top: $sp-6;
}

.seg__head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  margin-bottom: $sp-3;
}

.seg__label {
  @include meta;
  letter-spacing: $ls-label;
  color: $ink-600;
}

.seg__meta {
  @include meta;
  color: $ink-500;
}

.seg__area {
  width: 100%;
  height: 180rpx;
  font-family: $font-cn;
  font-size: $fs-body-sm;
  line-height: $lh-body;
  color: $ink-900;
  background-color: $paper-050;
  /* 输入框圆角走 $r-2（控件半径） */
  border-radius: $r-2;
  padding: $sp-3;
}

.seg__foot {
  margin-top: $sp-2;
}

.seg__flag {
  @include meta;
  color: $ink-500;
  margin-right: $sp-3;
}

.seg__warn {
  font-family: $font-cn;
  font-size: $fs-caption;
  color: $ink-600;
  margin-right: $sp-3;
}

.seg__retry {
  @include meta;
  color: $ink-900;
  text-decoration: underline;
  text-underline-offset: 6rpx;
  text-decoration-thickness: 1px;
}

.review__warn {
  display: block;
  margin-top: $sp-5;
  font-family: $font-cn;
  font-size: $fs-caption;
  color: $accent-500;
}

.review__cta {
  margin-top: $sp-7;
}

/* ---------------- 等待 ---------------- */
.analyzing {
  margin: 180rpx $page-x 0;
  padding: $sp-7 $sp-6;
  background: $paper-000;
  border-radius: $r-0;
  box-shadow: $shadow-card;
  display: flex;
  flex-direction: column;
  align-items: center;
}

.analyzing__dots {
  display: flex;
  align-items: center;
}

.analyzing__dot {
  width: 8rpx;
  height: 8rpx;
  border-radius: $r-full;
  background-color: $ink-900;
  margin-right: $sp-2;
  animation: breathe 1.4s $ease-out infinite;
}

.analyzing__dot:nth-child(2) {
  animation-delay: 0.2s;
}

.analyzing__dot:nth-child(3) {
  animation-delay: 0.4s;
  margin-right: 0;
}

@keyframes breathe {
  0%,
  100% {
    opacity: 0.25;
  }
  50% {
    opacity: 1;
  }
}

.analyzing__text {
  display: block;
  margin-top: $sp-6;
  @include prose($fs-body);
  color: $ink-900;
}

.analyzing__meta {
  display: block;
  margin-top: $sp-3;
  @include meta;
  color: $ink-500;
}

.analyzing__note {
  display: block;
  margin-top: $sp-5;
  font-family: $font-cn;
  font-size: $fs-caption;
  color: $ink-600;
}

/* ---------------- 麦克风被拒 ---------------- */
.denied,
.error {
  padding: 140rpx $page-x 0;
}

.denied__title,
.error__title {
  display: block;
  font-family: $font-cn;
  font-size: $fs-h2;
  font-weight: $fw-semibold;
  line-height: 1.4;
  color: $ink-900;
}

.denied__text,
.error__text {
  display: block;
  margin-top: $sp-4;
  @include prose($fs-body-sm);
  line-height: $lh-body;
  color: $ink-700;
}

.denied__hint,
.error__hint {
  display: block;
  margin-top: $sp-3;
  font-family: $font-cn;
  font-size: $fs-caption;
  line-height: 1.55;
  color: $ink-500;
}

.denied__cta,
.error__cta {
  margin-top: $sp-8;
}

.denied__gap,
.gate__gap,
.error__gap {
  height: $sp-4;
}

.foot-gap {
  height: $sp-9;
}
</style>
