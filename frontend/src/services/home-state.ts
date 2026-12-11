/** 首页日期轮换与胶囊几何：纯函数，供小程序和回归测试共用。 */
export function capsuleSpacing(statusBar: number, menu?: { top?: number; bottom?: number } | null): number {
  if (Number.isFinite(menu?.top) && Number.isFinite(menu?.bottom)
    && menu!.top! >= statusBar && menu!.bottom! > menu!.top!) {
    return menu!.bottom! - statusBar + 6
  }
  return 44
}

const DAILY_POOL = [
  { part: 1, question: 'What do you enjoy most about your studies?' },
  { part: 2, question: 'Describe a useful skill you learned from someone.' },
  { part: 3, question: 'How has technology changed the way people learn?' },
  { part: 1, question: 'How often do you read books?' },
  { part: 2, question: 'Describe a film you would recommend to a friend.' },
  { part: 3, question: 'Why is it important for cities to have public spaces?' },
] as const

export type DailyTopic = {
  part: 1 | 2 | 3
  question: string
  mode: 'drill_p1' | 'drill_p2' | 'drill_p3'
  scriptId: string
}

export function dailyTopic(date = new Date()): DailyTopic {
  // 用本地日历日期而非毫秒差：跨夏令时仍一天一题，刷新时不换题。
  const day = Math.floor(Date.UTC(date.getFullYear(), date.getMonth(), date.getDate()) / 86400000)
  const topic = DAILY_POOL[((day % DAILY_POOL.length) + DAILY_POOL.length) % DAILY_POOL.length]
  return { ...topic, mode: `drill_p${topic.part}` as 'drill_p1' | 'drill_p2' | 'drill_p3', scriptId: '' }
}
