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

/** 模式卡的配色与图标主题，取值与 tokens.scss §15 的 $cover-tint-* / $cover-ink-* 一一对应 */
export type HomeModeTheme = 'blue' | 'orange' | 'green' | 'purple'
export type HomeModeIcon = 'mic' | 'qa' | 'chat' | 'headphones'

export type HomeMode = {
  key: string
  label: string
  /** 卡片上的英文小标题（全大写，视觉上是第二层信息） */
  en: string
  desc: string
  /** 保留字段：旧版卡片的单字标记。新版首页不用，删掉会影响历史样式兜底，先留着 */
  mark: string
  theme: HomeModeTheme
  icon: HomeModeIcon
  /** 卡片左侧插画（PNG，见 docs/art/build_illustrations.mjs） */
  art: string
  url: string
  query?: Record<string, string>
}

/** 首页四个英文模式入口，数组顺序即展示顺序（两列布局，按行读） */
export const HOME_MODES: HomeMode[] = [
  {
    key: 'talk',
    label: '对话模式',
    en: 'REAL CONVERSATION',
    desc: '与 AI 实时交流，模拟真实口语对话。',
    mark: '话',
    theme: 'blue',
    icon: 'mic',
    art: '/static/illustrations/mode-talk.png',
    url: '/pages/english-call/english-call',
    query: { mode: 'scene', topic: 'daily', level: 'beginner' },
  },
  {
    key: 'qa',
    label: '问答模式',
    en: 'IELTS Q&A',
    desc: '模拟雅思考官提问，练习即时回答。',
    mark: '问',
    theme: 'orange',
    icon: 'qa',
    art: '/static/illustrations/mode-qa.png',
    url: '/pages/exam/exam',
    query: { mode: 'drill_p1' },
  },
  {
    key: 'chat',
    label: '日常聊天模式',
    en: 'DAILY ENGLISH',
    desc: '用英语聊生活，在交流中提升表达。',
    mark: '聊',
    theme: 'green',
    icon: 'chat',
    art: '/static/illustrations/mode-chat.png',
    url: '/pages/english-chat/english-chat',
    query: { mode: 'free', topic: 'daily', level: 'beginner' },
  },
  {
    key: 'listen',
    label: '听力模式',
    en: 'LISTENING TRAINING',
    desc: '逐句听辨、跟读对比，训练英语听力。',
    mark: '听',
    theme: 'purple',
    icon: 'headphones',
    art: '/static/illustrations/mode-listen.png',
    url: '/pages/listening/listening',
  },
]
