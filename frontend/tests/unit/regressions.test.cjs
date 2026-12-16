const { test } = require('node:test')
const assert = require('node:assert/strict')
const { readFileSync } = require('node:fs')
const { resolve } = require('node:path')
const vm = require('node:vm')
const ts = require('typescript')

// 使用仓库现有 TS 编译器，外部 API 明确注入；直接执行生产模块，不复制业务实现。
function loadModule(name, mocks = {}, globals = {}) {
  const filename = resolve(__dirname, '../../src/services', name + '.ts')
  const code = ts.transpileModule(readFileSync(filename, 'utf8'), {
    compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2020 },
  }).outputText
  const exports = {}
  vm.runInNewContext(code, {
    exports, __ENABLE_PREVIEW__: false, ...globals,
    require(id) {
      assert.ok(Object.hasOwn(mocks, id), `Missing mock: ${id}`)
      return mocks[id]
    },
  }, { filename })
  return exports
}

test('capsule fallback reserves native navigation height for invalid geometry', () => {
  const { capsuleSpacing } = loadModule('home-state')
  for (const menu of [null, {}, { top: 0, bottom: 0 }, { top: 50, bottom: 40 }]) {
    assert.equal(capsuleSpacing(24, menu), 44)
  }
  assert.equal(capsuleSpacing(24, { top: 30, bottom: 62 }), 44)
  assert.equal(capsuleSpacing(44, { top: 50, bottom: 82 }), 44)
})

test('daily topic is stable on refresh and rotates through all parts', () => {
  const { dailyTopic } = loadModule('home-state')
  const parts = new Set()
  const topics = new Set()
  for (let day = 1; day <= 6; day++) {
    const early = dailyTopic(new Date(2026, 11, day, 0, 1))
    const late = dailyTopic(new Date(2026, 11, day, 23, 59))
    assert.equal(early.question, late.question)
    assert.equal(early.mode, `drill_p${early.part}`)
    parts.add(early.part)
    topics.add(early.question)
  }
  assert.equal(parts.size, 3)
  assert.equal(topics.size, 6)
})

test('sample range and report fetch retain server mode and estimated pronunciation', async () => {
  const api = loadModule('ielts-api', {
    './practice-api': { audioUrl: (s) => s },
    './http': { authRequest: async () => ({ report: {
      mode: 'drill_p3', overall: { band: 6.5 }, dimensions: [{ key: 'fc' }, { key: 'lr' }, { key: 'gra' }],
    } }) },
    '@preview/data': {},
  })
  assert.deepEqual(Array.from(api.sampleWordRange('drill_p1')), [25, 100])
  assert.deepEqual(Array.from(api.sampleWordRange('drill_p3')), [25, 140])
  assert.deepEqual(Array.from(api.sampleWordRange('mock')), [90, 400])
  assert.equal(api.countEnglishWords("It's a well-known place."), 4)
  assert.equal(api.hasCJK('hello 你好'), true)
  const { report } = await api.fetchIeltsReport('record-a')
  assert.equal(report.mode, 'drill_p3')
  assert.equal(report.pronunciation.status, 'unavailable')
  assert.equal(report.meta.dimension_count, 3)
  assert.equal(report.meta.band_estimated, true)
})

test('activation guard blocks inactive entries, clears cache after activation and handles failure', async () => {
  let activated = false
  let requests = 0
  let modals = 0
  let fail = false
  const guard = loadModule('activation-guard', {
    './activation-api': { activationApi: { me: async () => {
      requests++
      if (fail) throw new Error('offline')
      return { activated }
    } } },
  }, { uni: { showModal: (opts) => { modals++; opts.success({ confirm: false }) } } })
  assert.equal(await guard.promptActivation(), false)
  assert.equal(modals, 1)
  assert.equal(await guard.isActivated(), false)
  assert.equal(requests, 1)
  activated = true
  guard.clearActivationCache()
  assert.equal(await guard.promptActivation(), true)
  fail = true
  guard.clearActivationCache()
  // 网络失败沿用现有体验策略：前端放行，后端激活依赖仍权威拦截。
  assert.equal(await guard.isActivated(), true)
})

test('WeChat privacy authorization waits for an explicit user decision', async () => {
  let privacyCallback
  let modalOptions
  let authorization
  const privacy = loadModule('privacy', {}, {
    wx: {
      onNeedPrivacyAuthorization(callback) { privacyCallback = callback },
      requirePrivacyAuthorize(options) {
        authorization = options
        options.success()
      },
    },
    uni: { showModal(options) { modalOptions = options } },
  })

  privacy.registerPrivacyAuthorizationHandler()
  assert.equal(typeof privacyCallback, 'function')
  privacyCallback((decision) => {
    assert.deepEqual(JSON.parse(JSON.stringify(decision)), { event: 'agree' })
  })
  modalOptions.success({ confirm: true })
  await privacy.ensurePrivacyAuthorized()
  assert.equal(typeof authorization.success, 'function')

  let rejected = false
  privacyCallback((decision) => { rejected = decision.event === 'disagree' })
  modalOptions.success({ confirm: false })
  assert.equal(rejected, true)
})

test('open mode probe caches success and does not cache network failure', async () => {
  let requests = 0
  let openMode = true
  let fail = false
  const openModeMod = loadModule('open-mode', {
    './env': { API_BASE_URL: 'https://example.hf.space/api/v1' },
  }, {
    uni: {
      request(opts) {
        requests++
        if (fail) { opts.fail({ errMsg: 'network down' }); return }
        opts.success({ statusCode: 200, data: { open_mode: openMode } })
      },
    },
  })
  assert.equal(openModeMod.isOpenMode(), false)
  assert.equal(await openModeMod.detectOpenMode(), true)
  assert.equal(openModeMod.isOpenMode(), true)
  // 命中缓存，不再发请求
  assert.equal(await openModeMod.detectOpenMode(), true)
  assert.equal(requests, 1)

  openModeMod.resetOpenMode()
  fail = true
  assert.equal(await openModeMod.detectOpenMode(), false)
  assert.equal(openModeMod.isOpenMode(), false)
  fail = false
  openMode = false
  assert.equal(await openModeMod.detectOpenMode(), false)
  assert.equal(requests, 3)
})

test('analytics tracks visit/complete with a persistent anonymous visitor id', () => {
  const storage = new Map()
  const calls = []
  const analytics = loadModule('analytics', {
    './env': { API_BASE_URL: 'https://speakpath.onrender.com/api/v1' },
  }, {
    uni: {
      getStorageSync: (k) => storage.get(k) || '',
      setStorageSync: (k, v) => storage.set(k, v),
      request: (opts) => calls.push(opts),
    },
  })
  analytics.trackEvent('visit')
  analytics.trackEvent('complete')
  assert.equal(calls.length, 2)
  const ids = calls.map((c) => c.data.visitor_id)
  assert.equal(ids[0], ids[1], 'same visitor id across events')
  assert.match(ids[0], /^[A-Za-z0-9_-]{8,64}$/)
  assert.ok(calls[0].url.endsWith('/analytics/event'))
  assert.equal(calls[0].data.event, 'visit')
  assert.equal(calls[1].data.event, 'complete')
})

test('voice capture only uploads speech frames and pauses while AI is talking', () => {
  const { VoiceCapture } = loadModule('voice-capture', {
    './platform': { isMiniProgram: () => false },
    './privacy': { ensurePrivacyAuthorized: async () => {} },
  })
  const frames = []
  let starts = 0
  let ends = 0
  const cap = new VoiceCapture({
    onFrame: () => frames.push(1),
    onLevel: () => {},
    onSpeechStart: () => { starts++ },
    onSpeechEnd: () => { ends++ },
  }, { silenceMs: 320, frameMs: 20 })
  const makeFrame = (rms) => ({ pcm: new ArrayBuffer(640), rms })
  // 安静环境：不应上传任何帧
  for (let i = 0; i < 50; i++) cap.handleFrame(makeFrame(0.001))
  assert.equal(frames.length, 0)
  assert.equal(starts, 0)
  // 连续 4 帧大声才开口（80ms），随后上传语音帧
  for (let i = 0; i < 4; i++) cap.handleFrame(makeFrame(0.2))
  assert.equal(starts, 1)
  assert.equal(frames.length, 1)
  assert.ok(cap.takePreroll().length > 0, 'preroll kept for speech onset')
  // 静音 320ms 后结束说话，会上传过渡帧再发 onSpeechEnd
  for (let i = 0; i < 16; i++) cap.handleFrame(makeFrame(0.001))
  assert.equal(ends, 1)
  const before = frames.length
  // AI 说话期间挂起：再大声也不上传、不判定开口
  cap.setSuspended(true)
  for (let i = 0; i < 10; i++) cap.handleFrame(makeFrame(0.5))
  assert.equal(frames.length, before)
  assert.equal(starts, 1)
})

test('browser identity survives half-cleared storage and is stable per environment', () => {
  const storage = new Map()
  let cookieJar = {}
  let randomCall = 0
  const document = {
    get cookie() { return Object.entries(cookieJar).map(([k, v]) => `${k}=${v}`).join('; ') },
    set cookie(value) { const [pair] = String(value).split(';'); const [k, v] = pair.split('='); cookieJar[k] = v || '' },
    createElement: () => ({
      getContext: () => ({ fillRect() {}, fillText() {}, beginPath() {}, arc() {}, stroke() {} }),
      toDataURL: () => 'data:image/png;base64,test-canvas',
    }),
  }
  const identityMod = loadModule('browser-identity', {}, {
    uni: {
      getStorageSync: (k) => storage.get(k) || '',
      setStorageSync: (k, v) => storage.set(k, v),
    },
    document,
    location: { protocol: 'https:' },
    crypto: { getRandomValues: (arr) => { randomCall++; for (let i = 0; i < arr.length; i++) arr[i] = (i + 1 + randomCall * 17) & 255; return arr } },
    navigator: { userAgent: 'UnitTest UA', platform: 'MacIntel', languages: ['zh-CN', 'en'], language: 'zh-CN', hardwareConcurrency: 8, maxTouchPoints: 0 },
    screen: { width: 390, height: 844, availWidth: 390, availHeight: 844, colorDepth: 24 },
    window: { devicePixelRatio: 3 },
  })
  const a = identityMod.getBrowserIdentity()
  assert.match(a.browser_id, /^b_[a-f0-9]{32}$/)
  assert.match(a.browser_hint, /^[a-f0-9]{16}$/)
  // 清掉 localStorage，仍能从 Cookie 找回同一个 browser_id
  storage.clear()
  const b = identityMod.getBrowserIdentity()
  assert.equal(b.browser_id, a.browser_id)
  // 再清掉 Cookie（=全部站点数据），会生成新的随机 ID，但指纹摘要仍相同
  cookieJar = {}
  storage.clear()
  const c = identityMod.getBrowserIdentity()
  assert.notEqual(c.browser_id, a.browser_id)
  assert.equal(c.browser_hint, a.browser_hint)
})

test('production API configuration rejects local, insecure and placeholder origins', () => {
  const { validateProductionApiBase } = loadModule('production-config', {}, { URL })
  assert.doesNotThrow(() => validateProductionApiBase('https://api.yanlianai.cn/api/v1'))
  for (const value of [
    '', 'http://api.yanlianai.cn/api/v1', 'https://127.0.0.1/api/v1',
    'https://192.168.1.20/api/v1', 'https://api.your-domain.com/api/v1',
    'https://api.example.com/api/v1', 'https://api.yanlianai.cn/v1',
  ]) {
    assert.throws(() => validateProductionApiBase(value), /Production build blocked/)
  }
})
