/** 微信开发者工具专用冒烟。需要已登录且开启服务端口；缺环境明确失败。 */
const assert = require('node:assert/strict')
const { existsSync } = require('node:fs')
const { resolve } = require('node:path')
const automator = require('miniprogram-automator')

async function main() {
  const projectPath = resolve(__dirname, '../../dist/build/mp-weixin')
  assert.ok(existsSync(resolve(projectPath, 'app.json')), 'Run npm run build:mp-weixin first')
  const cliPath = process.env.WECHAT_DEVTOOLS_CLI
  if (!process.env.MP_AUTOMATION_WS && (!cliPath || !existsSync(cliPath))) {
    throw new Error('微信开发者工具未连接：请设置 WECHAT_DEVTOOLS_CLI（cli.bat 绝对路径）或 MP_AUTOMATION_WS；此结果不算通过')
  }
  const mini = process.env.MP_AUTOMATION_WS
    ? await automator.connect({ wsEndpoint: process.env.MP_AUTOMATION_WS })
    : await automator.launch({ cliPath, projectPath, timeout: 60000 })
  const errors = []
  mini.on('exception', (e) => errors.push(e))
  const previousToken = await mini.callWxMethod('getStorageSync', 'yanlianAccessToken')
  try {
    await mini.callWxMethod('setStorageSync', 'yanlianAccessToken', 'mp-smoke-fixture')
    await mini.mockWxMethod('request', function (options) {
      let data = {}
      if (options.url.includes('/auth/me')) data = { activated: true }
      else if (options.url.includes('/quota')) data = { activated: true, unlimited: true }
      else if (options.url.includes('/stats')) data = { days_practiced: 75, total_records: 76, current_band: 6 }
      else if (options.url.includes('/scripts')) data = {
        script_id: 'p-smoke', title: 'Describe a useful skill', topic: 'Learning',
        mode: /mode=([^&]+)/.exec(options.url)?.[1] || 'drill_p1',
        questions: ['How do people learn new skills?'], cue_card: ['what it is', 'when you learned it', 'who helped you', 'and explain why it is useful'],
        prep_sec: 60, speak_sec: 120,
        part1: { questions: ['Do you work or study?'] }, part3: { asks: ['How has learning changed?'] },
      }
      else if (options.url.includes('/status')) data = { en_model_ready: true }
      return { statusCode: 200, data }
    })
    for (const brokenCapsule of [false, true]) {
      if (brokenCapsule) await mini.mockWxMethod('getMenuButtonBoundingClientRect', { top: 0, bottom: 0 })
      let page = await mini.reLaunch('/pages/index/index')
      await page.waitFor('.mock-entry')
      assert.equal((await page.$$('.mode')).length, 4)
      const brand = await page.$('.brand')
      const pos = await brand.offset()
      const sys = await mini.systemInfo()
      const menu = await mini.callWxMethod('getMenuButtonBoundingClientRect')
      assert.ok(pos.top >= (brokenCapsule ? (sys.statusBarHeight || 0) + 44 : menu.bottom), 'Brand overlaps capsule')
      await mini.pageScrollTo(10000)
      await page.waitFor(300)
      const foot = await page.$('.foot')
      const nav = await page.$('app-bottom-nav')
      assert.ok(nav, 'Missing bottom navigation component')
      const innerNav = await nav.$('.nav')
      const fp = await foot.offset(), fs = await foot.size(), np = await innerNav.offset()
      assert.ok(Number(fp.top) + Number(fs.height) <= Number(np.top) + 2, 'Bottom navigation covers footer')
      if (brokenCapsule) await mini.restoreWxMethod('getMenuButtonBoundingClientRect')
    }
    const destinations = ['pages/english-call/english-call', 'pages/exam/exam', 'pages/english-chat/english-chat', 'pages/listening/listening']
    for (let i = 0; i < 4; i++) {
      const page = await mini.reLaunch('/pages/index/index')
      await page.waitFor('.mode')
      await (await page.$$('.mode'))[i].tap()
      await page.waitFor(500)
      assert.equal((await mini.currentPage()).path, destinations[i])
    }
    const page = await mini.reLaunch('/pages/index/index')
    await page.waitFor('.mock-entry')
    await (await page.$('.mock-entry')).tap()
    await page.waitFor(500)
    assert.equal((await mini.currentPage()).query.mode, 'mock')
    assert.deepEqual(errors, [])
    console.log('PASS: 微信模拟器首页、胶囊兜底、安全区、四卡导航、完整模考入口（网络使用 fixture）')
  } finally {
    await mini.restoreWxMethod('request')
    await mini.restoreWxMethod('getMenuButtonBoundingClientRect')
    if (previousToken) await mini.callWxMethod('setStorageSync', 'yanlianAccessToken', previousToken)
    else await mini.callWxMethod('removeStorageSync', 'yanlianAccessToken')
    await mini.disconnect()
  }
}
main().catch((e) => { console.error(e.message); process.exitCode = 1 })
