/**
 * 前端功能开关：集中控制「中文训练内容」是否对用户可见。
 *
 * 为什么不是直接删页面：中文模块的代码与后端接口都还在（practice_records 的历史数据也在），
 * 只是当前产品定位是英语/雅思口语。删代码容易，恢复难；一个布尔开关能做到
 * 「下架」与「恢复」都只改一行。
 *
 * 注意：pages.json 里的注册是构建期配置，无法用运行时开关控制，
 * 被移除的三条注册原样备份在 frontend/pages.zh.bak.json，恢复时粘回去即可。
 */
export const CHINESE_CONTENT_ENABLED = false

export type HomeMode = {
  key: string
  label: string
  desc: string
  /** 卡片左上角的单字符标记，纸墨风格不用图标库 */
  mark: string
  url: string
  query?: Record<string, string>
}

/** 首页四个英文模式入口，数组顺序即展示顺序 */
export const HOME_MODES: HomeMode[] = [
  { key: 'talk', label: '对话模式', desc: '实时语音对话，免按键，随时可以打断', mark: '话', url: '/pages/english-call/english-call', query: { mode: 'scene', topic: 'daily', level: 'beginner' } },
  { key: 'qa', label: '问答模式', desc: '考官提问，你逐题作答', mark: '问', url: '/pages/exam/exam', query: { mode: 'drill_p1' } },
  { key: 'chat', label: '日常聊天模式', desc: '文字聊英语，边聊边纠错', mark: '聊', url: '/pages/english-chat/english-chat', query: { mode: 'free', topic: 'daily', level: 'beginner' } },
  { key: 'listen', label: '听力模式', desc: '听一句写一句，逐词比对', mark: '听', url: '/pages/listening/listening' },
]
