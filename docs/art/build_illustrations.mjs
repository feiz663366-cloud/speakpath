/**
 * 首页插画资源生成器（源文件即本脚本，产物是 PNG）
 *
 * 为什么要 PNG 而不是直接用 SVG：微信小程序 <image> 对 SVG 支持不稳（iOS 端
 * 时常直接不渲染），所以统一在构建前把 SVG 渲染成 3 倍图 PNG 放进
 * frontend/src/static/illustrations/。改插画只改这个文件，然后跑：
 *
 *   node docs/art/build_illustrations.mjs
 *   python docs/art/optimize_png.py      # 再压一遍体积（411K → 68K）
 *   python docs/art/optimize_png.py      # 再压一遍体积（411K → 68K）
 *
 * ⚠️ 画布比例必须等于容器比例：`<image mode="aspectFit">` 按「两边都不超出」
 * 缩放，画布比容器扁/窄都会留白，把主体整体缩小一圈。对应关系：
 *      hero-art    300×220 (1.36)  ←  .hero__art  268×197
 *      mode-*.png  246×160 (1.54)  ←  .mode__art  148×96
 *      daily-art   260×160 (1.63)  ←  .daily__art 140×86
 *
 * 风格约定（与参考图对齐）：
 *   · 扁平 + 轻微渐变，不用描边勾线，靠形体和明暗分层
 *   · 主蓝 #2F5E9E 深 / #3E71B8 中 / #6D9BD8 浅 / #A9C9EE 淡 / #D7E8FA 雾
 *   · 每个插画留 2–8px 安全边距，保证小尺寸下不被切边
 */
import { createRequire } from 'node:module'
import { mkdirSync, writeFileSync } from 'node:fs'
const require = createRequire('C:/Users/胡嘉程/.workbuddy/binaries/node/workspace/anchor.js')
const { chromium } = require('playwright-core')

const OUT = 'D:/WorkBuddy/工作/言练AI/frontend/src/static/illustrations'
mkdirSync(OUT, { recursive: true })

/* ---------------------------------------------------------------- 零件 */

/**
 * 播音麦克风（防震架 + 底座）。
 * 比例刻意做「粗短」：总高 152 / 宽 88 ≈ 0.58，和参考图一致；
 * 太瘦长的话缩进卡片会变成一根针。
 */
function mic({ cx, cy, scale = 1 }) {
  return `
  <g transform="translate(${cx} ${cy}) scale(${scale}) scale(1.16 1)">
    <ellipse cx="0" cy="70" rx="44" ry="8" fill="#2F5E9E" opacity=".12"/>
    <ellipse cx="0" cy="60" rx="42" ry="10" fill="url(#micBase)"/>
    <rect x="-5" y="32" width="10" height="30" rx="4" fill="#4477BE"/>
    <path d="M-40-2 C-40 30 -24 42 0 42 C24 42 40 30 40-2"
          fill="none" stroke="#4477BE" stroke-width="7" stroke-linecap="round"/>
    <circle cx="-40" cy="0" r="6" fill="#2F5E9E"/>
    <circle cx="40" cy="0" r="6" fill="#2F5E9E"/>
    <rect x="-44" y="-17" width="88" height="17" rx="8.5" fill="url(#micBand)"/>
    <rect x="-31" y="-92" width="62" height="84" rx="26" fill="url(#micCap)"/>
    <ellipse cx="0" cy="-10" rx="30" ry="7" fill="#5C8FCF" opacity=".45"/>
    <ellipse cx="-12" cy="-68" rx="9" ry="15" fill="#FFFFFF" opacity=".34"/>
    <g fill="#3E6FB0" opacity=".48">
      ${[-70, -58, -46, -34]
        .map((y) => [-16, -5, 6, 17].map((x) => `<circle cx="${x}" cy="${y}" r="2.2"/>`).join(''))
        .join('')}
    </g>
  </g>`
}

/** 声波柱（三根，中间那根最高） */
function bars({ x, y, color = '#7FA9DC', items = [[8, 22], [8, 36], [8, 16]], gap = 6 }) {
  let cur = x
  return items
    .map(([w, h], i) => {
      const c = i === 1 ? color : i === 0 ? '#A9C9EE' : '#C9DFF5'
      const s = `<rect x="${cur}" y="${y - h / 2}" width="${w}" height="${h}" rx="${w / 2}" fill="${c}"/>`
      cur += w + gap
      return s
    })
    .join('')
}

/** 一摞书（参考图右下角）：封面 + 右侧露出的书页 + 底边暗部 */
function books({ x, y, scale = 1 }) {
  const book = (dy, w, cover, tilt) => `
    <g transform="translate(0 ${dy}) rotate(${tilt})">
      <rect x="0" y="0" width="${w}" height="22" rx="6" fill="${cover}"/>
      <rect x="${w * 0.68}" y="2.5" width="${w * 0.28}" height="17" rx="3" fill="#EAF3FD"/>
      <rect x="0" y="0" width="${w}" height="22" rx="6" fill="url(#bookShade)"/>
      <rect x="2" y="16" width="${w - 4}" height="5" rx="2.5" fill="#24548F" opacity=".16"/>
    </g>`
  return `<g transform="translate(${x} ${y}) scale(${scale})">
    ${book(44, 96, '#24548F', -1)}${book(23, 88, '#6D9BD8', 1.5)}${book(2, 100, '#3E71B8', -2)}
  </g>`
}

/** 大本钟剪影（雾蓝色，做背景层次） */
function bigben({ x, y, scale = 1 }) {
  return `
  <g transform="translate(${x} ${y}) scale(${scale})" fill="#C4DCF4">
    <path d="M14 240 L14 96 L26 96 L26 70 L18 70 L30 30 L42 70 L34 70 L34 96 L46 96 L46 240 Z"/>
    <circle cx="30" cy="112" r="10" fill="#EAF3FD"/>
    <circle cx="30" cy="112" r="10" fill="none" stroke="#BBD6EF" stroke-width="2"/>
  </g>`
}

/* ---------------------------------------------------------------- 公共 defs */
const defs = `
<defs>
  <linearGradient id="micCap" x1="0" y1="0" x2="1" y2="1">
    <stop offset="0" stop-color="#B9D5F3"/><stop offset=".55" stop-color="#7FA9DC"/><stop offset="1" stop-color="#5C8FCF"/>
  </linearGradient>
  <linearGradient id="micBand" x1="0" y1="0" x2="0" y2="1">
    <stop offset="0" stop-color="#6D9BD8"/><stop offset="1" stop-color="#3E71B8"/>
  </linearGradient>
  <linearGradient id="micBase" x1="0" y1="0" x2="0" y2="1">
    <stop offset="0" stop-color="#4A7CBE"/><stop offset="1" stop-color="#2F5E9E"/>
  </linearGradient>
  <linearGradient id="bookShade" x1="0" y1="0" x2="0" y2="1">
    <stop offset="0" stop-color="#FFFFFF" stop-opacity=".18"/><stop offset="1" stop-color="#2F5E9E" stop-opacity=".16"/>
  </linearGradient>
</defs>`

/* ---------------------------------------------------------------- 1. 顶部主插画 300×220 */
const heroArt = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="28 4 248 212" width="248" height="212">
${defs}
  <g opacity=".75">${bigben({ x: 236, y: 34, scale: 0.6 })}</g>
  <g>
    <path d="M196 46 L196 58 L186 72 L206 72 L196 58 Z" fill="#BBD7F2"/>
    <rect x="166" y="8" width="68" height="44" rx="22" fill="#BBD7F2"/>
    <g fill="#FFFFFF">
      <circle cx="186" cy="30" r="3.6"/><circle cx="200" cy="30" r="3.6"/><circle cx="214" cy="30" r="3.6"/>
    </g>
  </g>
  <g stroke="#3E71B8" stroke-width="4.6" stroke-linecap="round" opacity=".8">
    <path d="M58 30 L52 18"/>
    <path d="M76 24 L76 10"/>
    <path d="M94 30 L100 18"/>
  </g>
  ${mic({ cx: 76, cy: 126, scale: 1 })}
  <g>
    <ellipse cx="196" cy="208" rx="42" ry="7" fill="#2F5E9E" opacity=".1"/>
    ${books({ x: 148, y: 142, scale: 0.92 })}
  </g>
</svg>`

/* ---------------------------------------------------------------- 2. Band 圆环（不含文字） */
const bandRing = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 140 140" width="140" height="140">
  <circle cx="70" cy="70" r="64" fill="#FFFFFF"/>
  <circle cx="70" cy="70" r="57" fill="none" stroke="#C9DFF6" stroke-width="9"/>
  <path d="M16.4 89.5 A57 57 0 1 1 123.6 89.5" fill="none" stroke="url(#ringArc)" stroke-width="9" stroke-linecap="round"/>
  <defs>
    <linearGradient id="ringArc" x1="0" y1="1" x2="1" y2="0">
      <stop offset="0" stop-color="#5C8FCF"/><stop offset="1" stop-color="#24548F"/>
    </linearGradient>
  </defs>
</svg>`

/* ---------------------------------------------------------------- 3. 四张模式卡插画 246×160 */
const modeTalk = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 246 160" width="246" height="160">
${defs}
  ${mic({ cx: 74, cy: 86, scale: 0.92 })}
  ${bars({ x: 132, y: 80, items: [[8, 22], [8, 38], [8, 16]], gap: 6 })}
</svg>`

const modeQa = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 246 160" width="246" height="160">
${defs}
  <defs>
    <linearGradient id="bubA" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0" stop-color="#F9C48E"/><stop offset="1" stop-color="#EE9A56"/>
    </linearGradient>
  </defs>
  <path d="M58 96 L50 130 L92 100 Z" fill="url(#bubA)"/>
  <rect x="38" y="22" width="120" height="82" rx="30" fill="url(#bubA)"/>
  <text x="98" y="80" font-family="Helvetica,Arial,sans-serif" font-size="58" font-weight="700"
        fill="#FFF7EF" text-anchor="middle">?</text>
  <path d="M150 126 L143 152 L180 130 Z" fill="#FFFDFA"/>
  <rect x="130" y="86" width="92" height="54" rx="24" fill="#FFFDFA"/>
  <g fill="#EE9A56">
    <circle cx="155" cy="113" r="4.4"/><circle cx="173" cy="113" r="4.4"/><circle cx="191" cy="113" r="4.4"/>
  </g>
  <g stroke="#F2AE72" stroke-width="4.6" stroke-linecap="round" opacity=".8">
    <path d="M178 46 L186 32"/><path d="M198 58 L212 48"/>
  </g>
</svg>`

const modeChat = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 246 160" width="246" height="160">
${defs}
  <defs>
    <linearGradient id="bubG" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0" stop-color="#7FCBAE"/><stop offset="1" stop-color="#4EA985"/>
    </linearGradient>
  </defs>
  <path d="M58 100 L48 136 L94 104 Z" fill="url(#bubG)"/>
  <rect x="36" y="26" width="122" height="84" rx="30" fill="url(#bubG)"/>
  <g fill="#FFFFFF">
    <circle cx="76" cy="68" r="4.6"/><circle cx="97" cy="68" r="4.6"/><circle cx="118" cy="68" r="4.6"/>
  </g>
  <path d="M150 130 L142 156 L182 134 Z" fill="#FFFFFF"/>
  <rect x="130" y="88" width="94" height="56" rx="24" fill="#FFFFFF"/>
  <g fill="#6FBF9E">
    <circle cx="156" cy="116" r="4.4"/><circle cx="174" cy="116" r="4.4"/><circle cx="192" cy="116" r="4.4"/>
  </g>
</svg>`

const modeListen = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 246 160" width="246" height="160">
${defs}
  <defs>
    <linearGradient id="hpCup" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0" stop-color="#A794E0"/><stop offset="1" stop-color="#7461C4"/>
    </linearGradient>
    <linearGradient id="hpBand" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0" stop-color="#B3A2E8"/><stop offset="1" stop-color="#8A78D2"/>
    </linearGradient>
  </defs>
  <path d="M54 104 C54 52 80 28 122 28 C164 28 190 52 190 104"
        fill="none" stroke="url(#hpBand)" stroke-width="16" stroke-linecap="round"/>
  <rect x="38" y="88" width="40" height="60" rx="19" fill="url(#hpCup)"/>
  <rect x="166" y="88" width="40" height="60" rx="19" fill="url(#hpCup)"/>
  <rect x="46" y="97" width="11" height="42" rx="5.5" fill="#C7B8F0" opacity=".6"/>
  <rect x="174" y="97" width="11" height="42" rx="5.5" fill="#C7B8F0" opacity=".6"/>
  ${bars({ x: 98, y: 118, items: [[7, 18], [7, 30], [7, 22], [7, 12]], gap: 5, color: '#8A78D2' })}
</svg>`

/* ---------------------------------------------------------------- 4. 每日挑战题卡 260×160 */
const dailyArt = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 260 160" width="260" height="160">
${defs}
  <defs>
    <linearGradient id="paper" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0" stop-color="#FFFFFF"/><stop offset="1" stop-color="#DCEBFB"/>
    </linearGradient>
    <linearGradient id="pen" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0" stop-color="#4A80C8"/><stop offset="1" stop-color="#24548F"/>
    </linearGradient>
  </defs>
  <g transform="rotate(-7 100 80)">
    <rect x="46" y="18" width="100" height="128" rx="8" fill="#BBD7F2" opacity=".5"/>
    <rect x="40" y="12" width="100" height="128" rx="8" fill="url(#paper)" stroke="#CFE3F7" stroke-width="2"/>
    <text x="90" y="58" font-family="Helvetica,Arial,sans-serif" font-size="25" font-weight="700"
          font-style="italic" fill="#3E71B8" text-anchor="middle" letter-spacing="1">IELTS</text>
    <g fill="#CFE3F7">
      <rect x="57" y="74" width="68" height="5" rx="2.5"/>
      <rect x="57" y="89" width="52" height="5" rx="2.5"/>
      <rect x="57" y="104" width="62" height="5" rx="2.5"/>
    </g>
  </g>
  <g transform="rotate(38 160 90)">
    <rect x="154" y="52" width="13" height="72" rx="6" fill="url(#pen)"/>
    <rect x="154" y="114" width="13" height="14" rx="3" fill="#1C4478"/>
    <path d="M154 128 L160.5 142 L167 128 Z" fill="#24548F"/>
  </g>
  <g stroke="#7FA9DC" stroke-width="3.6" stroke-linecap="round" opacity=".7">
    <path d="M182 34 L192 24"/><path d="M188 52 L202 48"/>
  </g>
</svg>`

/* ---------------------------------------------------------------- 5. 图标（导航 / 日历） */
function icon(paths, color, size = 26) {
  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="${size * 4}" height="${size * 4}">
    <g fill="none" stroke="${color}" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round">
      ${paths}
    </g>
  </svg>`
}

const ICONS = {
  'nav-home': 'M4 10.6 L12 3.8 L20 10.6 V19.2 A1.2 1.2 0 0 1 18.8 20.4 H15 V14.4 H9 V20.4 H5.2 A1.2 1.2 0 0 1 4 19.2 Z',
  'nav-chart':
    '<rect x="4" y="11" width="3.4" height="9" rx="1.2"/><rect x="10.3" y="4" width="3.4" height="16" rx="1.2"/><rect x="16.6" y="8" width="3.4" height="12" rx="1.2"/>',
  'nav-user': '<circle cx="12" cy="8.2" r="3.6"/><path d="M4.8 20.4 C4.8 16.6 8 14.4 12 14.4 C16 14.4 19.2 16.6 19.2 20.4"/>',
}

const CALENDAR =
  '<rect x="3.4" y="5.2" width="17.2" height="15.4" rx="2.6"/><path d="M8 3.2 V7"/><path d="M16 3.2 V7"/><path d="M3.4 10.2 H20.6"/>'

/* ---------------------------------------------------------------- 渲染 */
const jobs = [
  ['hero-art', heroArt, 248, 212],
  ['band-ring', bandRing, 140, 140],
  ['mode-talk', modeTalk, 246, 160],
  ['mode-qa', modeQa, 246, 160],
  ['mode-chat', modeChat, 246, 160],
  ['mode-listen', modeListen, 246, 160],
  ['daily-art', dailyArt, 260, 160],
  ['icon-calendar', icon(CALENDAR, '#5B7A99', 24), 96, 96],
  ['nav-home', icon(ICONS['nav-home'], '#8A9AAB'), 104, 104],
  ['nav-home-on', icon(ICONS['nav-home'], '#2869A5'), 104, 104],
  ['nav-chart', icon(ICONS['nav-chart'], '#8A9AAB'), 104, 104],
  ['nav-chart-on', icon(ICONS['nav-chart'], '#2869A5'), 104, 104],
  ['nav-user', icon(ICONS['nav-user'], '#8A9AAB'), 104, 104],
  ['nav-user-on', icon(ICONS['nav-user'], '#2869A5'), 104, 104],
]

const browser = await chromium.launch({
  executablePath: 'C:/Program Files/Google/Chrome/Application/chrome.exe',
  args: ['--no-proxy-server'],
})
const page = await browser.newPage({ deviceScaleFactor: 3 })
for (const [name, svg, w, h] of jobs) {
  await page.setContent(
    `<style>html,body{margin:0;padding:0;background:transparent}svg{display:block}</style>${svg}`,
    { waitUntil: 'load' },
  )
  const el = await page.locator('svg').first()
  await el.screenshot({ path: `${OUT}/${name}.png`, omitBackground: true })
  writeFileSync(`docs/art/${name}.svg`, svg)
  console.log(`  ${name}.png  ${w}×${h} @3x`)
}
await browser.close()
console.log(`\n共 ${jobs.length} 张，输出到 ${OUT}`)
