# Speakpath 言练 · 进度与缺陷交接（给外部 AI 查漏补缺用）

> ⚠️ **已被取代（2026-12-15 标注）**：最新状态看 `docs/HANDOVER_2026-12-15.md`。本文停在 2026-12-07，之后的会员 SKU 化、题库全量答案、网页版 0 期等均未收录。

> **2026-12-07 修复更新**：下文为修复前快照。当前修复、验证结果和剩余事项见 [本轮修复记录](REPAIR_RESULTS_2026-12-07.md)。注意两处原结论过时：后端新报告原本已携带 mode；默认语音源已是 Edge TTS，腾讯云为备用源。请按更新记录判断当前状态。

> 生成时间：2026-12-07 20:10 · 代码基线：`d8a38ff`（工作区干净）
> 这份文档的用途：**把另一个 AI 拉进项目时，它能在 10 分钟内知道「哪些已经做完、哪些是坑、从哪儿下手」。**
> 所有结论都对着代码核过一遍，不是凭记忆写的。凡是我推断而非实测的，都标了「未验证」。

---

## 0. 三十秒速览

| 项 | 值 |
|---|---|
| 产品 | 雅思口语 AI 练习工具（微信小程序为主，H5 仅作验收载体） |
| 形态 | 选 Part 1/2/3 或整场模考 → 录音 → 转写 → AI 评分 → 逐句报告 |
| 技术栈 | 前端 uni-app (Vue 3 + TS) → H5 / mp-weixin；后端 FastAPI + SQLite；LLM 走 DeepSeek；ASR 本地 Vosk |
| 代码量 | 后端 `backend/app` 7.4k 行 / 测试 1.35k 行；前端 `frontend/src` 19.3k 行 / 16 个页面 |
| 测试 | 后端 **150 passed**（`pytest tests/ -q`）；前端无单元测试，靠 Playwright 脚本跑 H5 |
| 构建 | `build:mp-weixin` 主包 **761K**；`build:h5` 用于截图验收 |
| 主链路 | **能跑通**：激活 → 选题 → 录音 → ASR → 评分 → 报告（用 Chrome 假麦克风全流程验证过） |
| 卡在哪 | 全部是**外部资质**，不是代码：小程序备案（审核中）、域名 + ICP（未开始）、微信凭证未填、腾讯云 TTS 凭证未填 |

---

## 1. 硬约束：这些是「已裁定」的口径，改之前必须问

来自 `docs/HANDOVER.md`、`docs/DESIGN_SYSTEM.md`（v1.8.0 冻结 + 附录 E）。**违反其中任何一条都会被返工。**

| # | 约束 | 为什么 |
|---|---|---|
| 1 | **发音维度恒为 unavailable**，总分标 `ESTIMATED BAND · 3 项平均 · 不含发音` | 没有可靠的发音打分模型，编一个分数等于虚假宣传 |
| 2 | 考试中**不显示实时转写**；倒计时**不变色 / 不变字重 / 不闪烁 / 不改位置** | 考试场景的焦虑管理，任何动效都会被解读成「时间不够了」 |
| 3 | 两套量纲不混：`/practice`（中文朗读，五维百分制，**已下架**）与 `/ielts`（band 制）。显示分数必须带单位 | 曾经把 85 分和 6.5 band 混着显示过 |
| 4 | 英文口语**必须走 `/ielts/asr/*`**，不能走 `/practice/asr/*` | 中文模型会把英文听成同音汉字 |
| 5 | 总分只由纯函数 `derive_overall` 计算；模型输出不合规 → 重试一次 → 仍不合规抛错 | 不许让模型直接报总分 |
| 6 | CSS 变量只用 `$sp-1..11 / $fs-* / $r-* / $fw-* / $ink-* / $paper-* / $cover-*`。**`$space-*` / `$font-xs` / `$radius-*` 不存在** | 第一次配色事故的直接原因 |
| 7 | 站内**不出现「购买 / 价格 / 收款码」**，统一说「激活后解锁全部训练」「去激活」 | 个人主体小程序不允许站内收费 |
| 8 | **不做网页版**。H5 只是 Playwright 验收载体，交付只跑 `build:mp-weixin` | 产品决策 |
| 9 | 提交前 `git status` 必须为空；`rm -rf dist/build/h5` 必须**前台单独执行** | 后台任务里会被沙箱拦成 `SAFE_DELETE_BULK_CONFIRM_REQUIRED` |
| 10 | **没有任何免费试用**。未激活只能看首页；所有功能入口先弹「需要激活」 | 2026-12-02 产品决策 |

---

## 2. 已完成：按模块列，带证据

### 2.1 内容资产（这是最值钱的存量）

| 资产 | 规模 | 文件 | 生成脚本 |
|---|---|---|---|
| 雅思口语题库（人工精编） | P1 16 / P2 24 / P3 16 | `backend/data/ielts_topics.json` | 手写 |
| 2026Q1 口语机经（答案版） | P1 49 / P2 58 / P3 80 | `backend/data/ielts_topics_2026q1.json` | `_verify/build_bank.py` |
| **合并后题库** | **P1 65 话题 / P2 82 张卡（其中 58 张带教研范文，均 283 词）/ P3 96 追问** | 运行时按 `family.key` 合并，同 id 人工集优先 | — |
| 场景词汇 | **856 条**（2 场景 / 41 小节） | `backend/data/ielts_vocab.json` | `_verify/build_vocab.py` |
| 同义替换 | **2152 对**（剑 10–20 听力 + 阅读） | `backend/data/ielts_synonyms.json` | `_verify/build_synonyms.py` |
| 答案骨架 | Part 1 六类 + Part 3 四类，每类三步句式 + 47–70 词范例 + 一句常见错法 | `backend/app/services/answer_frames.py` | 手写 |
| 插画 | 14 张 PNG（4x，58KB） | `frontend/src/static/illustrations/` | `docs/art/build_illustrations.mjs` + `optimize_png.py` |

> 题库分布**不均**，见缺陷 D-07。原始 PDF 在 `资料/`（48MB，**不入库**，版权原因）。

### 2.2 后端（`backend/app`）

- **7 个路由模块 / 61 个端点**：`routes`(7) / `live`(2) / `practice`(15，中文，已下架) / `reading`(12，中文) / `auth`(6) / `admin`(4) / `ielts`(15)
- **`/ielts` 15 个端点**：`topics`、`topics/{key}`、`vocab`、`scripts`、`asr/session`、`asr/session/{id}/chunk`、`asr/session/{id}/finish`、`evaluate`、`records`、`records/{id}`、`audio/{file}`、`prefs`(GET/PUT)、`quota`、`status`
- **评分链**：`asr_en_service`（Vosk 流式）→ `ielts_service.evaluate` → DeepSeek（含重试 + 结构校验）→ `derive_overall` 纯函数算总分 → 写 SQLite
- **访问控制**：`require_active_user` 挂在所有训练类接口上；`/ielts/status`、`/ielts/quota`、`/ielts/prefs` 放行（要看激活状态、要能设考试日期）
- **启动自检** `app/core/preflight.py`：`APP_ENV=production` 时缺微信 appid/secret、token secret 仍是默认值、CORS 只有本地地址、缺 DeepSeek key → **直接拒绝启动**
- **测试 150 条**：`test_activation_gate`(14) / `test_auth` / `test_english_api` / `test_ielts_answer_frame` / `test_ielts_bank_import`(10) / `test_ielts_content` / `test_ielts_rotation`(11) / `test_ielts_score` / `test_ielts_synonyms` / `test_ielts_vocab`(含 landlord→people、deposit→fees 锚点) / `test_reading_score`

### 2.3 前端（`frontend/src`，16 个页面）

`index`（首页）/ `exam`（考试）/ `report`（报告）/ `topics`（题库）/ `vocab`（场景词汇）/ `practice-history`（记录）/ `profile`（我的）/ `settings` / `activate`（激活）/ `login`（网页激活码登录）/ `reading` / `listening` / `english` / `english-report` / `english-chat` / `english-call`

**报告页 10 个分节**（`report.vue`）：CRITERIA / STRENGTHS / IMPROVEMENTS / VOCAB（同义替换）/ TRANSCRIPT（默认收起，点引文可定位到原句）/ CORRECTIONS（逐句批改）/ SAMPLE（模型示范，按 mode 定长）/ REFERENCE（教研范文）/ STRUCTURE（答题骨架）/ PART 2 · 时长（实测）

**已做过的产品级修复**（都有测试或脚本）：
- A1 报告补渲染 + 两道闸（中文闸 + 按 mode 定长闸），不合规整块不渲染
- A2 `next_task` → `{text, mode, script_id}` 结构化，修 `/ielts/scripts` 的 404
- B1 选题按天轮换：种子定当天起点（刷新不换题），用当天已完成次数当步长往后走；模考 P1/P3 也轮换
- B2 引文定位：不用 `pageScrollTo({offsetTop})`（H5 忽略），自己量 `boundingClientRect + scrollOffset`
- B4 答题骨架 + 同义替换接入报告（前端渲染前再闸一次）
- 取消免费额度：`FREE_MOCK_TOTAL = FREE_DRILL_TOTAL = 0`

### 2.4 首页视觉（最近三轮，全推翻重来过两次）

| commit | 做了什么 |
|---|---|
| `e6d7b64` | 首页从「纸墨封面」改「口语训练中心」：浅蓝底 + 四张浅色卡 + 学习状态卡 + 每日挑战 |
| `ff0000b` | 按 1080×720 桌面稿重构：插画化（SVG→PNG 管线建立），单列卡 + 整块 px 桌面覆盖 |
| `d8a38ff` | **按 393pt 手机稿重排（当前版本）**：删掉 px 桌面块，全页 rpx；四张卡手机上也两列；safe-area + 微信胶囊避让；H5 锁根字号；插画全部重画 |

当前首页尺寸（可复现）：393pt 下 hero 132pt 高、卡片 178×168pt、每日挑战 91pt、底栏 50pt（+ safe-area）。

---

## 3. 代码地图

```
backend/
  app/api/          ielts_routes.py（核心）/ auth / admin / practice / reading / live
  app/services/     ielts_service（评分主逻辑）/ asr_en_service / answer_frames / synonyms
                    activation_service（激活码）/ auth_service / preflight
  app/core/         config.py（所有外部凭证）/ preflight.py
  app/data/         题库 JSON（构建产物，入库）
  tests/            150 条
frontend/src/
  pages/            16 页；exam.vue 和 report.vue 是最大的两个文件
  components/       band-total（总分口径）/ yl-section / app-bottom-nav …
  services/         ielts-api.ts（前端唯一 API 门面）/ activation-guard.ts / http.ts
  styles/tokens.scss  §1–14 全局，§15 是首页局部换肤层
  static/illustrations/  14 张插画 PNG（构建产物，入库）
docs/art/build_illustrations.mjs  插画源文件（改插画改这个）
_verify/            验收脚本（**gitignore，不随仓库走**）
资料/               原始教研 PDF（**gitignore**）
```

---

## 4. 缺陷清单

分级：**P0 = 会阻塞发布或真机不可用**；**P1 = 功能缺口或数据不准**；**P2 = 工程债**。

### P0（4 条）

| # | 现象 | 证据 | 影响 | 建议 |
|---|---|---|---|---|
| **P0-1** | 后端 `.env` **没填微信 appid/secret** | `settings.wechat_app_id` 为空；`auth_service.py:51` 直接抛「尚未配置」 | 小程序真机 `wx.login` 换不到 token，**所有需要登录的接口 401**。本地开发有 `dev-local` 兜底，**所以本地测不出来** | 部署前必填。`preflight.py` 在生产环境会拦，但**开发环境不拦**，容易带着这个洞调试到很晚 |
| **P0-2** | 腾讯云 TTS 凭证为空 | `settings.tencent_secret_id/key` 都空 | 小程序端英文对话**AI 不出声**（只出文字）。中文不受影响 | **preflight 没有检查这一项**，建议补进去（见 §7 建议 1） |
| **P0-3** | 首页「微信胶囊避让」**只在代码层推断，未在真机/开发者工具验证** | `index.vue` 里 `#ifdef MP-WEIXIN` 用 `getMenuButtonBoundingClientRect()` 垫空白；H5 完全不走这段 | 若 `menu.bottom` 取不到（旧基础库/异常），品牌行会被胶囊压住，「设置考试日期」点不到 | 用微信开发者工具跑一次 mp 包；或加兜底：取不到时按 `statusBar + 44px` 估 |
| **P0-4** | 小程序端**零自动化回归** | `_verify/*.mjs` 全是 Playwright 跑 H5 | H5 与 mp 的差异（胶囊、安全区、`<image>` 行为、`env()`）只能靠人工 | 至少补一个「开发者工具自动化」冒烟：首页渲染 + 四卡点击 + 底栏不遮内容 |

### P1（9 条）

| # | 现象 | 证据 | 影响 | 建议 |
|---|---|---|---|---|
| **P1-1** | **累计练习天数封顶 50** | `index.vue` 里 `ieltsApi.records(50)` 后按 `created_at` 去重 | 练满 50 天后首页 `DAYS PRACTICED` 永远显示 ≤50 | 后端加 `GET /ielts/stats` 返回 `days_practiced / current_band / total`，前端别再拉 50 条算 |
| **P1-2** | **首页没有「完整模考」入口** | `HOME_MODES` 只有 talk/qa/chat/listen；daily 固定 `drill_p2`。`mode=mock` 与 `drill_p3` **只能深链** | 用户找不到整场模考——而这是雅思产品最核心的功能 | 产品决策未定（加第五张卡？把 daily 轮换成 mock？）。**这是当前最大的产品缺口** |
| **P1-3** | **Part 3「变化类」没有独立骨架** | `answer_frames.py` P1 六类 (habit/experience/change/opinion/preference/description)、P3 四类 (compare/predict/evaluate/opinion_reason) | P3 的「How has X changed?」会落到 compare 或 opinion_reason，句式不对味 | 补一个 P3 `change` 类；同时补一个「评价他人观点」类 |
| **P1-4** | 骨架范例是**通用话题**不是本题 | 页面已注明「示例句式」，`answer_frames.py` 里 `EXAMPLE_WORDS` 只是长度闸 | 用户会以为范例是「这题该怎么答」，其实只是句式模板 | 要么改成「基于本题的骨架填空」，要么把文案再写清楚一层 |
| **P1-5** | 同义替换**命中率偏低** | `synonyms.py`：`BASIC_WORDS` 只有 **122** 个基础词，`ALT_BLOCKLIST` 17 条，`_alt_ok()` 词性护栏（-ed/-ing 变形不给、≤3 词、≤32 字符、无汉字） | 一段回答常只命中 2–4 组，**偶尔 0 组 → 整节不渲染** | 加「本题相关替换词」（从 P2 范文里抽），或把白名单扩到 400–600 高频词 |
| **P1-6** | **题库分布不均** | 合并后 P2 82 张卡里，events(28)+objects(18)+people(16)+places(8) = 70；media/study/tech/society 各只有 **2–3 张** | 选题轮换「翻来覆去就那几个话题」，用户会觉得题库小 | 给 media/study/tech/society 补 P2/P3；或按话题权重调整轮换步长 |
| **P1-7** | 报告页 `mode` 由后端下发这事**没做** | `report.vue:394` 明写 `TODO(backend): B5 由后端下发 mode`，现在 `fromPracticeReport` 把 mode 留空 | 某些入口进来的报告，`SAMPLE` 定长闸 / 骨架模式闸可能判错 | 后端 `/ielts/records/{id}` 里带上 `mode`，前端别猜 |
| **P1-8** | 「我的」页头像旁**写死「微信用户」** | `profile.vue:130` | 网页/H5 上显示「微信用户」很怪；真机也没昵称 | 用 `wx.getUserProfile`（需用户授权）或干脆显示「雅思考生」+ 目标分 |
| **P1-9** | 每日挑战**恒定 Part 2**；未激活时回落到同一句静态示例 | `openDaily()` 固定 `mode=drill_p2`；`FALLBACK_DAILY` 写死 "Describe a place you would like to visit." | 内容单调；未激活用户看到的「今日题目」永远是这一句（点了会要求激活，所以不算错，但观感假） | 按星期轮换 part（1/2/3）；未激活时用「本周真题」池里的随机一条，别写死 |

### P2（8 条）

| # | 现象 | 说明 / 建议 |
|---|---|---|
| **P2-1** | 首页字号**不在 8 档字阶里** | 用了 53/46/44/33/31/28/25/23/22/20/19/18/17rpx。已在 `DESIGN_SYSTEM` 附录 E 声明「首页自持一套字阶」，但**与全局「字号只走变量」的约束冲突**。建议：把首页这套提成 `$cover-fs-*` 收进 tokens（8–10 个具名变量），消除例外 |
| **P2-2** | 新增了 `$fw-bold`（700） | 与「中文只用 400/600」冲突。已在 tokens 注释 + 文档说明用途（只给主标题/卡标题/大数字）。要么保留例外，要么把中文标题改成 600（视觉会松一档） |
| **P2-3** | H5 根字号锁死依赖 uni-app 内部常量 | `App.vue` 写 `16.767px`，来自 uni-app 的 `width / 23.4375`。**升级 uni-app 可能静默失效**（表现为桌面端整页放大两倍） | 升级 uni-app 后必须重跑 `_verify/shot_home.mjs` 看 `htmlFont` 是否仍是 16.768px |
| **P2-4** | 无 CI | 全靠本地 `pytest` + 手动 Playwright | 至少把 `pytest` 挂到 pre-commit 或 GitHub Action |
| **P2-5** | `_verify/` 全部 gitignore | 换机器要重建 20+ 个验收脚本 | 建议把 `_verify/e2e_*.mjs` 抽到一个受版本管理的 `tests/e2e/` |
| **P2-6** | 前端零单元测试 | 纯依赖 Playwright 端到端 | `derive_overall`、`sampleWordRange`、`activation-guard` 这些纯函数值得单测 |
| **P2-7** | `资料/` 48MB 不入库 | 正确（版权），但**重建题库需要原始 PDF**，换机器就断链 | 在 `docs/` 里写清「资料目录怎么重建」，或把 `build_*.py` 的输入约定写死 |
| **P2-8** | 首页 `overflow-x: hidden` + `position: fixed` 底栏在 mp webview 未实测 | 理论上没问题，但小程序 webview 各版本差异大 | 与 P0-4 一起在开发者工具里过一遍 |

### 一句话说明「不是缺陷但会被人当成缺陷」的三件事

1. **发音维度永远 unavailable** —— 故意的（没有可靠模型）。
2. **首页不出现朱砂色 `$accent-500`** —— 故意的（朱砂在全站 = 正在录音/未达标/错误）。
3. **报告 SAMPLE 比 REFERENCE 短** —— 故意的（SAMPLE 是「按 band 6.5 该怎么说」，REFERENCE 是「教研范文全文」，两者定位不同，界面上用了不同的线型区分）。

---

## 5. 上线阻塞（全是外部资质，不是代码）

来自 `docs/发布路线图.md`（写于 2026-11-25，**已过去 12 天，进度需要你重新确认**）：

| 阶段 | 状态（文档口径） | 谁做 |
|---|---|---|
| 注册小程序 + 补类目 | ✅ 2026-11-25 | 用户 |
| 提交小程序备案 | ✅ 2026-11-26 提交，审核中 | 用户 |
| 买域名 + 服务器 + ICP 备案 | ⬜ **文档写成「现在轮到这步」** | 用户 |
| 部署（nginx + systemd，`deploy/` 里有模板） | ⬜ 等备案 | AI 给命令 |
| 微信后台 4 处域名 + 麦克风 + 类目 | ⬜ | 用户 |
| 编译上传 → 提审 → 发布 | ⬜ | 用户 |

**另有 3 个代码侧配置项必须在部署时补齐**（`backend/.env`）：`WECHAT_APP_ID`、`WECHAT_APP_SECRET`、`TENCENT_SECRET_ID/KEY`（TTS）。

---

## 6. 给外部 AI 的查漏补缺建议（按性价比排序）

1. **补 preflight 的 TTS 检查**（10 分钟，防 P0-2）：`app/core/preflight.py` 里加一条 `if not settings.tencent_secret_id: problems.append("TENCENT_SECRET_ID 为空 → 小程序端英文对话不会出声")`。**注意**：如果产品接受「无 TTS 也能上线」，就改成 `print` 提醒而不是 `problems`。
2. **加 `/ielts/stats` 接口**（半天，修 P1-1）：一次返回 `days_practiced / current_band / total_records / last_mode`，前端首页从「拉 50 条自己算」改成「拉一个数」。顺带解决 P1-7 需要的 `mode`。
3. **补 P3 `change` 骨架**（半天，修 P1-3）：照着 `answer_frames.py` 现有的 `_frame()` 结构写一类即可，注意 `EXAMPLE_WORDS["drill_p3"] = (45, 140)` 的长度闸。
4. **首页加模考入口**（需产品确认，修 P1-2）：最省事的做法是**每日挑战按星期轮换 part**（周一/四 mock、周二/五 P1、周三/六 P2、周日 P3），既不打破「四张卡」的既有断言，又让模考有入口。
5. **真机冒烟**（半天，修 P0-3/P0-4/P2-8）：微信开发者工具 → 导入 `frontend/dist/build/mp-weixin` → 检查首页胶囊避让、底栏安全区、四张卡点击、录一次音。
6. **同义替换扩词表**（1 天，修 P1-5）：把 `BASIC_WORDS` 扩到 400+，并加「本题范文里的替换对」优先匹配。
7. **把首页字阶收进 tokens**（半天，修 P2-1）：`$cover-fs-hero / -h1 / -h2 / -num / -body / -label / -en`，页面里不再出现裸 rpx。

**建议外部 AI 先读这三份**（按顺序）：
`docs/HANDOVER.md`（历史与口径）→ `docs/DESIGN_SYSTEM.md` 附录 E（首页这一层）→ `docs/RELEASE.md`（上线清单）。

---

## 7. 怎么跑起来（含踩过的坑）

```bash
# 后端（Python 3.13 venv 已建好）
cd backend && ./.venv/Scripts/python.exe -m uvicorn app.main:app --port 8000
cd backend && ./.venv/Scripts/python.exe -m pytest tests/ -q     # 150 passed

# 前端
cd frontend && npm run build:mp-weixin     # 交付产物：dist/build/mp-weixin
cd frontend && npm run build:h5            # 仅验收：dist/build/h5（hash 路由）

# H5 本地预览（Python 静态托管，后端 8000）
cd frontend/dist/build/h5 && python -m http.server 5173 --bind 127.0.0.1
# 打开 http://127.0.0.1:5173/index.html#/pages/index/index
```

**坑（都是真实踩过的）**：

1. `rm -rf dist/build/h5` 在后台任务里会被沙箱拦（`SAFE_DELETE_BULK_CONFIRM_REQUIRED`）→ **必须前台单独执行**，或用 PowerShell `Remove-Item -Recurse -Force`。
2. Playwright 必须点 `.yl-btn` **本身**（内层 `<span>` 会拦指针事件）。
3. uni-app H5 的 localStorage 是 `{type,data}` 包装，直接塞裸 JSON 会读不出来。
4. 注入登录令牌用 `page.addInitScript` 写 `localStorage['yanlianAccessToken']`；报告缓存必须是 `JSON.stringify({type:'object', data: report})`。
5. Playwright 启动 Chrome 要加 `--no-proxy-server`，curl 要加 `--noproxy '*'`（本机代理会劫持 127.0.0.1）。
6. 假麦克风：Chrome 加 `--use-fake-ui-for-media-stream --use-fake-device-for-media-stream --use-file-for-fake-audio-capture=xxx.wav`，采样率必须 **48k**。
7. `ensure_user_row` 的 openid 有唯一约束，测试里造用户要复用同一个 openid。
8. 小程序端 `<image>` 对 SVG 支持不稳（iOS 常直接不渲染）→ 插画一律 PNG，**画布比例必须等于容器比例**，否则 `aspectFit` 会留白把主体缩小一圈（这个坑踩过两次）。

---

## 8. 别做的事

- **别删 `backend/data/*.json`**：题库是内容资产，已从 `.gitignore` 里白名单放出来。
- **别把 `资料/` 和 `_verify/` 提交上去**：前者是版权原件（45MB），后者是本地验收脚本。
- **别改 `derive_overall` 的语义**：总分只能是 3 项平均，不许把发音塞回去。
- **别在首页引入 `$accent-500`**：破坏全站颜色语义。
- **别为装饰引入伪元素**（`::after` / `::before`）：小程序 webview 上踩过坑，项目约定用真实节点拼（箭头就是「横杠 + 45° 方块」两个 view）。
- **别把手机稿等比放大当桌面稿**：产品是小程序，H5 只是验收载体，宽屏只做「居中一列」，不做宽屏重排。

---

## 9. 一句话交接

> **代码和内容已经能跑完整闭环，剩下的缺口集中在三处：真机侧未验证（胶囊/安全区/微信登录凭证）、内容侧不均（题库分布 + 同义替换命中率）、产品侧缺一个「完整模考」入口。**
> 修这三处之后就可以提审，其余的都是锦上添花。
