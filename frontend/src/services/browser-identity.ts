/**
 * 浏览器身份（用于激活码最多 3 个浏览器的名额限制）。
 *
 * 识别方案分两层：
 * 1. 主标识 `browser_id`：首次访问时本地生成的 128 位随机 ID（b_ + 32 位十六进制）。
 *    同时写入 localStorage（yanlianBrowserId）和第一方 Cookie（yanlian_bid，2 年）。
 *    只清 localStorage 时还能从 Cookie 找回，只清 Cookie 时还能从 localStorage 找回，
 *    所以同一个浏览器正常刷新/清一半缓存不会被当成新浏览器。
 * 2. 辅助指纹 `browser_hint`：UA、平台、语言、时区、屏幕参数、CPU/内存、触点数、
 *    Canvas 2D 绘制摘要拼起来后哈希成 16 位字符串。只在本地 ID 完全丢失
 *    （清了全部站点数据、无痕模式）时给后端做「同一浏览器认回」的参考；
 *    同型号同系统设备指纹可能相同，因此绝不把指纹当唯一身份。
 *
 * 局限：清空全部站点数据且指纹也变了（如浏览器大版本升级），会被当成新浏览器；
 * 三个名额满了就会被拦截，需要卖家解绑旧浏览器。详见 docs/BROWSER_LIMIT.md。
 */
const ID_KEY = 'yanlianBrowserId'
const COOKIE_NAME = 'yanlian_bid'
const ID_RE = /^[A-Za-z0-9_-]{8,64}$/

function readCookie(name: string): string {
  try {
    if (typeof document === 'undefined') return ''
    const match = document.cookie.match(new RegExp(`(?:^|; )${name}=([^;]*)`))
    return match ? decodeURIComponent(match[1]) : ''
  } catch {
    return ''
  }
}

function writeCookie(name: string, value: string): void {
  try {
    if (typeof document === 'undefined') return
    let cookie = `${name}=${encodeURIComponent(value)}; path=/; max-age=63072000; SameSite=Lax`
    if (typeof location !== 'undefined' && location.protocol === 'https:') cookie += '; Secure'
    document.cookie = cookie
  } catch {
    /* Cookie 被禁用时只靠 localStorage */
  }
}

function randomBrowserId(): string {
  try {
    if (typeof crypto !== 'undefined' && typeof crypto.getRandomValues === 'function') {
      const bytes = new Uint8Array(16)
      crypto.getRandomValues(bytes)
      const hex = Array.from(bytes, (b) => b.toString(16).padStart(2, '0')).join('')
      return `b_${hex}`
    }
  } catch {
    /* 降级到 Math.random */
  }
  const rand = () => Math.random().toString(36).slice(2, 12)
  return `b_${Date.now().toString(36)}${rand()}${rand()}`
}

export function getOrCreateBrowserId(): string {
  let stored = ''
  try {
    stored = String(uni.getStorageSync(ID_KEY) || '')
  } catch {
    stored = ''
  }
  let id = ID_RE.test(stored) ? stored : ''
  if (!id) {
    const fromCookie = readCookie(COOKIE_NAME)
    if (ID_RE.test(fromCookie)) id = fromCookie
  }
  if (!id) id = randomBrowserId()
  try {
    uni.setStorageSync(ID_KEY, id)
  } catch {
    /* 写入失败本次仍可用内存值 */
  }
  writeCookie(COOKIE_NAME, id)
  return id
}

/** 两个 32 位 FNV 变体拼成 16 位十六进制，作为浏览器指纹摘要 */
export function hashFingerprint(input: string): string {
  let h1 = 0x811c9dc5
  let h2 = 0x9e3779b9
  for (let i = 0; i < input.length; i += 1) {
    const c = input.charCodeAt(i)
    h1 ^= c
    h1 = Math.imul(h1, 0x01000193) >>> 0
    h2 ^= c + i
    h2 = Math.imul(h2, 0x85ebca6b) >>> 0
  }
  return h1.toString(16).padStart(8, '0') + h2.toString(16).padStart(8, '0')
}

function canvasDigest(): string {
  try {
    if (typeof document === 'undefined') return ''
    const canvas = document.createElement('canvas')
    canvas.width = 240
    canvas.height = 60
    const ctx = canvas.getContext('2d')
    if (!ctx) return ''
    ctx.textBaseline = 'top'
    ctx.font = '14px Arial'
    ctx.fillStyle = '#f60'
    ctx.fillRect(0, 0, 120, 20)
    ctx.fillStyle = '#069'
    ctx.fillText('Speakpath 言练 2026', 2, 22)
    ctx.beginPath()
    ctx.arc(60, 46, 12, 0, Math.PI * 2)
    ctx.strokeStyle = '#6a5acd'
    ctx.stroke()
    return canvas.toDataURL().slice(-120)
  } catch {
    return ''
  }
}

/** 收集非敏感的浏览器环境特征，拼成指纹原文再哈希 */
export function collectFingerprintSource(): string {
  const nav = (typeof navigator !== 'undefined' ? navigator : {}) as Navigator & {
    deviceMemory?: number
  }
  const scr = typeof screen !== 'undefined' ? screen : undefined
  let timezone = ''
  try {
    timezone = Intl.DateTimeFormat().resolvedOptions().timeZone || ''
  } catch {
    timezone = ''
  }
  const languages = (nav.languages && nav.languages.length ? nav.languages : [nav.language || '']).join(',')
  const screenPart = scr
    ? `${scr.width}x${scr.height}x${scr.availWidth}x${scr.availHeight}x${scr.colorDepth}`
    : ''
  const dpr = typeof window !== 'undefined' ? String(window.devicePixelRatio || '') : ''
  return [
    nav.userAgent || '',
    nav.platform || '',
    languages,
    timezone,
    screenPart,
    dpr,
    String(nav.hardwareConcurrency || ''),
    String(nav.deviceMemory || ''),
    String(nav.maxTouchPoints || ''),
    canvasDigest(),
  ].join('|')
}

export function getBrowserIdentity(): { browser_id: string; browser_hint: string } {
  return {
    browser_id: getOrCreateBrowserId(),
    browser_hint: hashFingerprint(collectFingerprintSource()),
  }
}
