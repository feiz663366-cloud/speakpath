/**
 * 雅思口语题库（本地内置）
 *
 * TODO(backend): B5 脚本应由后端下发（含 topic family、cue card、预置 follow-up、
 * 以及每题的参考时长），当前后端没有该接口，先用内置题目让模考能真跑起来。
 *
 * 两条边界，别越界：
 *   1. 这里只有「题目」——题目是内容，不是测量。缺测量数据时不许编（IA §13 第 13 条），
 *      但题目缺失等于产品跑不起来，所以内置一份并显式标注来源为本地。
 *   2. 题库页（pages/topics）将来读同一份数据；后端上线后这个文件整体删除，
 *      不要在这里加任何"评分""分数"字段。
 */

export type ExamQuestion = {
  /** 稳定 id，用于答题记录与补录标记 */
  id: string
  /** 题干英文（考官原话） */
  en: string
  /** 中文提示，默认隐藏 */
  cn: string
  /** 该题上限秒数 */
  limitSec: number
  /** 预置追问（每条主问题最多 1 条） */
  followUp?: string
}

export type ExamCueCard = {
  /** cue card 主句 */
  title: string
  /** You should say 之后的 3 条要点 + 收尾 */
  bullets: string[]
  /** 收尾句，cue card 的第 4 行 */
  closing: string
  /** 中文对照（可折叠，默认收起） */
  cn: string
}

export type ExamScript = {
  id: string
  topicFamily: string
  /** Part 1 默认 4–5 题（IA §4.1 M2） */
  part1: ExamQuestion[]
  part2: ExamCueCard
  /** Part 3 默认 3–4 题 + 预置追问 */
  part3: ExamQuestion[]
}

/** Part 1 单题上限 45s（IA §4.1 M3） */
const P1_LIMIT = 45
/** Part 3 单题上限 60s（IA §4.1 M9） */
const P3_LIMIT = 60

export const EXAM_SCRIPTS: ExamScript[] = [
  {
    id: 'script_decisions_01',
    topicFamily: 'decisions',
    part1: [
      {
        id: 'p1_1',
        en: 'Do you work or are you a student?',
        cn: '你现在在工作还是上学？',
        limitSec: P1_LIMIT,
      },
      {
        id: 'p1_2',
        en: 'What do you like most about your job or your studies?',
        cn: '你的工作或专业里，你最喜欢哪一点？',
        limitSec: P1_LIMIT,
      },
      {
        id: 'p1_3',
        en: 'Do you prefer to spend your free time indoors or outdoors? Why?',
        cn: '空闲时间你更喜欢待在家里还是出门？为什么？',
        limitSec: P1_LIMIT,
      },
      {
        id: 'p1_4',
        en: 'How often do you meet your friends?',
        cn: '你多久见一次朋友？',
        limitSec: P1_LIMIT,
      },
      {
        id: 'p1_5',
        en: 'Is there anything you would like to change about your daily routine?',
        cn: '你的日常作息里，有什么是你想改的吗？',
        limitSec: P1_LIMIT,
      },
    ],
    part2: {
      title: 'Describe a decision that changed your life.',
      bullets: ['what the decision was', 'when you made it', 'who influenced you'],
      closing: 'and explain why it changed your life.',
      cn: '描述一个改变了你人生的决定。你应该说：这个决定是什么、你什么时候做的、谁影响了它，并解释它为什么改变了你的人生。',
    },
    part3: [
      {
        id: 'p3_1',
        en: 'Why do some people find it difficult to make important decisions?',
        cn: '为什么有些人觉得做重大决定很难？',
        limitSec: P3_LIMIT,
        followUp: 'Do you think this has changed compared with the past?',
      },
      {
        id: 'p3_2',
        en: 'Should parents allow teenagers to make their own decisions?',
        cn: '父母应该让青少年自己做决定吗？',
        limitSec: P3_LIMIT,
        followUp: 'What kinds of decisions should still be made by parents?',
      },
      {
        id: 'p3_3',
        en: 'Do people make better decisions when they are young or when they are older?',
        cn: '人在年轻时还是年长时做的决定更好？',
        limitSec: P3_LIMIT,
      },
      {
        id: 'p3_4',
        en: 'How has the internet changed the way people make decisions?',
        cn: '互联网如何改变了人们做决定的方式？',
        limitSec: P3_LIMIT,
      },
    ],
  },
]

/**
 * 取一套脚本。
 * TODO(backend): B5 接入后改为按 mode + 用户弱点请求，失败时回落到内置。
 * 现在按 `seed` 轮转，保证「换一题」不会每次都拿到同一套。
 */
export function pickExamScript(seed = 0): ExamScript {
  if (!EXAM_SCRIPTS.length) throw new Error('题库为空')
  return EXAM_SCRIPTS[Math.abs(Math.floor(seed)) % EXAM_SCRIPTS.length]
}
