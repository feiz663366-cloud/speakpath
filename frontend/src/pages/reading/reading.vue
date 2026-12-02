<script setup lang="ts">
/**
 * reading · 朗读打分（`docs/READING_MODULE.md`，唯一依据）
 *
 * 它解决的问题很窄：**念得准不准、念全没念全、念得顺不顺**。
 * 不做内容评价（那是自由表达训练的事），不给发音分（没有音素级能力，
 * 用 ASR 置信度冒充发音分，换个麦克风就掉一档，不可解释的数字比没有数字更伤信任）。
 *
 * 三条不可违反的实现约束：
 *   1. **不显示实时转写**。边读边看识别结果会让人改口、追字，反而破坏节奏。
 *      录音中只回传时长与词数（`/chunk` 的返回里本来就没有 partial 字段）。
 *   2. **前端不算分**。总分、维度分、等级、错读清单全部由后端给，
 *      权重写死在 `reading_service.py` 一处，前端只做展示。
 *   3. **原文不可编辑**。用户能改原文，评分就没有意义了。
 *
 * 语音采集整体交给 `services/recording-capture.ts`（不改），
 * 三条平台差异（AudioWorklet / wx RecorderManager / 降级整段上传）都封在里面。
 */
import { computed, ref } from 'vue'
import { onBackPress, onLoad, onUnload } from '@dcloudio/uni-app'
import { guardEntry } from '../../services/activation-guard'
import { CHINESE_CONTENT_ENABLED } from '../../config/features'
import { handleActivationError } from '../../services/http'
import { RecordingCapture, arrayBufferToBase64 } from '../../services/recording-capture'
import {
  fmtDuration,
  readingApi,
  type GeneratePayload,
  type ReadingLanguage,
  type ReadingLength,
  type ReadingLevel,
  type ReadingOptions,
  type ReadingPassage,
  type ReadingReport,
  type ReadingStyle,
} from '../../services/reading-api'

type Phase = 'params' | 'generating' | 'passage' | 'recording' | 'scoring' | 'report' | 'error'

/* ---------------------------------------------------------------- 状态 */
const phase = ref<Phase>('params')
const errorText = ref('')
const options = ref<ReadingOptions | null>(null)
const optionsFailed = ref(false)

/** 中文内容下架后固定英文朗读；开关打开时仍默认中文 */
const language = ref<ReadingLanguage>(CHINESE_CONTENT_ENABLED ? 'zh' : 'en')
const level = ref<ReadingLevel>('b1')
const topic = ref('daily')
const length = ref<ReadingLength>('medium')
const style = ref<ReadingStyle>('narrative')
const topicHint = ref('')

const passage = ref<ReadingPassage | null>(null)
const report = ref<ReadingReport | null>(null)
const showKeywords = ref(true)

const elapsed = ref(0)
const level01 = ref(0)
const scoringStep = ref(0)

const sbHeight = ref(0)
try {
  sbHeight.value = (uni.getSystemInfoSync() as { statusBarHeight?: number }).statusBarHeight || 0
} catch {
  sbHeight.value = 0
}
const sbStyle = computed(() => ({ height: `${sbHeight.value}px` }))

/**
 * options 拉不到时的本地兜底枚举。
 * 宁可让用户看到一份能操作的参数页（后端仍会校验），也不要白屏——
 * 白屏等于"这个功能坏了"，而它多数时候只是 options 这一个 GET 失败了。
 */
const FALLBACK: ReadingOptions = {
  languages: [
    { key: 'zh', label: '中文', unit: '字', sample_rate: '字/分钟' },
    { key: 'en', label: 'English', unit: '词', sample_rate: '词/分钟' },
  ],
  levels: [
    { key: 'a2', label: '入门', cefr: 'A2', desc: '常用词、短句' },
    { key: 'b1', label: '初级', cefr: 'B1', desc: '日常话题' },
    { key: 'b2', label: '中级', cefr: 'B2', desc: '抽象话题' },
    { key: 'c1', label: '高级', cefr: 'C1', desc: '长句与低频词' },
  ],
  topics: [
    { key: 'daily', label: '日常生活', label_en: 'Everyday life' },
    { key: 'campus', label: '校园学习', label_en: 'Campus & study' },
    { key: 'work', label: '职场沟通', label_en: 'Workplace' },
    { key: 'travel', label: '旅行出行', label_en: 'Travel' },
    { key: 'tech', label: '科技与社会', label_en: 'Technology & society' },
    { key: 'environment', label: '环境与可持续', label_en: 'Environment' },
    { key: 'culture', label: '文化与习俗', label_en: 'Culture & customs' },
    { key: 'health', label: '健康与运动', label_en: 'Health & fitness' },
  ],
  lengths: [
    { key: 'short', zh: 120, en: 90, minutes: 1 },
    { key: 'medium', zh: 200, en: 150, minutes: 2 },
    { key: 'long', zh: 300, en: 220, minutes: 3 },
  ],
  styles: [
    { key: 'narrative', label: '叙述', label_en: 'Narrative' },
    { key: 'expository', label: '说明', label_en: 'Expository' },
    { key: 'argumentative', label: '议论', label_en: 'Argumentative' },
  ],
  asr: {},
}

const view = computed<ReadingOptions>(() => options.value || FALLBACK)

/** 模型未就绪的语言：分段控件置灰并给一句说明（后端 /generate 也会 503） */
const modelReady = (lang: string): boolean => {
  const status = view.value.asr?.[lang]
  if (!status) return true // options 拉不到时不拦人，让后端判断
  return status.model_present === true
}
const unit = computed(() => (language.value === 'zh' ? '字' : '词'))
const lengthMinutes = computed(() => view.value.lengths.find((item) => item.key === length.value)?.minutes || 2)

const paragraphs = computed(() => {
  const body = passage.value?.body || ''
  return body.split(/\n{2,}/).filter(Boolean)
})

const passageMeta = computed(() => {
  const p = passage.value
  if (!p) return ''
  const minutes = Math.max(1, Math.round((p.estimated_duration_sec || 0) / 60))
  return `${p.cefr} · ${p.style} · ${p.word_count} ${p.unit} · 约 ${minutes} 分钟`
})

/* ---------------------------------------------------------------- 录音 */
let capture: RecordingCapture | null = null
let ticker: ReturnType<typeof setInterval> | null = null
let sessionId = ''
let chain: Promise<void> = Promise.resolve()
let startedAt = 0
let scoringTimers: ReturnType<typeof setInterval> | null = null
let generateToken = 0

const maxSec = computed(() => Math.max(30, Math.round((passage.value?.estimated_duration_sec || 60) * 2)))
const estimateSec = computed(() => passage.value?.estimated_duration_sec || 60)

const BARS = [0.32, 0.5, 0.4, 0.68, 0.55, 0.82, 0.62, 0.95, 0.72, 0.86, 0.6, 0.9, 0.74, 1, 0.66, 0.84, 0.52, 0.7, 0.44, 0.6, 0.36, 0.48]
const bars = computed(() => {
  const boost = 0.35 + level01.value * 0.9
  return BARS.map((value) => Math.max(0.12, Math.min(1, value * boost)))
})

const stopTicker = () => {
  if (ticker) clearInterval(ticker)
  ticker = null
}

const clearScoring = () => {
  if (scoringTimers) clearInterval(scoringTimers)
  scoringTimers = null
}

/* ---------------------------------------------------------------- 参数页 */
const pickLanguage = (key: ReadingLanguage) => {
  if (!modelReady(key)) return
  language.value = key
}

const loadOptions = async () => {
  try {
    options.value = await readingApi.options()
    optionsFailed.value = false
  } catch (error) {
    options.value = null
    optionsFailed.value = true
    if (handleActivationError(error)) return
  }
}

const generate = async () => {
  errorText.value = ''
  const token = ++generateToken
  phase.value = 'generating'
  const payload: GeneratePayload = {
    language: language.value,
    topic: topic.value,
    level: level.value,
    length: length.value,
    style: style.value,
    topic_hint: topicHint.value.trim(),
  }
  try {
    const result = await readingApi.generate(payload)
    if (token !== generateToken) return // 已被「取消」：丢弃这次结果
    passage.value = result
    showKeywords.value = true
    phase.value = 'passage'
  } catch (error) {
    if (token !== generateToken) return
    if (handleActivationError(error)) return
    errorText.value = (error as Error).message || '生成失败，请重试'
    phase.value = 'error'
  }
}

const cancelGenerate = () => {
  generateToken += 1
  phase.value = 'params'
}

const onHintInput = (event: any) => {
  topicHint.value = String(event?.detail?.value || '').slice(0, 60)
}

/* ---------------------------------------------------------------- 文章页 */
const backToParams = () => {
  phase.value = 'params'
  report.value = null
}

const startRecording = async () => {
  if (!passage.value) return
  errorText.value = ''
  elapsed.value = 0
  level01.value = 0
  phase.value = 'recording'
  startedAt = Date.now()

  try {
    const session = await readingApi.createSession(passage.value.language)
    sessionId = session.session_id
  } catch (error) {
    if (handleActivationError(error)) return
    sessionId = ''
    errorText.value = (error as Error).message || '识别服务未就绪'
    phase.value = 'error'
    return
  }

  try {
    capture = new RecordingCapture({
      onChunk: (pcm) => enqueue(pcm),
      onLevel: (value) => (level01.value = value),
    })
    await capture.start()
  } catch (error) {
    capture = null
    errorText.value = (error as Error).message || '麦克风启动失败'
    phase.value = 'error'
    return
  }

  stopTicker()
  ticker = setInterval(() => {
    elapsed.value = Math.floor((Date.now() - startedAt) / 1000)
    if (elapsed.value >= maxSec.value) {
      uni.showToast({ title: '已超过预计时长，自动停止', icon: 'none' })
      void stopRecording()
    }
  }, 250)
}

/** 串行发送，失败只记日志不打断录音（最终以 evaluate 的结果为准） */
const enqueue = (pcm: ArrayBuffer) => {
  if (!sessionId) return
  const base64 = arrayBufferToBase64(pcm)
  const sid = sessionId
  chain = chain
    .then(async () => {
      await readingApi.feedChunk(sid, base64)
    })
    .catch(() => {
      /* 单块失败不重试、不打断：evaluate 会以服务端已收到的部分收尾 */
    })
}

const stopRecording = async () => {
  if (phase.value !== 'recording') return
  stopTicker()
  if (capture) {
    const active = capture
    capture = null
    try {
      await active.stop()
    } catch {
      /* 关闭异常不影响已采集数据 */
    }
    elapsed.value = Math.max(elapsed.value, Math.round((active.duration || 0)))
  }
  await evaluate()
}

const evaluate = async () => {
  if (!passage.value) return
  phase.value = 'scoring'
  scoringStep.value = 0
  clearScoring()
  // 三步文案按时间推进，走到第三步停住；不转圈、不显示百分比（没有真实进度）
  scoringTimers = setInterval(() => {
    if (scoringStep.value < 2) scoringStep.value += 1
  }, 1500)

  try {
    await chain
    const result = await readingApi.evaluate({
      language: passage.value.language,
      passage_id: passage.value.passage_id,
      session_id: sessionId || null,
      save: true,
    })
    clearScoring()
    report.value = result
    phase.value = 'report'
  } catch (error) {
    clearScoring()
    if (handleActivationError(error)) return
    errorText.value = (error as Error).message || '评分失败'
    phase.value = 'error'
  } finally {
    sessionId = ''
  }
}

const retry = () => {
  errorText.value = ''
  if (passage.value) {
    void startRecording()
    return
  }
  phase.value = 'params'
}

/* ---------------------------------------------------------------- 报告页 */
const gradeExcellent = computed(() => report.value?.grade === 'excellent')
const dims = computed(() => report.value?.dimensions || [])
const pronDim = computed(() => dims.value.find((item) => item.key === 'pronunciation'))
const scoredDims = computed(() => dims.value.filter((item) => item.key !== 'pronunciation'))
const absentMeasures = computed(() => {
  const stats = report.value?.stats
  const unit = report.value?.passage.unit || '字'
  return [
    { k: '语速', v: stats?.available ? `${stats.unit_per_min} ${unit}/分` : '不可用' },
    { k: '长停顿', v: stats?.long_pause_count == null ? '不可用' : `${stats.long_pause_count} 次` },
    { k: '有效发声', v: stats?.silence_ratio == null ? '不可用' : `${Math.round((1 - stats.silence_ratio) * 100)}%` },
  ]
})

const errorLines = computed(() => {
  const list = report.value?.alignment.errors || []
  return list.map((item) => {
    if (item.type === 'miss') return `漏读「${item.expected}」`
    if (item.type === 'extra') return `多读了「${item.heard}」`
    if (item.truncated) return `从「${item.expected}」起的 ${item.expected_len} 个字偏离原文`
    return `「${item.expected}」读成了「${item.heard}」`
  })
})

const errorOverflow = computed(() => {
  const total = report.value?.alignment.error_total || 0
  return total > (report.value?.alignment.errors.length || 0)
})

const reread = () => {
  report.value = null
  elapsed.value = 0
  level01.value = 0
  phase.value = 'passage'
}

const goBack = () => {
  if (phase.value === 'recording') {
    uni.showModal({
      title: '录音还在进行，确定放弃？',
      content: '放弃后这段录音不会保留，也不能评分。',
      confirmText: '继续读',
      cancelText: '放弃',
      success: (res) => {
        if (res.confirm) return
        stopTicker()
        capture?.stop()
        capture = null
        phase.value = 'passage'
      },
    })
    return
  }
  if (phase.value === 'params') {
    const pages = getCurrentPages()
    if (pages.length > 1) uni.navigateBack()
    else uni.reLaunch({ url: '/pages/index/index' })
    return
  }
  if (phase.value === 'passage' || phase.value === 'report' || phase.value === 'error') {
    phase.value = 'params'
    return
  }
  phase.value = 'params'
}

onLoad(async () => {
  // 未激活只能看首页：deep link / 旧入口进来也要先过激活闸
  if (!(await guardEntry())) return
  void loadOptions()
})

onBackPress(() => {
  goBack()
  return true
})

onUnload(() => {
  stopTicker()
  clearScoring()
  capture?.stop()
  capture = null
  generateToken += 1
})
</script>

<template>
  <view class="rd">
    <view :style="sbStyle" />

    <view class="nav">
      <view class="nav__back" hover-class="nav__back--pressed" :hover-stay-time="80" @click="goBack">
        <view class="nav__chevron" />
      </view>
      <view class="nav__title">
        <text class="nav__label">READING</text>
        <text class="nav__cn">朗读打分</text>
      </view>
      <view class="nav__space" />
    </view>

    <!-- ============================== ① 参数页 ============================== -->
    <view v-if="phase === 'params'" class="params">
      <text class="params__lead">选几项，生成一篇适合朗读的短文。不选也能直接生成。</text>

      <view class="field" v-if="CHINESE_CONTENT_ENABLED">
        <text class="field__label">语言</text>
        <view class="segs">
          <view
            v-for="item in view.languages"
            :key="item.key"
            class="seg"
            :class="{ 'seg--on': language === item.key, 'seg--off': !modelReady(item.key) }"
            hover-class="seg--pressed"
            :hover-stay-time="80"
            @click="pickLanguage(item.key)"
          >
            <text class="seg__text">{{ item.label }}</text>
          </view>
        </view>
        <text v-if="!modelReady('zh') || !modelReady('en')" class="field__note">
          该语言的识别模型还没就绪，暂时只能评分已就绪的语言。
        </text>
      </view>

      <view class="field">
        <text class="field__label">难度</text>
        <view class="segs">
          <view
            v-for="item in view.levels"
            :key="item.key"
            class="seg"
            :class="{ 'seg--on': level === item.key }"
            hover-class="seg--pressed"
            :hover-stay-time="80"
            @click="level = item.key"
          >
            <text class="seg__text">{{ item.label }} {{ item.cefr }}</text>
          </view>
        </view>
      </view>

      <view class="field">
        <text class="field__label">长度</text>
        <view class="segs">
          <view
            v-for="item in view.lengths"
            :key="item.key"
            class="seg"
            :class="{ 'seg--on': length === item.key }"
            hover-class="seg--pressed"
            :hover-stay-time="80"
            @click="length = item.key"
          >
            <text class="seg__text">{{ language === 'zh' ? item.zh : item.en }}{{ unit }} · 约 {{ item.minutes }} 分钟</text>
          </view>
        </view>
      </view>

      <view class="field">
        <text class="field__label">文体</text>
        <view class="segs">
          <view
            v-for="item in view.styles"
            :key="item.key"
            class="seg"
            :class="{ 'seg--on': style === item.key }"
            hover-class="seg--pressed"
            :hover-stay-time="80"
            @click="style = item.key"
          >
            <text class="seg__text">{{ item.label }}</text>
          </view>
        </view>
      </view>

      <view class="field">
        <text class="field__label">主题</text>
        <view class="chips">
          <view
            v-for="item in view.topics"
            :key="item.key"
            class="chip"
            :class="{ 'chip--on': topic === item.key }"
            hover-class="chip--pressed"
            :hover-stay-time="80"
            @click="topic = item.key"
          >
            <text class="chip__text">{{ language === 'zh' ? item.label : item.label_en }}</text>
          </view>
        </view>
      </view>

      <view class="field">
        <view class="field__head">
          <text class="field__label">补充要求（选填）</text>
          <text class="field__count">{{ topicHint.length }} / 60</text>
        </view>
        <input
          class="field__input"
          :value="topicHint"
          :maxlength="60"
          placeholder="例如：多些对话、避开数字"
          @input="onHintInput"
        />
      </view>

      <text v-if="optionsFailed" class="params__warn">参数列表没取到，先用默认选项，生成时后端还会再校验一次。</text>
      <text class="params__eta">预计约 {{ lengthMinutes }} 分钟</text>

      <view class="params__cta">
        <yl-button kind="primary" label="生成文章" @press="generate" />
      </view>
    </view>

    <!-- ============================== 生成中 ============================== -->
    <view v-else-if="phase === 'generating'" class="gen">
      <view class="gen__skeleton">
        <view class="gen__line gen__line--title" />
        <view class="gen__line" />
        <view class="gen__line" />
        <view class="gen__line gen__line--short" />
      </view>
      <text class="gen__text">正在写一篇适合朗读的短文</text>
      <text class="gen__cancel" @click="cancelGenerate">取消</text>
    </view>

    <!-- ============================== ② 文章页 ============================== -->
    <view v-else-if="phase === 'passage' && passage" class="art">
      <view class="art__head">
        <text class="art__title">{{ passage.title }}</text>
        <text class="art__meta">{{ passageMeta }}</text>
      </view>

      <view class="art__body">
        <text v-for="(para, index) in paragraphs" :key="index" class="art__para">{{ para }}</text>
      </view>

      <view v-if="passage.keywords.length" class="kw">
        <text class="kw__toggle" @click="showKeywords = !showKeywords">
          {{ showKeywords ? '收起' : '展开' }} · 这几处最容易读错
        </text>
        <view v-if="showKeywords" class="kw__list">
          <text v-for="word in passage.keywords" :key="word" class="kw__item">{{ word }}</text>
        </view>
        <text v-if="showKeywords && passage.difficulty_note" class="kw__note">{{ passage.difficulty_note }}</text>
      </view>

      <text class="art__rulehint">原文不可编辑 —— 能改原文，评分就没有意义了。</text>

      <view class="art__bar">
        <view class="bar__cell"><yl-button kind="secondary" label="换一篇" @press="backToParams" /></view>
        <view class="art__gap" />
        <view class="bar__cell"><yl-button kind="primary" label="开始录音" @press="startRecording" /></view>
      </view>
    </view>

    <!-- ============================== ③ 录音态 ============================== -->
    <view v-else-if="phase === 'recording'" class="rec">
      <text class="rec__hint">进入即录音，不用再点一次。只显示时长，不显示识别文本。</text>

      <view class="rec__timer">
        <text class="rec__now">{{ fmtDuration(elapsed) }}</text>
        <text class="rec__of">/ {{ fmtDuration(estimateSec) }}</text>
      </view>

      <view class="wave">
        <view v-for="(h, index) in bars" :key="index" class="wave__bar" :style="{ height: h * 100 + '%' }" />
      </view>

      <text class="rec__cap">超过 {{ fmtDuration(maxSec) }} 会自动停止</text>

      <view class="rec__cta">
        <yl-button kind="primary" label="停止" @press="stopRecording" />
      </view>
    </view>

    <!-- ============================== 识别中 ============================== -->
    <view v-else-if="phase === 'scoring'" class="scoring">
      <view class="scoring__steps">
        <view v-for="(step, index) in ['正在对齐原文', '正在计算语速与停顿', '正在写点评']" :key="step" class="scoring__row">
          <view class="scoring__dot" :class="{ 'scoring__dot--on': index <= scoringStep }" />
          <text class="scoring__text" :class="{ 'scoring__text--on': index <= scoringStep }">{{ step }}</text>
        </view>
      </view>
    </view>

    <!-- ============================== ④ 报告页 ============================== -->
    <view v-else-if="phase === 'report' && report" class="rp">
      <view class="rp__head">
        <text class="rp__title">朗读报告</text>
      </view>
      <text class="rp__meta">{{ report.passage.title }} · {{ report.passage.cefr }} · {{ report.passage.word_count }} {{ report.passage.unit }} · {{ fmtDuration(report.stats.duration_sec) }}</text>

      <view class="score">
        <text class="score__num">{{ report.total }}</text>
        <text class="score__grade" :class="{ 'score__grade--top': gradeExcellent }">{{ report.grade_label }}</text>
      </view>

      <view class="rp__rule" />

      <!-- 三维：细横条，宽度 = 分数。不做 9 分刻度（0–100 是连续量，套 band 会被读成雅思分） -->
      <view v-for="dim in scoredDims" :key="dim.key" class="dim">
        <view class="dim__row">
          <view class="dim__name">
            <text class="dim__label">{{ dim.name_en }}</text>
            <text class="dim__cn">{{ dim.name }}</text>
          </view>
          <view class="dim__track">
            <view v-if="dim.score != null && dim.score > 0" class="dim__fill" :style="{ width: dim.score + '%' }" />
          </view>
          <text class="dim__val">{{ dim.score == null ? '—' : dim.score }}</text>
        </view>
        <text class="dim__note">{{ dim.note }}</text>
      </view>

      <criterion-absent
        v-if="pronDim"
        :label-en="pronDim.name_en"
        :label-cn="pronDim.name"
        :measures="absentMeasures"
        :note="pronDim.note"
      />

      <view class="rp__rule" />

      <view class="errs">
        <text class="errs__title">错读</text>
        <text v-if="!errorLines.length" class="errs__none">没有明显错读</text>
        <text v-for="(line, index) in errorLines" :key="index" class="errs__line">{{ line }}</text>
        <text v-if="errorOverflow" class="errs__more">
          共 {{ report.alignment.error_total }} 处，显示前 {{ report.alignment.errors.length }} 处
        </text>
      </view>

      <!-- 点评失败时整块不渲染，不留空标题 -->
      <view v-if="report.review.available" class="rev">
        <view class="rp__rule" />
        <text class="rev__title">点评</text>
        <text class="rev__summary">{{ report.review.summary }}</text>
        <view v-for="(fix, index) in report.review.fixes" :key="index" class="rev__fix">
          <view class="rev__dot" />
          <text class="rev__fix-text">{{ fix }}</text>
        </view>
        <view v-if="report.review.focus_word" class="rev__focus">
          <text class="rev__focus-lead">下一遍重点盯住：</text>
          <text class="rev__focus-word">{{ report.review.focus_word }}</text>
        </view>
      </view>

      <text v-if="report.best_before != null" class="rp__best">
        最好成绩 {{ report.best_before }}（上次读这一篇）
      </text>

      <view class="rp__bar">
        <view class="bar__cell"><yl-button kind="secondary" label="再读一遍" @press="reread" /></view>
        <view class="rp__gap" />
        <view class="bar__cell"><yl-button kind="primary" label="换一篇" @press="backToParams" /></view>
      </view>
    </view>

    <!-- ============================== 错误态 ============================== -->
    <view v-else class="err">
      <text class="err__title">这一步没成功</text>
      <text class="err__text">{{ errorText }}</text>
      <view class="err__cta">
        <yl-button kind="primary" label="重试" @press="retry" />
        <view class="err__gap" />
        <yl-button kind="text" label="返回" @press="backToParams" />
      </view>
    </view>

    <view class="foot-gap" />
  </view>
</template>

<style lang="scss" scoped>
.rd {
  @include page-shell;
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
  width: 180rpx;
}

/* ---------------- 参数页 ---------------- */
.params {
  padding: $page-top $page-x 0;
}

.params__lead {
  display: block;
  @include prose($fs-body-sm);
  color: $ink-600;
  margin-bottom: $sp-6;
}

.field {
  margin-bottom: $sp-6;
}

.field__head {
  display: flex;
  align-items: baseline;
}

.field__label {
  @include label;
  display: block;
  margin-bottom: $sp-3;
}

.field__count {
  @include meta;
  color: $ink-500;
  margin-left: $sp-3;
}

.field__note {
  display: block;
  margin-top: $sp-2;
  font-family: $font-cn;
  font-size: $fs-caption;
  color: $ink-500;
}

.field__input {
  /* 控件描边：1px solid 不缩放（发丝线那一套只用于分隔线/基线） */
  border-bottom: 1px solid $border-marker;
  padding: $sp-3 0;
  font-family: $font-cn;
  font-size: $fs-body-sm;
  color: $ink-900;
  width: 100%;
}

/* 分段控件：不用 pill、不用圆角，靠下划线表示选中 */
.segs {
  display: flex;
  flex-wrap: wrap;
}

.seg {
  padding: $sp-2 0;
  margin-right: $sp-5;
  border-bottom: 2rpx solid transparent;
}

.seg--on {
  border-bottom-color: $ink-900;
}

.seg--off {
  opacity: 0.4;
}

.seg--pressed {
  background-color: $paper-200;
}

.seg__text {
  font-family: $font-cn;
  font-size: $fs-body-sm;
  color: $ink-900;
}

.chips {
  display: flex;
  flex-wrap: wrap;
}

.chip {
  padding: $sp-1 $sp-3;
  margin: 0 $sp-2 $sp-2 0;
  border: 1px solid $border-marker;
}

.chip--on {
  border-color: $ink-900;
}

.chip--pressed {
  background-color: $paper-200;
}

.chip__text {
  font-family: $font-cn;
  font-size: $fs-caption;
  color: $ink-900;
}

.params__warn {
  display: block;
  font-family: $font-cn;
  font-size: $fs-caption;
  line-height: 1.55;
  color: $ink-600;
  margin-bottom: $sp-3;
}

.params__eta {
  display: block;
  @include meta;
  color: $ink-500;
}

.params__cta {
  margin-top: $sp-5;
}

/* ---------------- 生成中 ---------------- */
.gen {
  padding: $sp-8 $page-x 0;
}

.gen__skeleton {
  margin-bottom: $sp-7;
}

.gen__line {
  height: 16rpx;
  background-color: $paper-200;
  margin-bottom: $sp-4;
}

.gen__line--title {
  width: 50%;
}

.gen__line--short {
  width: 60%;
}

.gen__text {
  display: block;
  @include prose($fs-body-sm);
  color: $ink-600;
}

.gen__cancel {
  display: block;
  margin-top: $sp-5;
  @include meta;
  color: $ink-500;
  text-decoration: underline;
  text-underline-offset: 6rpx;
  text-decoration-thickness: 1px;
}

/* ---------------- 文章页 ---------------- */
/* 朗读文章块：晴页卡片形态。
   左右 $page-x 由 padding 改为 margin —— 卡片四周要露出蓝底，而不是让卡片贴边。 */
.art {
  margin: $page-top $page-x 0;
  padding: $sp-6;
  background: $paper-000;
  border-radius: $r-0;
  box-shadow: $shadow-card;
}

.art__title {
  display: block;
  font-family: $font-cn;
  font-size: $fs-h1;
  font-weight: $fw-semibold;
  line-height: $lh-h1;
  color: $ink-900;
}

.art__meta {
  display: block;
  margin-top: $sp-2;
  @include meta;
  color: $ink-500;
}

.art__body {
  margin-top: $sp-6;
}

/* 朗读时眼睛要能快速找到位置：字号比正文大一档，段间留足 */
.art__para {
  display: block;
  font-family: $font-cn;
  font-size: $fs-h3;
  line-height: 2;
  color: $ink-900;
  margin-bottom: $sp-5;
  max-width: $prose-max;
}

.kw {
  margin-top: $sp-4;
}

.kw__toggle {
  @include meta;
  color: $ink-600;
  text-decoration: underline;
  text-underline-offset: 6rpx;
  text-decoration-thickness: 1px;
}

.kw__list {
  display: flex;
  flex-wrap: wrap;
  margin-top: $sp-3;
}

.kw__item {
  font-family: $font-cn;
  font-size: $fs-caption;
  color: $ink-900;
  margin: 0 $sp-3 $sp-2 0;
}

.kw__note {
  display: block;
  margin-top: $sp-1;
  font-family: $font-cn;
  font-size: $fs-caption;
  line-height: 1.55;
  color: $ink-500;
}

.art__rulehint {
  display: block;
  margin-top: $sp-5;
  font-family: $font-cn;
  font-size: $fs-caption;
  color: $ink-500;
}

.art__bar {
  display: flex;
  align-items: center;
  margin-top: $sp-6;
}

.art__gap {
  width: $sp-4;
}

/* 并排按钮两端等宽：小程序 button 默认块级，靠 wrapper 给 flex:1 */
.bar__cell {
  flex: 1;
}

/* ---------------- 录音态 ---------------- */
.rec {
  padding: $sp-8 $page-x 0;
  display: flex;
  flex-direction: column;
  align-items: center;
}

.rec__hint {
  display: block;
  font-family: $font-cn;
  font-size: $fs-caption;
  line-height: 1.55;
  color: $ink-500;
  text-align: center;
}

.rec__timer {
  display: flex;
  align-items: baseline;
  margin-top: $sp-6;
}

.rec__now {
  font-family: $font-en;
  font-size: $fs-display;
  font-weight: $fw-light;
  line-height: $lh-display;
  letter-spacing: $ls-tight;
  font-variant-numeric: tabular-nums;
  font-feature-settings: 'tnum' 1;
  color: $ink-900;
}

.rec__of {
  margin-left: $sp-3;
  @include meta;
  color: $ink-500;
}

/* 波形与 exam.vue 同一实现：竖线走 hairline-v（1px 布局盒 + scaleX(.5) 绘制） */
.wave {
  width: 100%;
  height: 96rpx;
  margin-top: $sp-6;
  display: flex;
  align-items: center;
  justify-content: space-between;
}

.wave__bar {
  @include hairline-v($ink-700, 100%);
  flex-shrink: 0;
  margin-right: 8rpx;
}

.wave__bar:last-child {
  margin-right: 0;
}

.rec__cap {
  display: block;
  margin-top: $sp-4;
  @include meta;
  color: $ink-500;
}

.rec__cta {
  width: 100%;
  margin-top: $sp-7;
}

/* ---------------- 识别中 ---------------- */
.scoring {
  padding: 160rpx $page-x 0;
}

.scoring__steps {
  max-width: 520rpx;
}

.scoring__row {
  display: flex;
  align-items: center;
  margin-bottom: $sp-4;
}

.scoring__dot {
  width: 10rpx;
  height: 10rpx;
  border-radius: $r-full;
  background-color: $paper-300;
  margin-right: $sp-3;
}

.scoring__dot--on {
  background-color: $ink-900;
}

.scoring__text {
  font-family: $font-cn;
  font-size: $fs-body-sm;
  color: $ink-500;
}

.scoring__text--on {
  color: $ink-900;
}

/* ---------------- 报告页 ---------------- */
.rp {
  padding: $page-top $page-x 0;
}

.rp__head {
  display: flex;
  align-items: baseline;
}

.rp__title {
  font-family: $font-cn;
  font-size: $fs-h2;
  font-weight: $fw-semibold;
  color: $ink-900;
}

.rp__meta {
  display: block;
  margin-top: $sp-2;
  @include meta;
  color: $ink-500;
}

/* 总分/等级：报告页的视觉锚点，单独一张卡（分值本身仍是 $fs-display + tabular-nums） */
.score {
  display: flex;
  align-items: baseline;
  margin: $sp-6 0 $sp-5;
  padding: $sp-5 $sp-6;
  background: $paper-000;
  border-radius: $r-0;
  box-shadow: $shadow-card;
}

.score__num {
  font-family: $font-en;
  font-size: $fs-display;
  font-weight: $fw-light;
  line-height: $lh-display;
  letter-spacing: $ls-tight;
  font-variant-numeric: tabular-nums;
  font-feature-settings: 'tnum' 1;
  color: $ink-900;
}

.score__grade {
  margin-left: $sp-3;
  font-family: $font-cn;
  font-size: $fs-h3;
  font-weight: $fw-semibold;
  color: $ink-600;
}

.score__grade--top {
  color: $ink-900;
}

.rp__rule {
  @include hairline($border-hairline);
  margin: $sp-6 0;
}

/* 卡片化后，块与块之间由「卡片边界 + 24rpx 间距」承担分隔，
   页面级的发丝线会变成蓝底上一条悬空的横线，故只对 .rp 的直接子节点隐藏。
   .rev 内部那一条（卡片内部用线分隔）保留。 */
.rp > .rp__rule {
  display: none;
}

/* 维度块（C.21 ScoreBar）：名称 120rpx │ 轨道 flex │ 数值 72rpx 右对齐，同一行。
   轨道两端被两侧定宽夹住，三条长度才可直接比较；不强加卡片底色/阴影，
   否则三条并排会读成三张状态卡而不是三个分数。 */
.dim {
  margin-bottom: $sp-6;
}

.dim__row {
  display: flex;
  align-items: center;
}

.dim__name {
  width: 120rpx;
  flex-shrink: 0;
}

.dim__label {
  @include label;
}

.dim__cn {
  margin-left: $sp-2;
  font-family: $font-cn;
  font-size: $fs-caption;
  color: $ink-600;
}

/* 数值列靠右对齐是全站同一条右竖轴（与 BandBar 右上分、BandTotal 大字一致），
   不属于「把标签推向边缘」那条禁令。字号只用八档内的 $fs-h3，不写死 32rpx。 */
.dim__val {
  width: 72rpx;
  margin-left: $sp-4;
  text-align: right;
  flex-shrink: 0;
  @include num($fs-h3, $fw-medium);
}

.dim__track {
  height: 4rpx;
  flex: 1;
  background-color: $paper-300;
}

.dim__fill {
  height: 4rpx;
  background-color: $ink-900;
}

.dim__note {
  display: block;
  margin-top: $sp-2;
  margin-left: calc(120rpx + #{$sp-4}); /* 与轨道左端对齐，不缩进到数值列下 */
  font-family: $font-cn;
  font-size: $fs-caption;
  line-height: 1.55;
  color: $ink-600;
}

/* 错读清单：整块一张卡；条与条之间仍靠行距，不加线（卡内已是白底） */
.errs {
  padding: $sp-6;
  background: $paper-000;
  border-radius: $r-0;
  box-shadow: $shadow-card;
}

.errs__title {
  display: block;
  font-family: $font-cn;
  font-size: $fs-h3;
  font-weight: $fw-semibold;
  color: $ink-900;
  margin-bottom: $sp-3;
}

.errs__none {
  display: block;
  font-family: $font-cn;
  font-size: $fs-body-sm;
  color: $ink-600;
}

.errs__line {
  display: block;
  font-family: $font-cn;
  font-size: $fs-body-sm;
  line-height: $lh-body;
  color: $ink-700;
  margin-bottom: $sp-2;
}

.errs__more {
  display: block;
  margin-top: $sp-2;
  @include meta;
  color: $ink-500;
}

/* 点评块：与错读清单同为卡片；卡片内部的分隔线保留 */
.rev {
  margin-top: $sp-5;
  padding: $sp-6;
  background: $paper-000;
  border-radius: $r-0;
  box-shadow: $shadow-card;
}

/* 这一条原本是「点评」与上一节之间的分隔线；卡片化后卡边界已经承担分隔，
   线留在卡顶会变成贴着内边距的一条悬空横线。 */
.rev > .rp__rule {
  display: none;
}

.rev__title {
  display: block;
  font-family: $font-cn;
  font-size: $fs-h3;
  font-weight: $fw-semibold;
  color: $ink-900;
  margin-bottom: $sp-3;
}

.rev__summary {
  display: block;
  @include quote-block;
  margin-bottom: $sp-4;
}

.rev__fix {
  display: flex;
  align-items: flex-start;
  margin-bottom: $sp-2;
}

.rev__dot {
  width: 8rpx;
  height: 8rpx;
  border-radius: $r-full;
  background-color: $ink-600;
  margin-top: 16rpx;
  margin-right: $sp-3;
  flex-shrink: 0;
}

.rev__fix-text {
  flex: 1;
  font-family: $font-cn;
  font-size: $fs-body-sm;
  line-height: $lh-body;
  color: $ink-700;
}

.rev__focus {
  display: flex;
  align-items: baseline;
  margin-top: $sp-4;
}

.rev__focus-lead {
  font-family: $font-cn;
  font-size: $fs-body-sm;
  color: $ink-700;
}

.rev__focus-word {
  font-family: $font-cn;
  font-size: $fs-body-sm;
  font-weight: $fw-semibold;
  color: $ink-900;
  font-weight: $fw-semibold;
}

.rp__best {
  display: block;
  margin-top: $sp-6;
  @include meta;
  color: $ink-500;
}

.rp__bar {
  display: flex;
  align-items: center;
  margin-top: $sp-6;
}

.rp__gap {
  width: $sp-4;
}

/* ---------------- 错误态 ---------------- */
/* 错误块也成卡：它承载的是「这一步没成功 + 重试」，不是整屏的系统级错误页 */
.err {
  margin: 140rpx $page-x 0;
  padding: $sp-6;
  background: $paper-000;
  border-radius: $r-0;
  box-shadow: $shadow-card;
}

.err__title {
  display: block;
  font-family: $font-cn;
  font-size: $fs-h2;
  font-weight: $fw-semibold;
  color: $ink-900;
}

.err__text {
  display: block;
  margin-top: $sp-4;
  @include prose($fs-body-sm);
  color: $ink-700;
}

.err__cta {
  margin-top: $sp-8;
}

.err__gap {
  height: $sp-4;
}

.foot-gap {
  height: $sp-9;
}
</style>
