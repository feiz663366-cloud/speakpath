<template>
  <view class="listen">
    <!-- 顶部：模式标识 + 进度 -->
    <view class="head">
      <text class="head__label">LISTENING · 听力模式</text>
      <text class="head__title">听一句，写一句</text>
      <text class="head__hint">听清每个词 —— 单复数、冠词、连读掉的小词，都是常丢分的地方</text>
    </view>

    <!-- 加载 / 失败 -->
    <view v-if="phase === 'load'" class="card card--quiet">
      <text class="quiet__text">正在取题…</text>
    </view>

    <view v-else-if="phase === 'error'" class="card card--quiet">
      <text class="quiet__title">题目没有加载出来</text>
      <text class="quiet__text">{{ errorText }}</text>
      <view class="btn btn--ghost" @click="retryLoad">
        <text class="btn__text">重试</text>
      </view>
    </view>

    <!-- 本轮结束：汇总 -->
    <view v-else-if="finished" class="card card--sum">
      <text class="sum__label">THIS ROUND</text>
      <view class="sum__score">
        <text class="sum__num">{{ averageRatio }}</text>
        <text class="sum__unit">%</text>
      </view>
      <text class="sum__note">逐词正确率 · 共 {{ doneCount }} 句 · 这不等于雅思 band</text>
      <view class="btn" @click="restart">
        <text class="btn__text">再来一轮</text>
      </view>
      <view class="btn btn--ghost" @click="goHome">
        <text class="btn__text">回到首页</text>
      </view>
    </view>

    <!-- 作答中 -->
    <template v-else>
      <!-- 播放区：只给播放键，不给字幕 -->
      <view class="card player">
        <view class="player__top">
          <text class="player__count">{{ progressText }}</text>
          <text class="player__times">已听 {{ plays }} / {{ MAX_PLAY }}</text>
        </view>
        <view class="player__bar" :class="{ 'player__bar--on': speaking }" @click="play">
          <text class="player__glyph">{{ speaking ? '播' : '听' }}</text>
          <text class="player__action">{{ speaking ? '正在播放…' : plays === 0 ? '点这里播放' : '再听一次' }}</text>
        </view>
        <text class="player__tip">第一遍先抓主干：谁、做了什么、什么时候。别急着写全。</text>
      </view>

      <!-- 输入区（提交前） -->
      <view v-if="!currentOutcome" class="card">
        <text class="field__label">你听到的是</text>
        <textarea
          v-model="draft"
          class="field__input"
          placeholder="用英文写出听到的句子…"
          placeholder-class="field__ph"
          :maxlength="300"
          auto-height
        />
        <view class="btn" @click="submit">
          <text class="btn__text">对答案</text>
        </view>
      </view>

      <!-- 结果区（提交后） -->
      <view v-else class="card result">
        <view class="result__top">
          <text class="result__label">本题正确率</text>
          <view class="result__score">
            <text class="result__num">{{ Math.round(currentOutcome.ratio * 100) }}</text>
            <text class="result__unit">%</text>
          </view>
        </view>

        <text class="result__sub">原句 · 逐词对照</text>
        <view class="words">
          <text
            v-for="(word, i) in currentOutcome.words"
            :key="`${word.text}-${i}`"
            class="words__item"
            :class="word.ok ? 'words__item--ok' : 'words__item--miss'"
          >{{ word.text }}</text>
        </view>
        <text class="words__legend">带下划线的是没听出来的词{{ currentOutcome.extra > 0 ? `，另有 ${currentOutcome.extra} 个词没对上` : '' }}</text>

        <text class="result__sub">你写的</text>
        <text class="result__typed">{{ currentOutcome.typed }}</text>

        <view class="btn" @click="next">
          <text class="btn__text">{{ index + 1 >= total ? '看本轮结果' : '下一句' }}</text>
        </view>
      </view>
    </template>
  </view>
</template>

<script setup lang="ts">
/**
 * 听力模式 · 听一句写一句（听写 / dictation）
 *
 * 为什么不做「听力选择题」：多选只能测有没有听懂大意，而雅思听力真正的卡点是
 * 抓不住细节词——单复数、数字、被连读吃掉的虚词。逐词比对能把这个卡点暴露出来，
 * 而且不需要新后端：题面走 /ielts/scripts，音频走 /speech/synthesize-english，
 * 判分在前端做纯函数比对（词级 LCS），结果可解释、不依赖模型。
 *
 * 刻意不做：不显示实时字幕（有字幕就变成"读"）；不限次重听（上限 3 次，
 * 逼出"第一遍就抓主干"的考场习惯）；不打 band（听写是百分制测量，与 band 两套量纲）。
 */
import { computed, ref } from 'vue'
import { onLoad, onUnload } from '@dcloudio/uni-app'
import { guardEntry } from '../../services/activation-guard'
import { fetchExamScript } from '../../services/exam-scripts'
import { SpeechPlayer } from '../../services/speech-playback'
import { goHome } from '../../services/nav'

/** 每句最多重听次数 */
const MAX_PLAY = 3

/**
 * 听写是全产品唯一刻意放慢的地方 —— 逐词听写需要能分辨词尾。
 *
 * 用 setRate 而不是 setLevel：setLevel 只改后端合成的档位（Edge -8%），
 * 而浏览器兜底路径读的是 `utterance.rate`，那个值来自 this.rate。
 * 只调 setLevel 会让「远端正常 / 远端挂了两倍速」这种切换出现——
 * 而远端掛掉恰好是这个页面最不该变速的时刻。setRate 同时定档，两条路才同速。
 */
const LISTEN_RATE = 0.95

type DiffWord = { text: string; ok: boolean }

type Sentence = { id: string; en: string }

type Outcome = {
  typed: string
  /** 逐词比对结果，顺序与原句一致 */
  words: DiffWord[]
  /** 命中词数 / 原句词数 */
  ratio: number
  /** 多写出来的词数（听错或补全过度） */
  extra: number
}

const phase = ref<'load' | 'ready' | 'error'>('load')
const errorText = ref('')
const sentences = ref<Sentence[]>([])
const index = ref(0)
const draft = ref('')
const plays = ref(0)
const outcomes = ref<Record<number, Outcome>>({})
const speaking = ref(false)

let player: SpeechPlayer | null = null

/** 词级归一化：小写、去标点、压缩空白。听写只比词，不比大小写与标点 */
function normalizeWords(text: string): string[] {
  return (text || '')
    .toLowerCase()
    .replace(/[^a-z0-9'\s]/g, ' ')
    .split(/\s+/)
    .filter(Boolean)
}

/**
 * 词级 LCS，返回原句每个词是否被写到。
 *
 * 为什么不用逐位比较：漏一个词会让后面全部错位，
 * 「只漏了个 the」会被判成「整句都错」，正确率会离谱地低。
 */
function alignWords(target: string[], typed: string[]): { hits: boolean[]; matched: number } {
  const n = target.length
  const m = typed.length
  const dp: number[][] = Array.from({ length: n + 1 }, () => new Array<number>(m + 1).fill(0))
  for (let i = n - 1; i >= 0; i -= 1) {
    for (let j = m - 1; j >= 0; j -= 1) {
      dp[i][j] = target[i] === typed[j] ? dp[i + 1][j + 1] + 1 : Math.max(dp[i + 1][j], dp[i][j + 1])
    }
  }
  const hits = new Array<boolean>(n).fill(false)
  let i = 0
  let j = 0
  while (i < n && j < m) {
    if (target[i] === typed[j]) {
      hits[i] = true
      i += 1
      j += 1
    } else if (dp[i + 1][j] >= dp[i][j + 1]) {
      i += 1
    } else {
      j += 1
    }
  }
  return { hits, matched: dp[0][0] }
}

const current = computed(() => sentences.value[index.value] || null)
const currentOutcome = computed(() => outcomes.value[index.value] || null)
const total = computed(() => sentences.value.length)
const doneCount = computed(() => Object.keys(outcomes.value).length)
const finished = computed(() => total.value > 0 && index.value >= total.value)

const progressText = computed(() =>
  total.value ? `${Math.min(index.value + 1, total.value)} / ${total.value} 句` : '正在取题…',
)

/** 本轮平均正确率（只统计已提交的句子） */
const averageRatio = computed(() => {
  const list = Object.values(outcomes.value)
  if (!list.length) return 0
  return Math.round((list.reduce((sum, item) => sum + item.ratio, 0) / list.length) * 100)
})

const getPlayer = (): SpeechPlayer => {
  if (!player) {
    player = new SpeechPlayer({
      onSpeakingChange: (value) => (speaking.value = value),
    })
    // 听写专用慢档：同时决定远端合成档与浏览器兜底语速
    player.setRate(LISTEN_RATE)
  }
  return player
}

const play = () => {
  const item = current.value
  if (!item || speaking.value) return
  if (plays.value >= MAX_PLAY) {
    uni.showToast({ title: `本题最多听 ${MAX_PLAY} 次`, icon: 'none' })
    return
  }
  plays.value += 1
  getPlayer().enqueue(item.en)
}

const submit = () => {
  const item = current.value
  if (!item) return
  const typed = draft.value.trim()
  if (!typed) {
    uni.showToast({ title: '先写下你听到的内容', icon: 'none' })
    return
  }
  const target = normalizeWords(item.en)
  const said = normalizeWords(typed)
  const { hits, matched } = alignWords(target, said)
  const ratio = target.length ? matched / target.length : 0
  outcomes.value = {
    ...outcomes.value,
    [index.value]: {
      typed,
      words: target.map((text, i) => ({ text, ok: hits[i] })),
      ratio,
      extra: Math.max(0, said.length - matched),
    },
  }
  getPlayer().interrupt()
}

const next = () => {
  getPlayer().interrupt()
  draft.value = ''
  plays.value = 0
  if (index.value < total.value) index.value += 1
}

const load = async () => {
  try {
    // 题面一律后端下发，前端不内置任何句子
    const script = await fetchExamScript('drill_p1')
    const list: Sentence[] = script.part1
      .map((q, i) => ({ id: q.id || `s${i}`, en: (q.en || '').trim() }))
      .filter((q) => q.en.length > 0)
      .slice(0, 4)
    if (!list.length) throw new Error('题目暂时取不到，请稍后重试')
    sentences.value = list
    index.value = 0
    draft.value = ''
    plays.value = 0
    outcomes.value = {}
    phase.value = 'ready'
    // 预热：远端神经语音冷启动要 2~4 秒，先合成好，点播放才不卡。
    // 走播放器的 warm()，档位与播放天然一致，不会出现「预热了但没命中」。
    getPlayer().warm(list.map((item) => item.en))
  } catch (error) {
    phase.value = 'error'
    errorText.value = (error as Error).message || '加载失败'
  }
}

const retryLoad = () => {
  phase.value = 'load'
  void load()
}

const restart = () => {
  void load()
}

onLoad(async () => {
  if (!(await guardEntry())) return
  void load()
})

// 离开页面要释放播放队列，否则退出后声音还在响
onUnload(() => {
  player?.dispose()
  player = null
})
</script>

<style lang="scss" scoped>
/* 听力模式 · 纸墨版式
   约束（DESIGN_SYSTEM v1.6.1）：
   · 卡片一律纸白 + 1px 描边，不用阴影抬升层级
   · 朱砂只出现两处：播放态描边、没听出来的词下划线 —— 都是功能标记，不做装饰
   · 数字是视觉主角，走 num mixin 的 tabular-nums，避免刷新时宽度跳动 */

.listen {
  @include page-shell;
  padding: $page-top $page-x 0;
  @include safe-bottom($sp-8);
}

/* ---------- 页头 ---------- */
.head {
  margin-bottom: $sp-6;
}

.head__label {
  display: block;
  @include label;
}

.head__title {
  display: block;
  margin-top: $sp-3;
  font-family: $font-cn;
  font-size: $fs-h1;
  font-weight: $fw-semibold;
  line-height: $lh-h1;
  letter-spacing: $ls-wide;
  color: $ink-900;
}

.head__hint {
  display: block;
  margin-top: $sp-2;
  font-family: $font-cn;
  font-size: $fs-body-sm;
  line-height: $lh-tight;
  color: $ink-600;
}

/* ---------- 卡片骨架 ---------- */
.card {
  box-sizing: border-box;
  margin-bottom: $sp-5;
  padding: $card-pad;
  background: $paper-000;
  border: $border-default;
  border-radius: $r-0;
}

.card--quiet {
  display: flex;
  flex-direction: column;
  gap: $sp-3;
}

.quiet__title {
  font-family: $font-cn;
  font-size: $fs-body;
  font-weight: $fw-semibold;
  line-height: $lh-h3;
  color: $ink-900;
}

.quiet__text {
  font-family: $font-cn;
  font-size: $fs-body-sm;
  line-height: $lh-tight;
  color: $ink-600;
}

/* ---------- 播放区：不显示字幕，只给播放键 ---------- */
.player__top {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
}

.player__count {
  @include meta;
  color: $ink-700;
}

.player__times {
  @include meta;
}

.player__bar {
  display: flex;
  flex-direction: row;
  align-items: center;
  justify-content: center;
  gap: $sp-3;
  height: 176rpx;
  margin: $sp-4 0 $sp-3;
  background: $paper-050;
  border: $border-default;
  border-radius: $r-2;
}

/* 播放态只改描边色，不整块填色 —— 大面积朱砂会让"还没开始"和"出错"混淆 */
.player__bar--on {
  background: $paper-000;
  border-color: $accent-500;
}

.player__glyph {
  font-family: $font-cn;
  font-size: $fs-h2;
  font-weight: $fw-semibold;
  line-height: $lh-h2;
  color: $accent-600;
}

.player__action {
  font-family: $font-cn;
  font-size: $fs-body;
  line-height: $lh-h3;
  color: $ink-800;
}

.player__tip {
  display: block;
  font-family: $font-cn;
  font-size: $fs-caption;
  line-height: $lh-tight;
  color: $ink-500;
}

/* ---------- 输入 ---------- */
.field__label {
  display: block;
  @include label;
}

.field__input {
  display: block;
  box-sizing: border-box;
  width: 100%;
  min-height: 150rpx;
  margin: $sp-3 0 $sp-4;
  padding: $sp-4;
  font-family: $font-en;
  font-size: $fs-body;
  line-height: $lh-body;
  color: $ink-900;
  background: $paper-050;
  border: $border-default;
  border-radius: $r-2;
}

.field__ph {
  font-family: $font-cn;
  font-size: $fs-body-sm;
  color: $paper-400;
}

/* ---------- 逐词对照 ---------- */
.result__top {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
}

.result__label {
  @include label;
}

.result__score {
  display: flex;
  align-items: baseline;
}

.result__num {
  @include num($fs-h1, $fw-semibold);
}

.result__unit {
  margin-left: $sp-1;
  @include meta;
  color: $ink-600;
}

.result__sub {
  display: block;
  margin: $sp-5 0 $sp-3;
  @include label;
  color: $ink-500;
}

.result__typed {
  display: block;
  font-family: $font-en;
  font-size: $fs-body-sm;
  line-height: $lh-body;
  color: $ink-700;
}

.words {
  display: flex;
  flex-wrap: wrap;
  gap: $sp-2 $sp-3;
}

.words__item {
  font-family: $font-en;
  font-size: $fs-body-sm;
  line-height: $lh-h3;
  color: $ink-900;
  /* 透明下划线占位：命中词也留同样的 3rpx，否则漏词行会整体下沉，两行错位 */
  border-bottom: 3rpx solid transparent;
}

/* 没听出来的词：要读得清（它就是答案），只用一条朱砂下划线标记位置。
   不整词换色 —— 一句错五个词时整段会花掉，反而读不出原句。 */
.words__item--miss {
  border-bottom-color: $accent-500;
}

.words__legend {
  display: block;
  margin-top: $sp-3;
  font-family: $font-cn;
  font-size: $fs-caption;
  line-height: $lh-tight;
  color: $ink-500;
}

/* ---------- 本轮汇总：数字是唯一主角 ---------- */
.card--sum {
  padding: $sp-7 $card-pad;
  text-align: center;
}

.sum__label {
  display: block;
  @include label;
}

.sum__score {
  display: flex;
  align-items: baseline;
  justify-content: center;
  margin: $sp-4 0 $sp-2;
}

.sum__num {
  @include num($fs-display, $fw-semibold);
  line-height: $lh-display;
}

.sum__unit {
  margin-left: $sp-2;
  font-family: $font-en;
  font-size: $fs-h3;
  font-weight: $fw-medium;
  color: $ink-600;
}

.sum__note {
  display: block;
  margin-bottom: $sp-2;
  font-family: $font-cn;
  font-size: $fs-caption;
  line-height: $lh-tight;
  color: $ink-500;
}

/* ---------- 按钮 ---------- */
.btn {
  display: flex;
  align-items: center;
  justify-content: center;
  height: $btn-h;
  margin-top: $sp-5;
  background: $ink-900;
  border: 1px solid $ink-900;
  border-radius: $r-2;
}

.btn__text {
  font-family: $font-cn;
  font-size: $fs-body;
  font-weight: $fw-semibold;
  color: $paper-000;
}

.btn--ghost {
  background: transparent;
  border: 1px solid $border-hairline;
}

.btn--ghost:active {
  background: $paper-200;
}

.btn--ghost .btn__text {
  font-weight: $fw-regular;
  color: $ink-700;
}
</style>
