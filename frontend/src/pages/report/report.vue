<script setup lang="ts">
/**
 * 报告页 · Report 骨架（IA §6.1）
 *
 * 视觉全部重写；数据获取、参数解析、错误处理、录音回放、跳转逻辑全部沿用
 * practice-report.vue 的既有实现（不改服务层）。
 *
 * 排序 = 结论 → 依据 → 证据 → 行动：
 *   题目 → 总分块 → 口径 → 三维 + 评语 + 原文引文 → 第四格发音（无读数）
 *   → 做得好的地方 → 下一步改什么 → 逐句批改 → 示范答案
 *   → Part 2 时长 → 节奏实测 → 下次练习 → 元信息与声明 → 底部固定条
 *
 * 全屏只有一处双规则线（总分块），来源标签只有两枚（DERIVED / MEASURED 语义位置）。
 * 缺字段的区块整块不渲染，不写「暂无数据」占位（IA §6.5）。
 */
import { computed, nextTick, ref } from 'vue'
import { onLoad, onUnload } from '@dcloudio/uni-app'
import { handleActivationError } from '../../services/http'
import { guardEntry } from '../../services/activation-guard'
import { resolvePlayableAudio } from '../../services/audio-play'
import { goBackOrHome } from '../../services/nav'
import {
  bandDescriptor,
  countEnglishWords,
  fetchIeltsReport,
  fmtClock,
  hasCJK,
  isPreviewRequest,
  previewReport,
  reportAudioUrl,
  sampleWordRange,
  type CorrectionType,
  type IeltsReport,
} from '../../services/ielts-api'

/* ---------------------------------------------------------------- 状态 */
const report = ref<IeltsReport | null>(null)
const loading = ref(true)
const preview = ref(false)
const showHow = ref(false)

const sbHeight = ref(0)
try {
  sbHeight.value = (uni.getSystemInfoSync() as { statusBarHeight?: number }).statusBarHeight || 0
} catch {
  sbHeight.value = 0
}
const sbStyle = computed(() => ({ height: `${sbHeight.value}px` }))

/* ---------------------------------------------------------------- 视图模型 */
const overall = computed(() => report.value?.overall)
const hasBand = computed(() => report.value?.overall?.band != null)
const band = computed(() => report.value?.overall?.band ?? null)
const descriptor = computed(() => report.value?.overall?.descriptor || bandDescriptor(band.value))
const target = computed(() => report.value?.overall?.target_band ?? null)
const gap = computed(() => report.value?.overall?.gap ?? null)
const mean = computed(() => report.value?.overall?.mean ?? null)

/**
 * 单人 Part 模式不得冒充总分（IA §15 风险表）：
 * drill_* 的 label 必须是「PART N · ESTIMATE」，只有模考/未知才用 ESTIMATED BAND。
 *
 * Part 号必须由 mode 决定，不得写死成 2：drill_p1 / drill_p3 同样满足
 * `mode !== 'mock'`，写死会让做完 Part 1 的人在报告顶部看到「PART 2」。
 * 用查表而不是 mode.slice(-1)：slice 是另一条位置假设，新增模式时它会悄悄错。
 */
const PART_OF: Partial<Record<string, string>> = { drill_p1: '1', drill_p2: '2', drill_p3: '3' }
const totalLabel = computed(() => {
  const part = PART_OF[String(report.value?.mode || '')]
  return part ? `PART ${part} · ESTIMATE` : 'ESTIMATED BAND'
})

const dimensions = computed(() =>
  (report.value?.dimensions || []).filter((d) => d.band != null && !!d.comment),
)

const corrections = computed(() => report.value?.corrections || [])

/* ---------------------------------------------------------------- 可学材料 */
/**
 * highlights / improvements / sample_answer / evidence —— 这四个字段后端一直在给，
 * 旧页 practice-report.vue 也在渲染，报告页重写时整体漏掉了。
 * 这一块不是新功能，是把已经付过钱的内容接回来：报告要能给走「你哪里说得好、
 * 下一步改什么、正确的说法长什么样」，只给一个 6.0 不是可学的材料。
 *
 * 纪律：缺字段整块不渲染，不写「暂无」占位；**不许渲染半截**（见 sampleAnswer 的两道闸）。
 */
const cleanList = (value?: string[]) =>
  (value || []).map((item) => String(item).trim()).filter(Boolean)

const highlights = computed(() => cleanList(report.value?.highlights))
const improvements = computed(() => cleanList(report.value?.improvements))

/**
 * 示范答案的两道闸，任一不过整块不渲染：
 * 1. 语言闸：出现汉字 → 模型把答案写成了中文，考生没法跟读，比没有更糟。
 * 2. 长度闸：按 mode 定长。Part 1 的示范是两三句，Part 2 是一段独白；
 *    给 Part 1 一段 200 词的「示范」会教人以为 Part 1 要讲两分钟。
 * 后端 build_report 里有一道同规则的闸（脏数据不入库），这里是渲染前的第二道：
 * 归档记录是加闸之前写进去的，永远不会被后端重洗一遍。
 */
const sampleAnswer = computed(() => {
  const raw = String(report.value?.sample_answer || '').trim()
  if (!raw) return ''
  if (hasCJK(raw)) return ''
  const [low, high] = sampleWordRange(report.value?.mode)
  const words = countEnglishWords(raw)
  if (words < low || words > high) return ''
  return raw
})
const sampleWordCount = computed(() => countEnglishWords(sampleAnswer.value))

/**
 * 教研范文：题库里给这张卡配的高分示范（机构编写，非模型输出）。
 * 与 sample_answer 的区别是「稳定性」——sample_answer 针对这次转写现写，
 * 可能今天好明天平庸；教研范文是同一个标准答案，可以拿来横向对照。
 * 闸门与后端 _clean_reference 同规则：中文丢弃、150–450 词以外丢弃。
 */
const referenceAnswer = computed(() => {
  const raw = String(report.value?.reference_answer || '').trim()
  if (!raw || hasCJK(raw)) return ''
  const words = countEnglishWords(raw)
  return words >= 150 && words <= 450 ? raw : ''
})
const referenceWordCount = computed(() => countEnglishWords(referenceAnswer.value))

/**
 * 答题骨架：这类问题分三步怎么答 + 一个填好的范例。
 * 与后端 answer_frames.clean_frame 同规则再闸一次（归档记录不会被后端重洗）：
 * 三步齐全、英文里不许有汉字、范例长度按 mode 定长。任一不过整块不渲染。
 */
const FRAME_WORDS: Record<string, [number, number]> = {
  drill_p1: [25, 90],
  drill_p3: [45, 140],
}
const answerFrame = computed(() => {
  const frame = report.value?.answer_frame
  if (!frame) return null
  const steps = (frame.steps || []).filter((s) => s && s.cn && s.en)
  if (steps.length !== 3) return null
  if (steps.some((s) => hasCJK(s.en))) return null
  const example = String(frame.example || '').trim()
  if (!example || hasCJK(example)) return null
  const mode = String(report.value?.mode || '')
  const [low, high] = FRAME_WORDS[mode] || [25, 140]
  const words = countEnglishWords(example)
  if (words < low || words > high) return null
  return { ...frame, steps, example, words }
})
const frameMeta = computed(() => {
  if (!answerFrame.value) return ''
  const part = report.value?.mode === 'drill_p3' ? 'PART 3' : 'PART 1'
  return `${part} · ${answerFrame.value.name_cn}`
})

/** 这次练的是哪道题。没有它，报告无法回看、无法和下一次对比。 */
const topicLine = computed(() => String(report.value?.topic || '').trim())

/**
 * 同义替换：考生用过、真题里出现过更具体说法的词。
 * 闸门与后端 clean_hints 同规则：词本身不能含中文，每组至少一个说法，最多四组。
 * 这里是渲染前第二道闸——归档记录是旧版本写进去的，不会再被后端重洗一遍。
 */
const vocabHints = computed(() => {
  const raw = report.value?.vocab_hints || []
  return raw
    .filter((item) => item && item.used && (item.alts || []).length)
    .filter((item) => !hasCJK(item.used) && !(item.alts || []).some((a) => hasCJK(a)))
    .map((item) => ({
      ...item,
      alts: item.alts.slice(0, 3),
      // 出处拼成一行：中文释义 · 剑14 听力。放在这里而不是模板里，
      // 是因为小程序模板里嵌套三元表达式既难读也容易被编译器报错。
      note: [
        item.zh || '同义',
        item.book
          ? `剑${item.book.replace('C', '')}${item.src === 'reading' ? ' 阅读' : ' 听力'}`
          : '',
      ]
        .filter(Boolean)
        .join(' · '),
    }))
    .slice(0, 4)
})

/* -------------------------------------------------- 转写全文 + 引文定位（B2）
 *
 * 三维评分里每格都挂着「你的原话」引文，后端逐条校验过它确实出自本次转写。
 * 但以前这句原话在页面上是孤立的：看不到它出现在独白的哪个位置，
 * 也就没法判断「我到底是怎么说的」，引文只能信、不能查。
 * 这里把转写按句切开展示，点引文滚到对应的那一句并高亮——
 * 让 6.0 变成可解释、可争辩的东西，这是 credibility 与 confidence 的分界。
 */
const transcriptOpen = ref(false)
const hitIndex = ref<number | null>(null)

/** 归一化后再比对：大小写、标点、连续空白都不该影响「是不是同一句」。 */
const normalizeQuote = (text: string) =>
  String(text || '')
    .toLowerCase()
    .replace(/[^a-z0-9\s']/g, ' ')
    .replace(/\s+/g, ' ')
    .trim()

const transcriptSentences = computed(() => {
  const raw = String(report.value?.transcript || '').replace(/\s+/g, ' ').trim()
  if (!raw) return [] as string[]
  // 按句末标点切，保留标点；切不动的整段当一句，不丢内容
  const parts = raw.match(/[^.!?]+[.!?]*/g) || [raw]
  return parts.map((s) => s.trim()).filter(Boolean)
})

const transcriptWords = computed(() => {
  const raw = String(report.value?.transcript || '').trim()
  return raw ? raw.split(/\s+/).filter(Boolean).length : 0
})

/** 有引文才值得提示「点引文可定位」，没有引文时这句提示是噪音 */
const hasEvidence = computed(() =>
  (report.value?.dimensions || []).some((d) => (d.evidence || []).length > 0),
)

/**
 * 滚到某一句。用「元素位置 + 当前滚动量」自己算目标值，而不是
 * `pageScrollTo({ selector })`：后者在 H5 上会忽略 `offsetTop`，
 * 高亮句正好贴在屏幕最上沿（实测 rect.top ≈ 0），既难看又容易被导航条压住。
 */
const scrollToSentence = (idx: number) => {
  const query = uni.createSelectorQuery()
  query.select(`#tr-sent-${idx}`).boundingClientRect()
  query.selectViewport().scrollOffset()
  query.exec((res: any[]) => {
    const rect = res?.[0]
    const viewport = res?.[1]
    if (!rect || !viewport) return
    const target = Math.max(0, Number(viewport.scrollTop || 0) + Number(rect.top || 0) - 120)
    uni.pageScrollTo({ scrollTop: target, duration: 260 })
  })
}

const locateQuote = (quote: string) => {
  const needle = normalizeQuote(quote)
  if (!needle) return
  // 先整句匹配；模型偶尔把两句连在一起引，退一步取前 8 个词再找
  const sentences = transcriptSentences.value
  let idx = sentences.findIndex((s) => normalizeQuote(s).includes(needle))
  if (idx < 0) {
    const short = needle.split(' ').slice(0, 8).join(' ')
    if (short) idx = sentences.findIndex((s) => normalizeQuote(s).includes(short))
  }
  if (idx < 0) return
  hitIndex.value = idx
  transcriptOpen.value = true
  // 等展开后的 DOM 落地再量位置，否则量到的还是收起状态的高度
  nextTick(() => setTimeout(() => scrollToSentence(idx), 50))
}

const TYPE_LABELS: Record<CorrectionType, string> = {
  grammar: '语法',
  vocab: '词汇',
  coherence: '连贯',
}
const typeLabel = (t?: CorrectionType) => (t ? TYPE_LABELS[t] : '')

/** 第四格只放客观测量值，且逐条可读；拿不到的项不占位 */
const pronounceMetrics = computed(() => {
  const m = report.value?.pronunciation?.metrics || {}
  const rows: { k: string; v: string }[] = []
  if (m.wpm != null) rows.push({ k: '语速', v: `${m.wpm} wpm` })
  if (m.long_pause_count != null) rows.push({ k: '长停顿', v: `${m.long_pause_count} 次` })
  if (m.speech_ratio != null) rows.push({ k: '有效发言', v: `${Math.round(m.speech_ratio * 100)}%` })
  return rows
})

const measured = computed(() => report.value?.measured)
const rhythmRows = computed(() => {
  const m = measured.value
  if (!m) return [] as { k: string; v: string }[]
  const rows: { k: string; v: string }[] = []
  if (m.wpm_avg != null) rows.push({ k: '平均语速', v: `${m.wpm_avg} wpm` })
  if (m.wpm_min_15s != null) rows.push({ k: '最慢 15 秒', v: `${m.wpm_min_15s} wpm` })
  if (m.wpm_max_15s != null) rows.push({ k: '最快 15 秒', v: `${m.wpm_max_15s} wpm` })
  if (m.pause_long_count != null) rows.push({ k: '长停顿（>2 秒）', v: `${m.pause_long_count} 次` })
  if (m.pause_max_ms != null) rows.push({ k: '最长停顿', v: `${(m.pause_max_ms / 1000).toFixed(1)} 秒` })
  if (m.words != null) rows.push({ k: '词数', v: `${m.words}` })
  return rows
})

const part2 = computed(() => report.value?.part2)
const silences = computed(() => (part2.value?.gap_markers || []).map((g) => g.at_sec))
const part2DiffText = computed(() => {
  const p = part2.value
  if (!p?.speak_sec || !p?.target_sec) return '—'
  const diff = p.target_sec - p.speak_sec
  return diff >= 0 ? `-${diff} 秒` : `+${-diff} 秒`
})
const part2Quote = computed(() => {
  const p = part2.value
  if (!p?.speak_sec || !p?.target_sec) return ''
  const gapSec = p.target_sec - p.speak_sec
  if (gapSec <= 0) return `你说了 ${fmtClock(p.speak_sec)}，说满了 2 分钟。`
  return `你说了 ${fmtClock(p.speak_sec)}，比 ${fmtClock(p.target_sec)} 少 ${gapSec} 秒。`
})

const nextTask = computed(() => report.value?.next_task)
const metaLine = computed(() => {
  const m = report.value?.meta || {}
  const parts: string[] = []
  if (report.value?.id) parts.push(report.value.id)
  if (m.asr) parts.push(`ASR ${m.asr}`)
  if (m.assessor) parts.push(`评估 ${m.assessor}`)
  if (m.rubric_version) parts.push(m.rubric_version)
  return parts.join(' · ')
})
const caliber = computed(() => report.value?.meta?.text_mode
  ? '文本作答 · 无语音测量数据'
  : '3 项平均 · 不含发音')

/** 口径展开里的算式第 1 行（把拼装放到 computed，避免模板里做字符串运算） */
const howLine1 = computed(() => {
  const nums = dimensions.value.map((d) => Number(d.band).toFixed(1))
  if (!nums.length) return '1. 三项平均：本次没有三维评分数据。'
  const sum = nums.join(' + ')
  return mean.value != null
    ? `1. 三项平均：${sum} ÷ 3 = ${mean.value.toFixed(2)}`
    : `1. 三项平均：${sum} ÷ 3`
})
const howLine2 = computed(
  () => `2. 按雅思 .25 / .75 规则取到最近的 0.5 分档 = ${band.value == null ? '—' : Number(band.value).toFixed(1)}`,
)

/* ---------------------------------------------------------------- 录音回放 */
const playing = ref(false)
const position = ref(0)
const audioDuration = ref(0)
let audio: UniApp.InnerAudioContext | null = null

const audioSrc = computed(() => reportAudioUrl(report.value?.audio_url))
const positionText = computed(() => fmtClock(position.value) || '0:00')
const durationText = computed(() => fmtClock(audioDuration.value || report.value?.duration_sec || 0) || '0:00')
const progressWidth = computed(() => {
  const total = audioDuration.value || report.value?.duration_sec || 0
  if (!total) return 0
  return Math.min(100, (position.value / total) * 100)
})

const setupAudio = async () => {
  if (!audioSrc.value) return
  // 小程序端先下到本地临时文件再播，避免媒体通道的域名校验差异
  const playable = await resolvePlayableAudio(audioSrc.value)
  audio = uni.createInnerAudioContext()
  audio.src = playable
  audio.onCanplay(() => {
    audioDuration.value = audio?.duration || 0
  })
  audio.onTimeUpdate(() => {
    position.value = audio?.currentTime || 0
  })
  audio.onEnded(() => {
    playing.value = false
    position.value = 0
  })
  audio.onError(() => {
    playing.value = false
    uni.showToast({ title: '录音播放失败', icon: 'none' })
  })
}

const togglePlay = () => {
  if (!audio) return
  if (playing.value) {
    audio.pause()
    playing.value = false
    return
  }
  audio.play()
  playing.value = true
}

/* ---------------------------------------------------------------- 数据加载 */
const load = async (recordId?: string) => {
  loading.value = true
  try {
    // __ENABLE_PREVIEW__ 是构建期字面量：默认构建下这是死分支，
    // 连同 previewReport / PREVIEW_REPORT 一起被 rollup 摇掉
    if (__ENABLE_PREVIEW__ && preview.value) {
      report.value = previewReport()
      return
    }
    const res = await fetchIeltsReport(recordId)
    report.value = res.report
    if (report.value && !recordId) {
      /**
       * TODO(backend): B5 由后端下发 mode。现在 fromPracticeReport 把 mode 留空，
       * 于是「PART N · ESTIMATE」永远退化成 ESTIMATED BAND，单 Part 快练会冒充总分。
       * 这里用 exam 提交时写下的本地 mode 补上，只影响标签文案与「再次练习」的跳转，
       * 不参与任何计分——归档记录（带 record_id）不读本地状态，避免串号。
       */
      try {
        const localMode = uni.getStorageSync('yanlianExamMode') as string
        if (localMode) report.value.mode = localMode as typeof report.value.mode
      } catch {
        /* 读不到就保持空，标签退化为 ESTIMATED BAND，不编造 */
      }
    }
    if (report.value) setupAudio()
  } catch (error) {
    if (handleActivationError(error)) return
    uni.showToast({ title: (error as Error).message || '报告加载失败', icon: 'none' })
  } finally {
    loading.value = false
  }
}

/* ---------------------------------------------------------------- 导航 */
const goBack = () => goBackOrHome()

// 再次练习：同一题重录（沿用 practice-report 的 redirectTo，避免退回录音态）
const retry = () => {
  // 原 mode 直接复用：兜底成 drill_p2 会让 Part 1/3 的报告点「再次练习」跳错模式
  const mode = report.value?.mode || 'drill_p2'
  uni.redirectTo({ url: '/pages/exam/exam?mode=' + mode })
}

// 换一题：进题库自己挑一张卡，比「回首页重新被推一道题」可控得多
const nextOne = () => uni.navigateTo({ url: '/pages/topics/topics' })

/**
 * 「就练这个」按后端下发的 next_task 跳（text / mode / script_id）。
 * 以前硬编码 drill_p2：报告写的是 Part 1 的事，点下去却去练 Part 2；
 * 老记录里 next_task 只有 text（没有 mode），退回到本次报告的模式，
 * 再没有就用首页那个入口（drill_p1）——三轮兜底都比写死 Part 2 更接近用户在做的事。
 */
const practiceThis = () => {
  const task = nextTask.value
  const mode = task?.mode || report.value?.mode || 'drill_p1'
  const query = [`mode=${mode}`]
  if (task?.script_id) query.push(`script=${encodeURIComponent(task.script_id)}`)
  uni.redirectTo({ url: `/pages/exam/exam?${query.join('&')}` })
}

onLoad(async (options: any) => {
  // 报告是训练产物，未激活不能看（deep link 进来也要拦；preview 构建除外）
  if (!isPreviewRequest(options) && !(await guardEntry())) return
  // 构建开关 + 显式参数双条件，缺一不可（见 ielts-api.ts 的 PREVIEW_ENABLED 说明）
  preview.value = isPreviewRequest(options)
  load(options?.record_id)
})
onUnload(() => {
  audio?.destroy()
  audio = null
})
</script>

<template>
  <view class="report">
    <view :style="sbStyle" />

    <!-- 自定义导航：左 ‹ + 页名，右侧留 180rpx 给微信胶囊 -->
    <view class="nav">
      <view class="nav__back" hover-class="nav__back--pressed" :hover-stay-time="80" @click="goBack">
        <view class="nav__chevron" />
      </view>
      <view class="nav__title">
        <text class="nav__label">REPORT</text>
        <text class="nav__cn">训练报告</text>
      </view>
      <view class="nav__space" />
    </view>

    <view class="report__inner">
      <text v-if="preview" class="report__preview">PREVIEW · 示例数据，非真实成绩</text>

      <!-- 加载态：3 枚墨点呼吸，不用 spinner -->
      <view v-if="loading" class="loading">
        <view class="loading__dots">
          <view class="loading__dot" />
          <view class="loading__dot" />
          <view class="loading__dot" />
        </view>
        <text class="loading__txt">正在读取报告</text>
      </view>

      <template v-else-if="report">
        <!-- 0. 这次练的是哪道题：没有这一行，报告看不出练了什么，无法回看、无法对比 -->
        <view v-if="topicLine" class="task">
          <text class="task__label">THIS TASK</text>
          <text class="task__text">{{ topicLine }}</text>
        </view>

        <!-- 1. 总分块：全屏唯一双规则线 -->
        <band-total
          v-if="hasBand"
          :label="totalLabel"
          :band="band"
          :descriptor="descriptor"
          :target="target"
          :gap="gap"
          :date-text="report.created_at"
          :duration-text="fmtClock(report.duration_sec)"
          :caliber="caliber"
        />

        <!-- 没有 band：不画双规则线（没有结果就不许用这个符号） -->
        <view v-else class="noband">
          <view class="noband__rule" />
          <text class="noband__title">这份记录还没有 band 分数</text>
          <text class="noband__hint">评分维度已升级为雅思三项制，重新完成一次练习即可拿到。</text>
        </view>

        <!-- 2. 口径说明：默认一行，点开才展开 -->
        <view v-if="hasBand" class="how">
          <view class="how__head">
            <text class="how__caliber">3 项平均 · 不含发音</text>
            <text class="how__link" @click="showHow = !showHow">
              {{ showHow ? '收起' : '怎么算的？' }}
            </text>
          </view>
          <view v-if="showHow" class="how__body">
            <text class="how__line">{{ howLine1 }}</text>
            <text class="how__line">{{ howLine2 }}</text>
            <text class="how__line">3. 发音项需要音素级评测，当前未接入；接入后总分改为四项平均。</text>
          </view>
        </view>

        <!-- 3. 三维评分：每个刻度尺下面必须有引文块点评 + 原文证据 -->
        <yl-section v-if="dimensions.length" label="CRITERIA" :meta="`${dimensions.length} 项`">
          <band-bar
            v-for="d in dimensions"
            :key="d.key"
            :label-en="d.label_en"
            :label-cn="d.label_cn"
            :band="d.band"
            :target="target"
            :comment="d.comment"
            :evidence="d.evidence"
            @locate="locateQuote"
          />
        </yl-section>

        <!-- 3b. 做得好的地方：报告第一个「我能学走的正面结论」 -->
        <yl-section v-if="highlights.length" label="STRENGTHS" meta="做得好的地方">
          <view v-for="(item, i) in highlights" :key="i" class="hl">
            <view class="hl__mark" />
            <text class="hl__text">{{ item }}</text>
          </view>
        </yl-section>

        <!-- 3c. 下一步改什么：编号是因为它们是可执行动作，不是评价 -->
        <yl-section v-if="improvements.length" label="IMPROVEMENTS" :meta="`${improvements.length} 条`">
          <view v-for="(item, i) in improvements" :key="i" class="imp">
            <text class="imp__n">{{ i + 1 }}</text>
            <text class="imp__text">{{ item }}</text>
          </view>
        </yl-section>

        <!-- 3d. 同义替换：把「词汇」从分数变成可换的说法。
             数据出自剑 10–20 真题的同义替换表，所以只算「真题里这样换过」，不是「必须这样换」 -->
        <yl-section v-if="vocabHints.length" label="VOCAB" :meta="`${vocabHints.length} 组同义替换`">
          <view v-for="(hint, i) in vocabHints" :key="i" class="vh">
            <view class="vh__line">
              <text class="vh__used">{{ hint.used }}</text>
              <text class="vh__arrow">→</text>
              <text class="vh__alts">{{ hint.alts.join(' / ') }}</text>
            </view>
            <text class="vh__note">{{ hint.note }}</text>
          </view>
          <text class="vh__caveat">出自剑 10–20 真题的同义替换表；换用时留意词性与语境。</text>
        </yl-section>

        <!-- 4. 第四格：有位置、无读数 -->
        <criterion-absent
          v-if="report.pronunciation"
          :measures="pronounceMetrics"
          :note="report.pronunciation.metrics
            ? '这些是录音的客观测量，不代表发音水平。'
            : '本次录音没有可展示的客观测量数据。'"
        />

        <!-- 5. 逐句批改：原文（朱砂下划 + 左侧短竖）/ 改写 / 原因 -->
        <yl-section
          v-if="corrections.length"
          label="CORRECTIONS"
          :meta="`共 ${corrections.length} 处`"
        >
          <view v-for="(it, i) in corrections" :key="i" class="corr">
            <view class="corr__origin">
              <view class="corr__bar" />
              <text class="corr__origin-txt">{{ it.original }}</text>
            </view>
            <view class="corr__fix">
              <text class="corr__fix-txt">{{ it.revised }}</text>
            </view>
            <view v-if="it.reason" class="corr__reason">
              <yl-quote :text="it.reason" />
            </view>
            <text v-if="it.type" class="corr__type">{{ typeLabel(it.type) }}</text>
          </view>
        </yl-section>

        <!-- 5a. 转写全文：评分依据里的引文要能在这里找到出处，否则只能信、不能查。
             默认收起——报告的主体是结论，全文是备查，摊开会把结论压没 -->
        <yl-section
          v-if="transcriptSentences.length"
          label="TRANSCRIPT"
          :meta="`${transcriptWords} 词`"
        >
          <view class="tr__bar" @tap="transcriptOpen = !transcriptOpen">
            <text class="tr__bar-txt">{{ transcriptOpen ? '收起原文' : '展开原文' }}</text>
            <text v-if="hasEvidence" class="tr__bar-hint">点上面任何一句引文，都会跳到这里的那一句</text>
          </view>
          <view v-if="transcriptOpen" class="tr">
            <text
              v-for="(s, i) in transcriptSentences"
              :id="'tr-sent-' + i"
              :key="i"
              class="tr__s"
              :class="{ 'tr__s--hit': hitIndex === i }"
            >{{ s }}</text>
          </view>
        </yl-section>

        <!-- 5b. 示范答案：逐句批改讲「这句怎么改」，示范答案讲「整题怎么说」。
             两道闸（语言 / 按 mode 定长）都在 sampleAnswer 里，不合规整块不出现 -->
        <yl-section v-if="sampleAnswer" label="SAMPLE" :meta="`${sampleWordCount} 词`">
          <text class="sample">{{ sampleAnswer }}</text>
        </yl-section>

        <!-- 5c. 教研范文：同一道题的「标准答案」，来自题库（机经库），不是模型写的。
             AI 示范答案讲「你这次该怎么改」，范文讲「这道题说到位是什么样」。 -->
        <yl-section
          v-if="referenceAnswer"
          label="REFERENCE"
          :meta="`教研范文 · ${referenceWordCount} 词`"
        >
          <text class="sample sample--ref">{{ referenceAnswer }}</text>
        </yl-section>

        <!-- 5d. 答题骨架：上面几节讲「这次说得怎么样」，这一节讲「这类问题下次怎么开口」。
             来自后端静态骨架库（按问句类型判定），同一类问题每次给同样的结构。 -->
        <yl-section v-if="answerFrame" label="STRUCTURE" :meta="frameMeta">
          <view v-if="answerFrame.question" class="frame__q">
            <text class="frame__q-label">题目</text>
            <text class="frame__q-text">{{ answerFrame.question }}</text>
          </view>
          <view v-for="(step, i) in answerFrame.steps" :key="i" class="frame__step">
            <text class="frame__n">{{ i + 1 }}</text>
            <view class="frame__body">
              <text class="frame__cn">{{ step.cn }}</text>
              <text class="frame__en">{{ step.en }}</text>
            </view>
          </view>
          <view class="frame__example">
            <text class="frame__ex-label">填好的范例 · {{ answerFrame.words }} 词</text>
            <text class="frame__ex-text">{{ answerFrame.example }}</text>
            <!-- 范例是按类型写的通用示范，话题不一定和本题相同。不说明会让人以为答偏了 -->
            <text class="frame__ex-note">示例话题与本题不同，对照的是这三步怎么用。</text>
          </view>
          <text v-if="answerFrame.trap" class="frame__trap">常见错法 · {{ answerFrame.trap }}</text>
        </yl-section>

        <!-- 6. Part 2 时长：只放实测（TimeScale + 等宽数值行），整节同源 -->
        <yl-section v-if="part2 && part2.speak_sec != null" label="PART 2 · 时长" source="实测">
          <time-scale
            :duration-sec="part2.speak_sec"
            :target-sec="part2.target_sec || 120"
            :silences="silences"
            left-label="0:00"
            :right-label="fmtClock(part2.target_sec || 120)"
          />
          <view class="kv-list">
            <view class="kv">
              <text class="kv__k">实际独白</text>
              <text class="kv__v">{{ fmtClock(part2.speak_sec) }}</text>
            </view>
            <view class="kv">
              <text class="kv__k">目标</text>
              <text class="kv__v">{{ fmtClock(part2.target_sec || 120) }}</text>
            </view>
            <view class="kv">
              <text class="kv__k">差值</text>
              <text class="kv__v">{{ part2DiffText }}</text>
            </view>
          </view>
        </yl-section>

        <!-- 结论是 AI 解释、与上面的实测不同源，必须另起一块，不能塞进带「实测」来源词的节 -->
        <view v-if="part2Quote" class="part2__conclusion">
          <yl-quote :text="part2Quote" />
        </view>

        <!-- 7. 节奏：来源写在章节标题里（RHYTHM · 实测），不占「全屏 ≤2 枚来源标签」的名额；
             本节内只有实测值，不许混 AI 评语 -->
        <yl-section v-if="rhythmRows.length" label="RHYTHM" source="实测">
          <view v-for="row in rhythmRows" :key="row.k" class="kv">
            <text class="kv__k">{{ row.k }}</text>
            <text class="kv__v">{{ row.v }}</text>
          </view>
        </yl-section>

        <!-- 8. 下次练习：一条具体任务，不给三条泛泛建议 -->
        <yl-section v-if="nextTask" label="NEXT" meta="下次练习">
          <yl-quote :text="nextTask.text" />
          <view class="next__action">
            <!-- 一屏只有一个主按钮（在底部固定条），这里用文字按钮 -->
            <yl-button kind="text" label="就练这个 →" @press="practiceThis" />
          </view>
        </yl-section>

        <!-- 9. 录音回放 -->
        <yl-section v-if="audioSrc" label="RECORDING" meta="录音回放">
          <view class="player">
            <view class="player__btn" hover-class="player__btn--pressed" :hover-stay-time="80" @click="togglePlay">
              <view v-if="!playing" class="player__play" />
              <view v-else class="player__pause">
                <view class="player__pause-bar" />
                <view class="player__pause-bar" />
              </view>
            </view>
            <view class="player__body">
              <view class="player__track">
                <view class="player__fill" :style="{ width: progressWidth + '%' }" />
              </view>
              <text class="player__time">{{ positionText }} / {{ durationText }}</text>
            </view>
          </view>
        </yl-section>

        <!-- 10. 元信息与声明：放最后，用 caption，不放在顶部道歉 -->
        <yl-section label="METADATA" meta="报告信息">
          <view v-if="metaLine" class="meta-line">
            <yl-meta :text="metaLine" />
          </view>
          <text class="foot">
            等宽字段为读数，引文块为 AI 评语。三维分数由 AI 依据你的口语文本评估，总分按雅思取整规则换算，不含发音项。
          </text>
          <text class="foot">本报告用于练习参考，不是官方成绩，也不构成对真实考试结果的预测。</text>
        </yl-section>
      </template>

      <!-- 空状态：一段最多两句，第一句陈述事实，第二句说明会发生什么 -->
      <view v-else class="empty">
        <view class="empty__rule" />
        <text class="empty__t1">还没有可以显示的报告。</text>
        <text class="empty__t2">完成一次快练后，这里会生成成绩单。</text>
        <view class="empty__act">
          <yl-button kind="text" label="回首页开始练习 →" @press="goBack" />
        </view>
      </view>
    </view>

    <!-- 11. 底部固定条：一屏一个主按钮 -->
    <view v-if="report && !loading" class="bar">
      <view class="bar__rule" />
      <view class="bar__second">
        <yl-button kind="secondary" label="再次练习" @press="retry" />
      </view>
      <view class="bar__main">
        <yl-button kind="primary" label="换一题" @press="nextOne" />
      </view>
    </view>
  </view>
</template>

<style lang="scss" scoped>
.report {
  @include page-shell;
  padding-bottom: calc(200rpx + env(safe-area-inset-bottom));
}

.report__inner {
  padding: $page-top $page-x 0;
}

/* 附录 C.20：浅底条而不是一行小字 —— 截图转发后也必须被看见。
   禁朱砂（不是错误/录音中/未达标）、禁 ink-900 反白条（调试标记不配最重的强调）。 */
.report__preview {
  display: block;
  padding: $sp-2 $sp-4;
  background: $paper-200;
  margin-bottom: $sp-4;
  @include meta;
  color: $ink-600;
}

/* ---------------- 导航 ---------------- */
.nav {
  display: flex;
  align-items: center;
  height: $nav-h;
  padding: 0 $page-x;
}

.nav__back {
  display: flex;
  align-items: center;
  justify-content: flex-start;
  width: 88rpx;
  height: 88rpx;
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
  flex-direction: column;
  align-items: center;
}

.nav__label {
  @include label;
}

.nav__cn {
  font-family: $font-cn;
  font-size: $fs-body;
  font-weight: $fw-semibold;
  color: $ink-900;
  line-height: $lh-h3;
}

.nav__space {
  width: 180rpx; /* 微信右上角胶囊占位 */
}

/* ---------------- 加载态 ---------------- */
.loading {
  display: flex;
  flex-direction: column;
  align-items: center;
  padding: $sp-11 0;
}

.loading__dots {
  display: flex;
}

.loading__dot {
  width: 8rpx;
  height: 8rpx;
  border-radius: 50%;
  background-color: $ink-900;
  margin-right: $sp-2;
  animation: yl-breathe 1.2s $ease-out infinite;
}

.loading__dot:nth-child(2) {
  animation-delay: 150ms;
}

.loading__dot:nth-child(3) {
  animation-delay: 300ms;
  margin-right: 0;
}

@keyframes yl-breathe {
  0%,
  100% {
    opacity: 0.2;
  }
  50% {
    opacity: 1;
  }
}

.loading__txt {
  margin-top: $sp-5;
  font-family: $font-cn;
  font-size: $fs-body-sm;
  color: $ink-600;
}

/* ---------------- 无 band 占位 ---------------- */
.noband {
  padding: $sp-7 0 $sp-6;
}

.noband__rule {
  @include hairline($border-hairline);
  margin-bottom: $sp-6;
}

.noband__title {
  display: block;
  font-family: $font-cn;
  font-size: $fs-h3;
  font-weight: $fw-semibold;
  color: $ink-900;
}

.noband__hint {
  display: block;
  margin-top: $sp-2;
  font-family: $font-cn;
  font-size: $fs-body-sm;
  line-height: $lh-body;
  color: $ink-600;
}

/* ---------------- 口径说明 ---------------- */
.how {
  padding-bottom: $sp-2;
}

.how__head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
}

.how__caliber {
  @include meta;
  font-variant-numeric: tabular-nums;
}

.how__link {
  @include meta;
  color: $ink-900;
  text-decoration: underline;
  text-underline-offset: 6rpx;
  text-decoration-thickness: 1px;
}

.how__body {
  margin-top: $sp-3;
}

.how__line {
  display: block;
  font-family: $font-cn;
  font-size: $fs-caption;
  line-height: $lh-body;
  color: $ink-600;
}

/* ---------------- 本次题目 ---------------- */
/* 顶部一行题面：等宽小标签 + 英文题面。刻意不做成卡片——
   报告的主角是分数，这一行只是「说的是哪道题」的注脚。 */
.task {
  margin-bottom: $sp-5;
}

.task__label {
  @include label;
  display: block;
}

.task__text {
  display: block;
  margin-top: $sp-2;
  font-family: $font-en;
  font-size: $fs-body-sm;
  line-height: $lh-body;
  color: $ink-700;
  max-width: $prose-max;
}

/* ---------------- 做得好的地方 / 下一步改什么 ---------------- */
.hl {
  display: flex;
  align-items: flex-start;
  margin-bottom: $sp-3;
}

.hl:last-child {
  margin-bottom: 0;
}

/* 12rpx 墨色短横做项目符号：不用对勾图标（图标库不在设计系统里），
   也不上朱砂（朱砂在这套系统里是错误/录音中/未达标） */
.hl__mark {
  width: 12rpx;
  height: 1px;
  margin-top: 22rpx;
  margin-right: $sp-4;
  background-color: $ink-900;
  flex-shrink: 0;
}

.hl__text {
  flex: 1;
  font-family: $font-cn;
  font-size: $fs-body-sm;
  line-height: $lh-body;
  color: $ink-700;
}

.imp {
  display: flex;
  align-items: flex-start;
  margin-bottom: $sp-3;
}

.imp:last-child {
  margin-bottom: 0;
}

.imp__n {
  @include num($fs-caption, $fw-medium);
  width: 32rpx;
  flex-shrink: 0;
  line-height: $lh-body;
  color: $ink-500;
}

.imp__text {
  flex: 1;
  font-family: $font-cn;
  font-size: $fs-body-sm;
  line-height: $lh-body;
  color: $ink-700;
}

/* ---------------- 示范答案 ---------------- */
/* 英文正文走 $font-en：中文字体渲染英文会让字形发虚、字重不准。
   行高取引文块的 1.9，是因为这一段是「要读进去、最好跟读」的文本。 */
.sample {
  display: block;
  font-family: $font-en;
  font-size: $fs-body-sm;
  line-height: $lh-loose;
  color: $ink-800;
  max-width: $prose-max;
}

/* 教研范文：与 AI 示范答案同一套排版，但左边加一道细线——
   一眼能看出「这是标准答案」而不是「这是针对我说的改法」 */
.sample--ref {
  padding-left: $sp-4;
  border-left: 1px solid $paper-300;
}

/* ---------------- 同义替换 ----------------
   一行两组信息：英文的「你用的 → 真题里的说法」在上，中文释义与出处在下。
   不用箭头图标，直接用字符 →：这一节的重点是词，图标只会多一个要解释的符号。 */
.vh {
  margin-bottom: $sp-3;
}

.vh:last-of-type {
  margin-bottom: 0;
}

.vh__line {
  display: flex;
  align-items: baseline;
  flex-wrap: wrap;
}

.vh__used {
  font-family: $font-en;
  font-size: $fs-body-sm;
  color: $ink-500;
}

.vh__arrow {
  margin: 0 $sp-2;
  font-family: $font-en;
  font-size: $fs-body-sm;
  color: $ink-500;
}

.vh__alts {
  font-family: $font-en;
  font-size: $fs-body-sm;
  font-weight: $fw-medium;
  color: $ink-900;
}

.vh__note {
  display: block;
  margin-top: $sp-1;
  font-family: $font-cn;
  font-size: $fs-caption;
  line-height: $lh-body;
  color: $ink-500;
}

.vh__caveat {
  display: block;
  margin-top: $sp-4;
  font-family: $font-cn;
  font-size: $fs-caption;
  line-height: $lh-body;
  color: $ink-500;
}

/* ---------------- 答题骨架 ----------------
   三步用序号 + 两句一组：中文讲「做什么」，英文是能直接套的句式。
   英文句走 $font-en，且刻意用等宽感的空位符 ___，让人一眼看出哪里要填自己的词。 */
.frame__q {
  padding-bottom: $sp-4;
  margin-bottom: $sp-4;
  border-bottom: 1px solid $paper-200;
}

.frame__q-label {
  @include label;
  display: block;
}

.frame__q-text {
  display: block;
  margin-top: $sp-2;
  font-family: $font-en;
  font-size: $fs-body-sm;
  line-height: $lh-body;
  color: $ink-700;
  max-width: $prose-max;
}

.frame__step {
  display: flex;
  align-items: flex-start;
  margin-bottom: $sp-4;
}

.frame__step:last-of-type {
  margin-bottom: 0;
}

.frame__n {
  @include num($fs-caption, $fw-medium);
  width: 32rpx;
  flex-shrink: 0;
  line-height: $lh-body;
  color: $ink-500;
}

.frame__body {
  flex: 1;
}

.frame__cn {
  display: block;
  font-family: $font-cn;
  font-size: $fs-body-sm;
  line-height: $lh-body;
  color: $ink-700;
}

.frame__en {
  display: block;
  margin-top: $sp-1;
  font-family: $font-en;
  font-size: $fs-body-sm;
  line-height: $lh-body;
  color: $ink-900;
}

.frame__example {
  margin-top: $sp-5;
  padding: $sp-4;
  background-color: $paper-100;
}

.frame__ex-label {
  @include meta;
  display: block;
  margin-bottom: $sp-2;
}

.frame__ex-text {
  display: block;
  font-family: $font-en;
  font-size: $fs-body-sm;
  line-height: $lh-loose;
  color: $ink-800;
  max-width: $prose-max;
}

.frame__ex-note {
  display: block;
  margin-top: $sp-3;
  font-family: $font-cn;
  font-size: $fs-caption;
  line-height: $lh-body;
  color: $ink-500;
}

/* 常见错法用 caption 级灰字：它是提醒，不该和骨架正文抢注意力 */
.frame__trap {
  display: block;
  margin-top: $sp-4;
  font-family: $font-cn;
  font-size: $fs-caption;
  line-height: $lh-body;
  color: $ink-500;
}

/* ---------------- 转写全文（备查，默认收起） ---------------- */
.tr__bar {
  display: flex;
  flex-direction: column;
  padding-bottom: $sp-2;
}

.tr__bar-txt {
  font-size: $fs-body-sm;
  line-height: $lh-tight;
  color: $accent-700;
}

.tr__bar-hint {
  @include meta;
  margin-top: $sp-1;
}

.tr {
  margin-top: $sp-4;
}

/* 一句一行：定位靠的是「这一句被高亮」，行内高亮在小程序里会串行 */
.tr__s {
  display: block;
  padding: $sp-1 0 $sp-1 $sp-3;
  font-family: $font-en;
  font-size: $fs-body-sm;
  line-height: $lh-loose;
  color: $ink-700;
  border-left: 3rpx solid transparent;
}

.tr__s--hit {
  background: $accent-100;
  border-left-color: $accent-500;
  color: $ink-900;
}

/* ---------------- 逐句批改 ---------------- */
/* 每个错处仍是「原文 / 改写 / 原因」三行结构，逐句批改整节已经是白卡（yl-section），
   所以条与条之间只用行距分隔，不再嵌套第二层卡片。最后一条去掉多余的下留白，
   否则卡内底部会出现「内边距 + 64rpx」的双份空白。 */
.corr {
  padding-bottom: $sp-6;
  margin-bottom: $sp-6;
}

.corr:last-child {
  padding-bottom: 0;
  margin-bottom: 0;
}

.corr__origin {
  display: flex;
  align-items: stretch;
}

.corr__bar {
  width: 3rpx;
  background-color: $accent-500;
  margin-right: $sp-3;
  flex-shrink: 0;
}

.corr__origin-txt {
  flex: 1;
  font-family: $font-en;
  font-size: 28rpx; /* 中英混排：英文降一档，避免视觉上「跳出来」 */
  line-height: $lh-body;
  color: $ink-700;
  text-decoration: underline;
  text-decoration-color: $accent-500;
  text-decoration-thickness: 1px;
  text-underline-offset: 6rpx;
}

.corr__fix {
  margin-top: $sp-2;
  padding-left: $sp-6;
}

.corr__fix-txt {
  font-family: $font-en;
  font-size: 28rpx;
  line-height: $lh-body;
  color: $ink-900;
}

.corr__reason {
  display: block;
  margin-top: $sp-3;
  padding-left: $sp-6;
}

.corr__type {
  display: block;
  margin-top: $sp-2;
  padding-left: $sp-6;
  @include meta;
  color: $ink-600;
}

/* ---------------- Part 2 时长 ---------------- */
.kv-list {
  margin-top: $sp-5;
}

.part2__conclusion {
  margin-top: $sp-5;
  padding: $sp-5 $sp-6;
  background: $paper-000;
  border-radius: $r-0;
  box-shadow: $shadow-card;
}

/* ---------------- 实测 key-value ---------------- */
.kv {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  height: 44rpx;
}

.kv__k {
  font-family: $font-cn;
  font-size: 24rpx;
  color: $ink-600;
}

.kv__v {
  font-family: $font-meta;
  font-size: 24rpx;
  letter-spacing: $ls-meta;
  font-variant-numeric: tabular-nums;
  color: $ink-900;
}

/* ---------------- 下次练习 ---------------- */
.next__action {
  margin-top: $sp-4;
}

/* ---------------- 录音回放 ---------------- */
.player {
  display: flex;
  align-items: center;
}

.player__btn {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 88rpx;
  height: 88rpx;
  flex-shrink: 0;
  border: 1px solid $ink-900;
  border-radius: $r-full;
}

.player__btn--pressed {
  background-color: $paper-200;
}

/* 播放/暂停用纯 CSS 图形，不用图标字体、不用 SVG */
.player__play {
  width: 0;
  height: 0;
  margin-left: 6rpx;
  border-top: 12rpx solid transparent;
  border-bottom: 12rpx solid transparent;
  border-left: 18rpx solid $ink-900;
}

.player__pause {
  display: flex;
}

.player__pause-bar {
  width: 6rpx;
  height: 22rpx;
  background-color: $ink-900;
  margin-right: 6rpx;
}

.player__pause-bar:last-child {
  margin-right: 0;
}

.player__body {
  flex: 1;
  margin-left: $sp-5;
}

.player__track {
  height: 4rpx;
  background-color: $paper-200;
}

.player__fill {
  height: 4rpx;
  background-color: $ink-900;
  transition: width $dur-base $ease-linear;
}

.player__time {
  display: block;
  margin-top: $sp-3;
  text-align: right;
  @include meta;
  font-variant-numeric: tabular-nums;
}

/* ---------------- 元信息与声明 ---------------- */
.meta-line {
  display: block;
  @include meta;
  margin-bottom: $sp-3;
}

.foot {
  display: block;
  font-family: $font-cn;
  font-size: $fs-caption;
  line-height: $lh-body;
  color: $ink-600;
}

.foot + .foot {
  margin-top: $sp-3;
}

/* ---------------- 空状态 ---------------- */
/* 空状态是整页唯一的实体块，收成一张卡，避免蓝底上一段孤零零的文字 */
.empty {
  display: flex;
  flex-direction: column;
  align-items: center;
  margin-top: $sp-8;
  padding: $sp-9 $sp-6;
  background: $paper-000;
  border-radius: $r-0;
  box-shadow: $shadow-card;
}

.empty__rule {
  width: 240rpx;
  @include hairline($paper-300);
  margin-bottom: $sp-7;
}

.empty__t1 {
  font-family: $font-cn;
  font-size: $fs-body-sm;
  line-height: $lh-body;
  color: $ink-600;
}

.empty__t2 {
  margin-top: $sp-2;
  text-align: center;
  font-family: $font-cn;
  font-size: $fs-caption;
  line-height: $lh-body;
  color: $ink-500;
}

.empty__act {
  margin-top: $sp-5;
}

/* ---------------- 底部固定条 ---------------- */
.bar {
  position: fixed;
  left: 0;
  right: 0;
  bottom: 0;
  z-index: $z-bar;
  display: flex;
  align-items: center;
  background-color: $bg-page;
  padding: $sp-5 $page-x;
  @include safe-bottom($sp-5);
}

.bar__rule {
  @include hairline($border-hairline);
  position: absolute;
  left: 0;
  right: 0;
  top: 0;
}

.bar__second {
  width: 232rpx;
  flex-shrink: 0;
}

.bar__main {
  flex: 1;
  margin-left: $sp-4;
}
</style>
