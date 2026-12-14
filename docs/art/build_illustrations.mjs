/**
 * 首页插画资源生成器（源文件即本脚本，产物是 PNG）
 *
 * 为什么用 PNG 而不是直接上 SVG：微信小程序 <image> 对 SVG 支持不稳（iOS 端
 * 时常直接不渲染），所以统一在构建前把 SVG 渲染成 3 倍图 PNG 放进
 * frontend/src/static/illustrations/。改插画只改这个文件，然后跑：
 *
 *   node docs/art/build_illustrations.mjs
 *   python docs/art/optimize_png.py      # 再压一遍体积
 *
 * ⚠️ 画布比例必须等于容器比例：`<image mode="aspectFit">` 按「两边都不超出」
 * 缩放，画布比容器扁/窄都会留白，把主体整体缩小一圈，看起来「插画莫名变小」。
 * 对应关系（移动端 393pt 稿，rpx = pt × 1.908）：
 *      hero-art      92×130  (0.708) ←  .hero__art   176×248rpx
 *      mode-*.png    96×76   (1.263) ←  .mode__art   184×145rpx
 *      daily-art     72×78   (0.923) ←  .daily__art  138×149rpx
 *      band-ring    140×140  (1)     ←  .band__ring  155×155rpx
 *
 * 风格（对齐参考图）：
 *   · 扁平 + 轻微渐变，不描边勾线，靠形体和明暗分层
 *   · 主蓝：头 #B9D6F2 → #6FA0D8，身 #79A8DC，座 #5385C4（深一档给 hero）
 *   · 橙 #F0A263 / 绿 #4FAE8B / 紫 #8B78CF 只出现在各自卡片，不混用
 */
import { createRequire } from 'node:module'
import { mkdirSync, writeFileSync } from 'node:fs'
const require = createRequire('C:/Users/胡嘉程/.workbuddy/binaries/node/workspace/anchor.js')
const { chromium } = require('playwright-core')

const OUT = 'D:/WorkBuddy/工作/言练AI/frontend/src/static/illustrations'
mkdirSync(OUT, { recursive: true })

/* ---------------------------------------------------------------- 话筒 */

/** 两套蓝色：hero 用深一档（贴着渐变卡，浅了会糊），模式卡用浅一档 */
const MIC_TONES = {
  hero: { headA: '#9CC2EA', headB: '#3E72B4', body: '#4E86C9', arm: '#4278B9', base: '#2C5F9E', band: '#E9F1FB', dot: '#2F63A0', shadow: '#2C5F9E' },
  soft: { headA: '#C3DBF3', headB: '#74A3D9', body: '#7FAEDF', arm: '#6E9CD4', base: '#5587C5', band: '#F6FAFE', dot: '#5B8BC7', shadow: '#3E72B4' },
}

/**
 * 播音话筒（防震架 + 底座）。局部坐标：头 0..70、座 116，宽 -37..37。
 * 头按参考图做的「矮胖」型（50×70 ≈ 1.4），做瘦了缩到卡片里会像根针。
 */
function mic({ cx, cy, s = 1, tone = MIC_TONES.soft, grad = 'capSoft' }) {
  const t = tone
  return `
  <g transform="translate(${cx} ${cy}) scale(${s})">
    <ellipse cx="0" cy="113" rx="29" ry="4.6" fill="${t.shadow}" opacity=".13"/>
    <!-- U 形支架（在话筒头后面） -->
    <path d="M-33 72 C-33 90 -18 100 0 100 C18 100 33 90 33 72"
          fill="none" stroke="${t.arm}" stroke-width="8" stroke-linecap="round"/>
    <!-- 两侧立柱 + 圆帽 -->
    <rect x="-37" y="46" width="8.4" height="30" rx="4.2" fill="${t.arm}"/>
    <rect x="28.6" y="46" width="8.4" height="30" rx="4.2" fill="${t.arm}"/>
    <circle cx="-32.8" cy="47" r="5" fill="${t.arm}"/>
    <circle cx="32.8" cy="47" r="5" fill="${t.arm}"/>
    <!-- 支杆 + 底座 -->
    <rect x="-4.6" y="92" width="9.2" height="14" rx="4.6" fill="${t.body}"/>
    <ellipse cx="0" cy="110" rx="29" ry="6.2" fill="${t.base}"/>
    <ellipse cx="0" cy="108.2" rx="29" ry="5" fill="${t.body}"/>
    <!-- 话筒头 -->
    <path d="M-25 25 A25 25 0 0 1 25 25 L25 62 A8 8 0 0 1 17 70 L-17 70 A8 8 0 0 1 -25 62 Z"
          fill="url(#${grad})"/>
    <!-- 网罩圆点 -->
    <g fill="${t.dot}" opacity=".34">
      ${[16, 25, 34, 43]
        .map((y, row) =>
          [-14, -7, 0, 7, 14]
            .map((x) => `<circle cx="${x + (row % 2 ? 2.4 : 0)}" cy="${y}" r="1.6"/>`)
            .join(''),
        )
        .join('')}
    </g>
    <!-- 银色箍 -->
    <rect x="-26" y="48" width="52" height="10" rx="5" fill="${t.band}"/>
    <rect x="-26" y="56" width="52" height="2.4" fill="${t.base}" opacity=".13"/>
    <!-- 高光 -->
    <ellipse cx="-10" cy="22" rx="5.5" ry="12" fill="#FFFFFF" opacity=".26" transform="rotate(-6 -10 22)"/>
  </g>`
}

/** 声波柱：中间那根最高，两端递减 */
function bars({ x, y, color = '#7FA9DC', items = [[6, 20], [6, 34], [6, 14]], gap = 6 }) {
  let cur = x
  return items
    .map(([w, h], i) => {
      const c = i === 1 ? color : i === 0 ? color : color
      const op = i === 1 ? 1 : 0.45
      const s = `<rect x="${cur}" y="${y - h / 2}" width="${w}" height="${h}" rx="${w / 2}" fill="${c}" opacity="${op}"/>`
      cur += w + gap
      return s
    })
    .join('')
}

/* ---------------------------------------------------------------- 气泡 */

/**
 * 一对对话气泡：后面那个大而深（带问号或文字点），前面那个白色压在上面。
 * 局部坐标：后泡 -52..18 / -34..26，前泡 -8..58 / -6..46。
 */
function bubblePair({ backFill, frontFill, dotColor, qmark = false, grad = 'bubBack' }) {
  return `
  <!-- 后泡 + 左下角尾巴 -->
  <path d="M-40 18 L-46 40 L-20 26 Z" fill="url(#${grad})"/>
  <rect x="-52" y="-34" width="70" height="60" rx="30" fill="url(#${grad})"/>
  ${
    qmark
      ? `<text x="-17" y="6" font-family="Helvetica,Arial,sans-serif" font-size="42" font-weight="700"
               fill="#FFFFFF" text-anchor="middle">?</text>`
      : `<g fill="#FFFFFF" opacity=".92">
           <circle cx="-36" cy="-4" r="4"/><circle cx="-20" cy="-4" r="4"/><circle cx="-4" cy="-4" r="4"/>
         </g>`
  }
  <!-- 前泡 + 右下角尾巴 -->
  <path d="M40 40 L36 62 L18 44 Z" fill="${frontFill}"/>
  <rect x="-8" y="-6" width="66" height="52" rx="26" fill="${frontFill}"/>
  <g fill="${dotColor}">
    <circle cx="8" cy="20" r="3.6"/><circle cx="22" cy="20" r="3.6"/><circle cx="36" cy="20" r="3.6"/>
  </g>`
}

/* ---------------------------------------------------------------- 耳机 */

/** 头戴耳机：弧形头梁 + 两个耳罩 + 中间声波 */
function headphones({ cx, cy, s = 1 }) {
  return `
  <g transform="translate(${cx} ${cy}) scale(${s})">
    <!-- 头梁 -->
    <path d="M-40 6 C-40 -34 -22 -52 0 -52 C22 -52 40 -34 40 6"
          fill="none" stroke="url(#hpBand)" stroke-width="15" stroke-linecap="round"/>
    <!-- 耳罩（外）+ 内侧软垫 -->
    <rect x="-54" y="-8" width="28" height="50" rx="14" fill="url(#hpCup)"/>
    <rect x="26" y="-8" width="28" height="50" rx="14" fill="url(#hpCup)"/>
    <rect x="-45" y="-1" width="10" height="36" rx="5" fill="#D6CBF4" opacity=".9"/>
    <rect x="35" y="-1" width="10" height="36" rx="5" fill="#D6CBF4" opacity=".9"/>
    <!-- 罩体内侧阴影 -->
    <rect x="-54" y="30" width="28" height="12" rx="6" fill="#5F4CA8" opacity=".12"/>
    <rect x="26" y="30" width="28" height="12" rx="6" fill="#5F4CA8" opacity=".12"/>
    <!-- 声波 -->
    ${bars({ x: -19, y: 14, items: [[6, 14], [6, 26], [6, 18], [6, 10]], gap: 5, color: '#B9AAEE' })}
  </g>`
}

/* ---------------------------------------------------------------- defs */
const defs = `
<defs>
  <linearGradient id="capHero" x1="0" y1="0" x2=".85" y2="1">
    <stop offset="0" stop-color="#9CC2EA"/><stop offset=".5" stop-color="#5A8FCD"/><stop offset="1" stop-color="#3E72B4"/>
  </linearGradient>
  <linearGradient id="capSoft" x1="0" y1="0" x2=".85" y2="1">
    <stop offset="0" stop-color="#C3DBF3"/><stop offset=".5" stop-color="#8FB6E2"/><stop offset="1" stop-color="#74A3D9"/>
  </linearGradient>
  <linearGradient id="bubOrange" x1="0" y1="0" x2=".8" y2="1">
    <stop offset="0" stop-color="#F7BC84"/><stop offset="1" stop-color="#EE9450"/>
  </linearGradient>
  <linearGradient id="bubGreen" x1="0" y1="0" x2=".8" y2="1">
    <stop offset="0" stop-color="#78C9A6"/><stop offset="1" stop-color="#47A583"/>
  </linearGradient>
  <linearGradient id="hpBand" x1="0" y1="0" x2=".7" y2="1">
    <stop offset="0" stop-color="#A896E4"/><stop offset="1" stop-color="#7E6BC8"/>
  </linearGradient>
  <linearGradient id="hpCup" x1="0" y1="0" x2=".9" y2="1">
    <stop offset="0" stop-color="#9C89DC"/><stop offset="1" stop-color="#6E5BBA"/>
  </linearGradient>
  <linearGradient id="paper" x1="0" y1="0" x2=".9" y2="1">
    <stop offset="0" stop-color="#FFFFFF"/><stop offset="1" stop-color="#E4F0FC"/>
  </linearGradient>
  <linearGradient id="penG" x1="0" y1="0" x2="1" y2="1">
    <stop offset="0" stop-color="#4A86CF"/><stop offset="1" stop-color="#245F9F"/>
  </linearGradient>
</defs>`

/* ---------------------------------------------------------------- 1. hero 主插画 92×130 */
const heroArt = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 92 130" width="92" height="130">
${defs}
  <!-- 背景极淡的书堆剪影，做层次不抢主体 -->
  <g opacity=".5" fill="#C9DEF6">
    <rect x="52" y="96" width="46" height="40" rx="5" transform="rotate(-8 52 96)"/>
    <rect x="46" y="104" width="52" height="12" rx="6" transform="rotate(-8 46 104)"/>
  </g>
  <!-- 声波：短 / 高 / 中，压在话筒头左上方 -->
  ${bars({ x: 26, y: 24, items: [[6.5, 16], [6.5, 32], [6.5, 21]], gap: 6.5, color: '#9CBEE4' })}
  ${mic({ cx: 58, cy: 31, s: 0.85, tone: MIC_TONES.hero, grad: 'capHero' })}
</svg>`

/* ---------------------------------------------------------------- 2. Band 圆环（不含文字） */
const bandRing = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 140 140" width="140" height="140">
  <circle cx="70" cy="70" r="66" fill="#FFFFFF"/>
  <circle cx="70" cy="70" r="57" fill="none" stroke="#CFE2F7" stroke-width="8"/>
  <path d="M16.4 89.5 A57 57 0 1 1 123.6 89.5" fill="none" stroke="url(#ringArc)" stroke-width="8" stroke-linecap="round"/>
  <defs>
    <linearGradient id="ringArc" x1="0" y1="1" x2="1" y2="0">
      <stop offset="0" stop-color="#5C9BDD"/><stop offset="1" stop-color="#2F6FB4"/>
    </linearGradient>
  </defs>
</svg>`

/* ---------------------------------------------------------------- 3. 四张模式卡插画 96×76
   构图统一：主体靠左、留右侧给右上角的箭头按钮（参考图就是这样排的） */
const modeTalk = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 96 76" width="96" height="76">
${defs}
  ${bars({ x: 68, y: 32, items: [[5.5, 13], [5.5, 27], [5.5, 18]], gap: 5.5, color: '#8BB4E0' })}
  ${mic({ cx: 34, cy: 2, s: 0.62, tone: MIC_TONES.soft, grad: 'capSoft' })}
</svg>`

const modeQa = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 96 76" width="96" height="76">
${defs}
  <!-- 右上三道灵气 -->
  <g stroke="#F3AC74" stroke-width="4" stroke-linecap="round" opacity=".85">
    <path d="M60 12 L64 4"/><path d="M70 18 L78 12"/><path d="M46 8 L47 0"/>
  </g>
  <g transform="translate(46 40) scale(0.66)">
    ${bubblePair({ backFill: 'url(#bubOrange)', frontFill: '#FFFDFA', dotColor: '#F2A468', qmark: true, grad: 'bubOrange' })}
  </g>
</svg>`

const modeChat = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 96 76" width="96" height="76">
${defs}
  <g transform="translate(46 40) scale(0.66)">
    ${bubblePair({ backFill: 'url(#bubGreen)', frontFill: '#FFFFFF', dotColor: '#57AF8D', qmark: false, grad: 'bubGreen' })}
  </g>
</svg>`

const modeListen = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 96 76" width="96" height="76">
${defs}
  ${headphones({ cx: 48, cy: 40, s: 0.62 })}
</svg>`

/* ---------------------------------------------------------------- 4. 每日挑战题卡 72×78 */
const dailyArt = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 72 78" width="72" height="78">
${defs}
  <g transform="rotate(-9 30 44)">
    <rect x="3" y="12" width="56" height="66" rx="7" fill="#BBD7F2" opacity=".42"/>
    <rect x="-1" y="8" width="56" height="66" rx="7" fill="url(#paper)" stroke="#D3E6FA" stroke-width="1.4"/>
    <text x="27" y="34" font-family="Helvetica,Arial,sans-serif" font-size="15" font-weight="700"
          fill="#2F6FB4" text-anchor="middle" letter-spacing=".7">IELTS</text>
    <g fill="#CFE3F7">
      <rect x="10" y="43" width="32" height="2.8" rx="1.4"/>
      <rect x="10" y="51" width="24" height="2.8" rx="1.4"/>
      <rect x="10" y="59" width="28" height="2.8" rx="1.4"/>
    </g>
  </g>
  <!-- 笔 -->
  <g transform="rotate(42 46 40)">
    <rect x="43" y="10" width="7" height="34" rx="3.2" fill="url(#penG)"/>
    <path d="M43 44 L46.5 52 L50 44 Z" fill="#245F9F"/>
    <rect x="43" y="10" width="7" height="5" rx="2.5" fill="#6FA4DC"/>
  </g>
  <!-- 灵气 -->
  <g stroke="#A9C9EE" stroke-width="2.6" stroke-linecap="round" opacity=".9">
    <path d="M56 14 L60 7"/><path d="M64 22 L69 17"/>
  </g>
</svg>`

/* ---------------------------------------------------------------- 5. 图标（导航 / 日历） */
function icon(paths, color, size = 26, fill = 'none') {
  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="${size * 4}" height="${size * 4}">
    <g fill="${fill}" stroke="${color}" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round">
      ${paths}
    </g>
  </svg>`
}

const ICONS = {
  'nav-home': '<path d="M4 10.6 L12 3.8 L20 10.6 V19.2 A1.2 1.2 0 0 1 18.8 20.4 H15 V14.4 H9 V20.4 H5.2 A1.2 1.2 0 0 1 4 19.2 Z"/>',
  'nav-chart':
    '<rect x="4" y="11" width="3.4" height="9" rx="1.2"/><rect x="10.3" y="4" width="3.4" height="16" rx="1.2"/><rect x="16.6" y="8" width="3.4" height="12" rx="1.2"/>',
  'nav-user': '<circle cx="12" cy="8.2" r="3.6"/><path d="M4.8 20.4 C4.8 16.6 8 14.4 12 14.4 C16 14.4 19.2 16.6 19.2 20.4"/>',
}

const CALENDAR =
  '<rect x="3.4" y="5.2" width="17.2" height="15.4" rx="2.6"/><path d="M8 3.2 V7"/><path d="M16 3.2 V7"/><path d="M3.4 10.2 H20.6"/>'

/** 选中态：房子实心（参考图里选中的「训练」是填充蓝） */
const NAV_HOME_FILLED =
  '<path d="M12 3.4 L20.4 10.4 A1 1 0 0 1 20.7 11.1 V19.4 A1.1 1.1 0 0 1 19.6 20.5 H14.8 V15.2 A.8.8 0 0 0 14 14.4 H10 A.8.8 0 0 0 9.2 15.2 V20.5 H4.4 A1.1 1.1 0 0 1 3.3 19.4 V11.1 A1 1 0 0 1 3.6 10.4 Z"/>'

/* ---------------------------------------------------------------- 渲染 */
const jobs = [
  ['hero-art', heroArt, 92, 130],
  ['band-ring', bandRing, 140, 140],
  ['mode-talk', modeTalk, 96, 76],
  ['mode-qa', modeQa, 96, 76],
  ['mode-chat', modeChat, 96, 76],
  ['mode-listen', modeListen, 96, 76],
  ['daily-art', dailyArt, 72, 78],
  ['icon-calendar', icon(CALENDAR, '#5B7A99', 24), 96, 96],
  ['nav-home', icon(ICONS['nav-home'], '#8A9AAB'), 104, 104],
  ['nav-home-on', icon(NAV_HOME_FILLED, '#2F7CC9', 26, '#2F7CC9'), 104, 104],
  ['nav-chart', icon(ICONS['nav-chart'], '#8A9AAB'), 104, 104],
  ['nav-chart-on', icon(ICONS['nav-chart'], '#2F7CC9'), 104, 104],
  ['nav-user', icon(ICONS['nav-user'], '#8A9AAB'), 104, 104],
  ['nav-user-on', icon(ICONS['nav-user'], '#2F7CC9'), 104, 104],
]

const browser = await chromium.launch({
  executablePath: 'C:/Program Files/Google/Chrome/Application/chrome.exe',
  args: ['--no-proxy-server'],
})
const page = await browser.newPage({ deviceScaleFactor: 4 })
for (const [name, svg, w, h] of jobs) {
  await page.setContent(
    `<style>html,body{margin:0;padding:0;background:transparent}svg{display:block}</style>${svg}`,
    { waitUntil: 'load' },
  )
  const el = await page.locator('svg').first()
  await el.screenshot({ path: `${OUT}/${name}.png`, omitBackground: true })
  writeFileSync(`docs/art/${name}.svg`, svg)
  console.log(`  ${name}.png  ${w}×${h} @4x`)
}
await browser.close()
console.log(`\n共 ${jobs.length} 张，输出到 ${OUT}`)
