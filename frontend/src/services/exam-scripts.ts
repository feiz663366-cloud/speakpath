/**
 * 雅思口语题面 · 后端下发
 *
 * 题面一律来自 `/ielts/scripts`（IA §13.12）。前端不再内置任何题目：
 * 换题、按弱点推荐、A/B 测试如果都要改前端，就等于每次改题都要发一次小程序版本，
 * 而小程序发版要审核。题库是内容资产，必须能独立于代码更新。
 *
 * 这个文件只做一件事：把后端的通用脚本结构（PART 1/2/3 三种形态混在一个接口里）
 * 映射成答题状态机需要的统一形状 `ExamScript`。
 *
 * 边界：这里不出现任何「分数」字段。题面是内容，测量在服务端。
 */
import { ieltsApi, type IeltsMode, type IeltsScript } from './ielts-api'

export type ExamQuestion = {
  /** 稳定 id，用于答题记录与补录标记 */
  id: string
  /** 题干英文（考官原话） */
  en: string
  /** 中文提示，默认隐藏。后端未提供译文时为空字符串，页面据此隐藏切换按钮 */
  cn: string
  /** 该题上限秒数 */
  limitSec: number
  /** 预置追问（每条主问题最多 1 条） */
  followUp?: string
}

export type ExamCueCard = {
  /** cue card 主句 */
  title: string
  /** You should say 之后的 3 条要点 */
  bullets: string[]
  /** 收尾句，cue card 的第 4 行 */
  closing: string
  /** 中文对照（可折叠，默认收起） */
  cn: string
}

export type ExamScript = {
  /** 对应后端 script_id */
  id: string
  /**
   * 这次练的题面（人可读的一句话）。评分时原样上送，报告页顶部那一行就是它。
   * 不能拿 part2.title 顶替：Part 1 / Part 3 的题面在 questions / asks 里，
   * part2 是空的，顶替的结果是报告顶部显示一个 slug 或者干脆没有。
   */
  topic: string
  topicFamily: string
  familyCn?: string
  /** Part 1（drill_p2 / drill_p3 模式下为空数组） */
  part1: ExamQuestion[]
  part2: ExamCueCard
  /** Part 3 */
  part3: ExamQuestion[]
  prepSec: number
  speakSec: number
}

/** 各 Part 单题上限。后端会同时下发，这里只作为缺省兜底 */
const P1_LIMIT = 45
const P3_LIMIT = 60

function emptyCueCard(): ExamCueCard {
  return { title: '', bullets: [], closing: '', cn: '' }
}

/** 一道题都没有的空脚本。加载失败时用它，页面显示错误而不是白屏崩掉。 */
export function emptyScript(): ExamScript {
  return {
    id: '',
    topic: '',
    topicFamily: '',
    part1: [],
    part2: emptyCueCard(),
    part3: [],
    prepSec: 60,
    speakSec: 120,
  }
}

function toQuestions(
  items: string[] | undefined,
  idPrefix: string,
  limitSec: number,
): ExamQuestion[] {
  return (items || []).map((text, index) => ({
    id: `${idPrefix}_${index + 1}`,
    en: text,
    cn: '',
    limitSec,
  }))
}

/** 后端的 cue_card 是 4 条提示（前 3 条 what/where/when 类，最后一条 explain）。 */
function toCueCard(data: IeltsScript): ExamCueCard {
  const bullets = data.cue_card || []
  return {
    title: data.title || data.topic || '',
    bullets: bullets.slice(0, 3),
    closing: bullets.length > 3 ? bullets[3] : '',
    cn: '',
  }
}

/**
 * 取一套题面。传 scriptId 就练指定那道（题库页点选），否则由后端按
 * 「最近最弱维度 + 日期」挑一道——同一天反复进来拿到的是同一套，不会换题换到一半。
 */
export async function fetchExamScript(mode: IeltsMode, scriptId?: string): Promise<ExamScript> {
  const data = await ieltsApi.script({ mode, scriptId })
  const base: ExamScript = {
    id: data.script_id,
    // 后端按模式给的题面：Part 1 / 3 在 topic 或首条问题上，Part 2 在 title 上
    topic: data.topic || data.title || '',
    topicFamily: data.family_key || '',
    familyCn: data.family_cn,
    part1: [],
    part2: emptyCueCard(),
    part3: [],
    prepSec: data.prep_sec || 60,
    speakSec: data.speak_sec || 120,
  }

  if (mode === 'mock') {
    base.part1 = toQuestions(data.part1?.questions, data.part1?.id || 'p1', P1_LIMIT)
    base.part2 = toCueCard(data)
    base.part3 = toQuestions(data.part3?.asks, data.part3?.id || 'p3', P3_LIMIT)
    return base
  }
  if (mode === 'drill_p1') {
    base.part1 = toQuestions(data.questions, data.script_id, P1_LIMIT)
    return base
  }
  if (mode === 'drill_p3') {
    base.part3 = toQuestions(data.questions, data.script_id, P3_LIMIT)
    return base
  }
  base.part2 = toCueCard(data)
  return base
}
