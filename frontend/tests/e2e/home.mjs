/** 可复现 H5 回归：仅 mock 网络边界，验证真实构建产物；不冒充微信真机验收。 */
import assert from 'node:assert/strict'
import { createServer } from 'node:http'
import { readFile, stat } from 'node:fs/promises'
import { existsSync } from 'node:fs'
import { resolve, extname, sep } from 'node:path'
import { fileURLToPath } from 'node:url'
import { chromium } from 'playwright-core'

const root = fileURLToPath(new URL('../../dist/build/h5/', import.meta.url))
assert.ok(existsSync(resolve(root, 'index.html')), 'Run npm run build:h5 first')
const mime = { '.js': 'application/javascript', '.css': 'text/css', '.html': 'text/html', '.png': 'image/png', '.svg': 'image/svg+xml' }
const server = createServer(async (req, res) => {
  try {
    const url = new URL(req.url, 'http://localhost')
    const path = resolve(root, '.' + decodeURIComponent(url.pathname === '/' ? '/index.html' : url.pathname))
    if (!path.startsWith(resolve(root) + sep)) { res.writeHead(403).end(); return }
    await stat(path)
    res.setHeader('content-type', mime[extname(path)] || 'application/octet-stream')
    res.end(await readFile(path))
  } catch { res.writeHead(404).end() }
})
await new Promise((done) => server.listen(0, '127.0.0.1', done))
const base = `http://127.0.0.1:${server.address().port}/index.html`
const localChrome = ['C:/Program Files/Google/Chrome/Application/chrome.exe', 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe'].find(existsSync)
let browser
try {
  browser = await chromium.launch({ executablePath: process.env.E2E_CHROME || localChrome, args: ['--no-proxy-server'] })
  const errors = []
  async function newPage(activated, width = 393) {
    const page = await browser.newPage({ viewport: { width, height: 852 } })
    page.on('pageerror', (e) => errors.push(e.message))
    await page.addInitScript(() => localStorage.setItem('yanlianAccessToken', 'e2e-fixture'))
    await page.route('**/api/v1/**', async (route) => {
      const url = new URL(route.request().url())
      let data = {}
      if (url.pathname.endsWith('/auth/me')) data = { activated, id: 'e2e' }
      else if (url.pathname.endsWith('/quota')) data = { activated, unlimited: activated, mock_left: 0, drill_left: 0 }
      else if (url.pathname.endsWith('/prefs')) data = { target_band: 6.5 }
      else if (url.pathname.endsWith('/stats')) data = { days_practiced: 75, total_records: 76, current_band: 6, last_mode: 'drill_p3' }
      else if (url.pathname.endsWith('/topics')) data = { prep_sec: 60, speak_sec: 120, families: [{
        key: 'daily', name_cn: '日常生活', name_en: 'Daily life', part1_count: 1, part2_count: 1, part3_count: 1,
        part1: [{ id: 'p1-home', title: 'Home', questions: ['Do you like your home?'], answers: ['Yes, I do. It is comfortable and close to my workplace.'], challenge: ['fc'] }],
        part2: [{ id: 'p2-home', title: 'Describe your home', cue_card: ['where it is', 'what you like about it'], sample_answer: 'I live in a quiet apartment near the city centre.', challenge: ['lr'] }],
        part3: [{ id: 'p3-home', title: 'Homes in cities', questions: ['How have homes changed?'], answers: ['Homes have become more convenient because technology is part of daily life.'], challenge: ['gra'] }],
      }] }
      else if (url.pathname.endsWith('/favorites')) data = { items: [] }
      else if (url.pathname.includes('/favorites/')) data = { ok: true }
      else if (url.pathname.endsWith('/scripts')) {
        const mode = url.searchParams.get('mode')
        data = { mode, script_id: 'p-e2e', title: 'Describe a useful skill', topic: 'Learning',
          questions: ['How do people learn new skills?'], cue_card: ['what it is', 'when you learned it', 'who helped you', 'and explain why it is useful'],
          prep_sec: 60, speak_sec: 120, part1: { questions: ['Do you work or study?'] }, part3: { asks: ['How has learning changed?'] } }
      }
      else if (url.pathname.endsWith('/status')) data = { en_model_ready: true }
      await route.fulfill({ json: data })
    })
    return page
  }
  for (const width of [393, 1280]) {
    const page = await newPage(true, width)
    await page.goto(`${base}#/pages/index/index`)
    await page.locator('.mode').first().waitFor()
    await page.waitForFunction(() => [...document.querySelectorAll('.stat__v')].some((el) => el.textContent === '75'))
    await page.getByText('6.0', { exact: true }).waitFor()
    assert.equal(await page.locator('.mode').count(), 4)
    assert.equal(await page.locator('.mock-entry').count(), 1)
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true)
    if (width > 680) assert.ok(Math.abs(await page.evaluate(() => parseFloat(getComputedStyle(document.documentElement).fontSize)) - 16.767) < 0.1)
    // 滚到底后，最后一行说明应完整位于固定底栏上方。
    await page.evaluate(() => window.scrollTo(0, document.documentElement.scrollHeight))
    await page.waitForTimeout(300)
    const foot = await page.locator('.foot').boundingBox()
    const nav = await page.locator('.nav').boundingBox()
    assert.ok(foot && nav && foot.y + foot.height <= nav.y + 2, 'Bottom navigation covers footer')
    await page.close()
  }
  const screenshotPage = await newPage(false)
  await screenshotPage.goto(`${base}#/pages/index/index`)
  await screenshotPage.locator('.mock-entry').waitFor()
  await screenshotPage.getByText('--', { exact: true }).first().waitFor()
  await screenshotPage.screenshot({ path: resolve(root, '../../../test-results/home-ui.png'), fullPage: true })
  await screenshotPage.close()
  for (const selector of ['.mode:nth-child(1)', '.mode:nth-child(2)', '.mode:nth-child(3)', '.mode:nth-child(4)', '.mock-entry', '.daily__card']) {
    const page = await newPage(false)
    await page.goto(`${base}#/pages/index/index`)
    await page.locator(selector).click()
    await page.getByText('需要激活', { exact: true }).waitFor()
    assert.ok(page.url().includes('/pages/index/index'))
    await page.close()
  }
  const entries = [
    ['.mode:nth-child(1)', '/pages/english-call/english-call'],
    ['.mode:nth-child(2)', '/pages/exam/exam?mode=drill_p1'],
    ['.mode:nth-child(3)', '/pages/topics/topics'],
    ['.mode:nth-child(4)', '/pages/listening/listening'],
    ['.mock-entry', '/pages/exam/exam?mode=mock'],
    ['.daily__card', '/pages/exam/exam?mode=drill_p'],
  ]
  for (const [selector, destination] of entries) {
    const page = await newPage(true)
    await page.goto(`${base}#/pages/index/index`)
    await page.locator(selector).click()
    await page.waitForURL((url) => url.hash.includes(destination))
    await page.close()
  }
  const topicsPage = await newPage(true)
  await topicsPage.goto(`${base}#/pages/topics/topics`)
  await topicsPage.locator('.card').first().waitFor()
  await topicsPage.getByText('Part 1', { exact: true }).click()
  await topicsPage.locator('.search input').fill('Home')
  await topicsPage.waitForTimeout(150)
  await topicsPage.getByText('Home', { exact: true }).waitFor()
  await topicsPage.locator('.card__favorite').first().click()
  await topicsPage.getByText('已收藏', { exact: true }).waitFor()
  await topicsPage.getByText('收藏', { exact: true }).last().click()
  assert.equal(await topicsPage.locator('.card').count(), 1, 'Favorite tab should show the saved question')
  // 现在目录里的卡片先展开题目行，点题目行再进独立单题页看答案（a13b28f 起的交互）
  await topicsPage.locator('.card__head').click()
  await topicsPage.locator('.q-row').first().waitFor()
  await topicsPage.locator('.q-row').first().click()
  await topicsPage.getByText('Yes, I do. It is comfortable and close to my workplace.', { exact: true }).waitFor()
  assert.ok(topicsPage.url().includes('/pages/topic-detail/topic-detail'), 'Reading a bank card should open topic detail')
  await topicsPage.close()
  const reportPage = await newPage(true)
  await reportPage.addInitScript(() => {
    if (sessionStorage.getItem('report-fixture-seeded')) return
    sessionStorage.setItem('report-fixture-seeded', '1')
    const report = { mode: 'drill_p3', topic: 'Learning', transcript: 'Learning takes practice.',
      sample_answer: Array(120).fill('practice').join(' '), reference_answer: Array(480).fill('learning').join(' '),
      overall: { band: 6, dimension_count: 3 }, meta: { band_estimated: true } }
    localStorage.setItem('yanlianIeltsReport', JSON.stringify({ type: 'object', data: report }))
    localStorage.setItem('yanlianExamMode', JSON.stringify({ type: 'string', data: 'drill_p1' }))
  })
  await reportPage.goto(`${base}#/pages/report/report`)
  await reportPage.getByText('PART 3 · ESTIMATE', { exact: true }).waitFor()
  await reportPage.getByText('REFERENCE', { exact: true }).waitFor()
  await reportPage.getByText('SAMPLE', { exact: true }).waitFor()
  await reportPage.evaluate(() => {
    const report = { mode: 'mock', overall: { band: 6, dimension_count: 3 },
      answer_frame: { name_cn: '旧数据错误骨架', steps: [1, 2, 3].map(() => ({ cn: '说明', en: 'For example, ___.' })),
        example: Array(50).fill('example').join(' ') } }
    localStorage.setItem('yanlianIeltsReport', JSON.stringify({ type: 'object', data: report }))
  })
  await reportPage.reload()
  await reportPage.getByText('ESTIMATED BAND', { exact: true }).first().waitFor()
  assert.equal(await reportPage.getByText('STRUCTURE', { exact: true }).count(), 0, 'Mock must not render a single-part frame')
  assert.deepEqual(errors, [], `Unexpected page errors: ${errors.join('; ')}`)
  console.log('PASS: mobile/desktop geometry, 75-day stats, activation gates, all entries, report mode and 480-word reference')
} finally {
  if (browser) await browser.close()
  await new Promise((done) => server.close(done))
}
