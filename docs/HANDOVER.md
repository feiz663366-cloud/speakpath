# 言练 AI · 项目交接文档

> 生成时间：2026-11-24 15:50（GMT+8）
> 当前分支状态：`docs/` 与 `backend/` 全部已提交；`frontend/` 朗读页**未提交**
> 一句话交接：**朗读打分模块的后端与规格已完整落地并验证通过；前端页面写了七成、被打回过一轮未修完、且未提交。**

---

## 1. 项目概况

**言练 AI** 是一套 H5 + 微信小程序的口才训练产品（uni-app Vue3 CLI + Vite 5.2.8 / FastAPI + SQLite）。工作目录：`D:\WorkBuddy\工作\言练AI`。

产品当前有两条主线：

| 主线 | 形态 | 状态 |
|---|---|---|
| **雅思口语训练**（当前主卖点） | H5 + 小程序，单 Part 快练 / 全真模考 | 视觉与交互规格已冻结，训练页已落地 |
| **中文口才训练**（中文朗读 / 自由表达） | 同上 | 既有功能，`/practice` 链路 |
| **朗读打分模块**（本次新增） | 同上，中英双语 | **后端完成，前端未完成** |

产品定位的变化已在 `docs/IA_AND_FLOWS.md` 与 `docs/DESIGN_SYSTEM.md` 中固化：首页不再做 tabBar，唯一中枢 ≤3 跳，默认入口是单 Part 快练（4 分钟出报告），距考试 ≤7 天自动切全真模考。视觉走「纸面成绩单」：纸面 `#F5F3EE` / 墨 `#1A1815` / 唯一强调色朱砂 `#9E2B25`（面积 ≤2%）。

---

## 2. 已完成的工作

### 2.1 后端：朗读打分模块（**完整，已验证**）

新增 4 个文件，共 12 个 HTTP 接口。

| 文件 | 行数 | 职责 |
|---|---|---|
| `backend/app/services/asr_en_service.py` | 223 | 英文流式识别（Vosk 本地离线）。**关键**：`SetWords(True)` 取词级时间戳——没有时间戳就算不出停顿与语速 |
| `backend/app/services/reading_service.py` | 599 | AI 生成朗读文章 + 原文/识别对齐 + 四维算分 + AI 点评 |
| `backend/app/services/reading_store.py` | 268 | `reading_records` 独立表（不复用 `practice_records`） |
| `backend/app/api/reading_routes.py` | 426 | 12 个路由 |

**接口清单**（前缀 `/api/v1/reading`）：

| 方法 | 路径 | 作用 |
|---|---|---|
| GET | `/options` | 参数枚举 + 两种语言的模型状态 |
| POST | `/generate` | 生成文章，返回 `passage_id` |
| POST | `/session` | 创建识别会话（必传 `language`） |
| POST | `/session/{id}/chunk` | 送一片 PCM（只回进度，不回文本） |
| POST | `/session/{id}/finish` | 收尾（可跳过，`/evaluate` 会自动收尾） |
| POST | `/transcribe` | 整段识别（小程序 / 降级路径） |
| POST | `/evaluate` | 评分 + 点评 + 落记录，一次调用拿到全部结果 |
| GET | `/records` / `/records/{id}` | 记录列表 / 详情 |
| GET | `/stats` | 成长统计 |
| GET | `/audio/{filename}` | 录音回放（支持 `?token=`） |
| GET | `/asr/status` | 模型状态 |

**实现方式上的几个关键决定**（改动前请先读 `docs/READING_MODULE.md`）：

1. **准确度与完整度拆开算**。准确度 = 读对的 ÷ 读出来的（精确率）；完整度 = 1 − 漏读 ÷ 原文。**读错只扣准确度、不扣完整度**——用户"读了"那个字，只是读错了，不算没读完。三个维度因此对应三种改法：读准 / 读完 / 稳节奏。
2. **准确度做了校准**。中文原始精确率 ≥0.93 记满分、英文 ≥0.90，用于吸收 Vosk small 模型的引擎基线误差。代价是报告里必须**同时显示原始计数**（"识别出 183 个字，其中 183 个与原文一致"），否则用户看不懂为什么"错了 5 个字还是 100 分"。
3. **发音维度恒为 `null`**。本项目没有音素级评测能力，不用 ASR 置信度冒充发音分（换支麦克风就掉一档的数字不可解释）。报告用 `CriterionAbsent` 组件呈现三项客观测量（语速 / 长停顿 / 有效发声）。
4. **无词级时间戳时不猜**。`speech_stats()` 明确返回 `available: false`，流利度降级为「仅语速」并在 note 里写明。
5. **原文由服务端保管**。生成的文章存服务端缓存并返回 `passage_id`，评分以服务端副本为准——否则把正文改短就能拿满分，记录失去比较意义。
6. **总分权重只写在一处**：`reading_service.py:464`（`accuracy*0.4 + fluency*0.35 + completeness*0.25`），前端不重复计算。等级边界 90 / 78 / 65。

**当前状态**：已提交，16 条后端测试全过，真实 HTTP 链路已验证。

提交记录：`aff685f`（主干）→ `54de6ba`（修复）。

### 2.2 文档

| 文档 | 版本 / 提交 | 内容 |
|---|---|---|
| `docs/READING_MODULE.md` | 292 行 · `380b283` | **本次新增模块的唯一施工依据**：界面四态、生成参数、录音提交、评分算法、报告版式、与现有功能的衔接边界 |
| `docs/DESIGN_SYSTEM.md` | v1.7.3 · 2894 行 · `2a63cc8` | 视觉规范（冻结版）。本次新增 C.21 `ScoreBar` 0–100 分数条、C.22 朗读报告版式 |
| `docs/IA_AND_FLOWS.md` | v1.5 · 789 行 · `695345c` | 信息架构与交互流程（未改动） |

### 2.3 验证证据（这是"做完了"的凭据，不是声明）

| 验证 | 结果 |
|---|---|
| `backend/tests/test_reading_score.py` 10 条纯算法单测 | 全过（全量 16 条） |
| `backend/scripts/probe_reading.py` 真链路探针（真调 AI + 真跑 Vosk） | 中文 125 字文章 + 44 秒真实录音 → 语速 252 字/分、0 次长停顿、准确度 100；英文 84 词文章 → 语速 126 词/分、2 次长停顿、流利度 80 |
| 真起 uvicorn 走 HTTP 全链路 | generate → 30 片 PCM → evaluate 出分 → records → stats → 录音回放 200 |
| 回放鉴权 | 本人 200 audio/wav；他人/不存在 404；路径穿越 404 |

**两处只有 HTTP 冒烟才抓得到的 bug（单测抓不到）**：
1. `asr_cn_service.finish()` 里的 `audio_url` 硬编码 `/practice/audio/`，朗读沿用会 404——回放地址必须由路由层拼。
2. `/practice/audio` 与 `/reading/audio` 各自手抄了一遍 `get_status(...)["activated"]`，**两处都漏了 `DEV_BYPASS_USER_IDS`**，导致本地联调录音回放恒 403、线上却正常。已抽成 `activation_service.is_active_user()` 统一。

---

## 3. 未完成 / 待处理任务

> 两个执行者（fe-engineer、visual-architect）在 2026-11-24 15:47 因 **429 用量频控**中断，**频控将于 2026-11-25 10:48（UTC+8）重置**。重置前不要启动同类长任务。

### P0 · 必须做完才能交付

**3.1 前端朗读页的 5 处规格偏差（未修，未提交）**

文件 `frontend/src/pages/reading/reading.vue`（1372 行，状态机已写完：`params → generating → passage → recording → scoring → report → error`）。功能骨架是对的，但样式走样，**已打回、未修改**：

| # | 现状（行号） | 应为 | 后果 |
|---|---|---|---|
| 1 | 维度块是三行（`dim__head` / `dim__track` / `dim__note`） | 名称 + 轨道 + 数值**同行**（C.21） | 三个分数跟在各自的维名称后面，中文字宽不同 → 数字落在三个不同 x 位置，没有共同右竖轴 |
| 2 | `height: 3rpx`（1204、1210） | `4rpx`（C.21 明确否决 3rpx） | 3rpx 在窄屏折算 2.88px → floor 成 2，比 4rpx 少一整像素，条会发虚 |
| 3 | 手写 `.dim--absent` + `.dim__dash` | 改用 `<criterion-absent>` 组件（**easycom 只认 kebab，必须写 `<criterion-absent>`**） | 造出第二套缺席态写法，与雅思报告并排不像同一个产品 |
| 4 | `color: $accent-500`（1157、1169） | 等级词用墨色：`优秀` = `$ink-900`，其余 = `$ink-600`；**总分数字任何等级都是 `$ink-900`** | "≥90 变红"是被设计系统否决过的方案。纸质成绩单不会把 90 分印成红字 |
| 5 | `color: $accent-500`（1321，重点词） | `$ink-900` + `$fw-semibold`（靠字重不靠颜色） | 朱砂白名单无"强调"这一条 |

改完的验收命令（要求贴**实际输出**，不要写"已通过"）：

```
cd frontend
grep -n "accent" src/pages/reading/reading.vue      # 报告页部分应为 0
grep -n "height: 3rpx" src/pages/reading/reading.vue # 应无输出
grep -n "criterion-absent" src/pages/reading/reading.vue
grep -n "dim__row\|dim__val" src/pages/reading/reading.vue
```

**3.2 跨模块路由不一致（未修）**

`frontend/src/pages/index/index.vue` 的"模考 / 快练"已改成跳 `/pages/exam/exam?mode=…`（正确，兑现了旧 TODO），但 `frontend/src/pages/report/report.vue:224` 与 `:233` 的"再练一次""练这道题"仍跳 `/pages/practice-train/practice-train`（中文口才训练页）。**同一个用户只隔一次点击会从雅思报告掉进另一个模块。**

改法：`redirectTo({ url: '/pages/exam/exam?mode=' + mode })`，并删掉 `report.vue` 里不再使用的 `seedPracticeTask` import（`ielts-api.ts` 里的导出保留）。**要么两处都改，要么把 `index.vue` 改回去**，不要留一半。

**3.3 `reading-api.ts` 三处返回类型与后端不符（未修）**

`frontend/src/services/reading-api.ts`（218 行）：

| 方法 | 现状 | 应为 |
|---|---|---|
| `record(id)` | `ReadingReport` | 记录行结构 `ReadingRecordDetail`（`passage` 是字符串、`report` 是嵌套对象且**没有** `record_id`/`best_before`/`review`） |
| `stats()` | `{ total_count, avg_score, best_score }` | `{ sessions, averages: {...} \| null, recent: [...] }` |
| `finishSession()` | 少 `language`/`words`/`audio_url`/`hint` | 补全，或**直接删掉**（本次页面不用它，`evaluate` 内部会自动 finish） |

判断标准：**这个文件里每个导出都得有人用，没人用的删掉**。错类型的死代码比没有代码更危险——下一个人会照着它写界面然后拿到 `undefined`。

**3.4 双端编译与真机验收（未做）**

- `npm run build:h5` 已跑过（产物 `frontend/dist/build/h5` 有 `index.html`，15:41）
- **`npm run build:mp-weixin` 没跑过**（`dist/build/mp-weixin` 是空目录）
- **没有做过浏览器真机流程**（生成 → 读一段 → 出报告）

### P1 · 会影响后续维护

**3.5 `band-bar.vue` 的代码注释已过期**

`frontend/src/components/band-bar/band-bar.vue:173-175` 仍写着"不要改成 -50%：……检查手段比这行代码更值得保住"。而 v1.7.3 的具名豁免清单已把审计去计数化，**`-1.5rpx` 与 `-50%` 两种写法都合法**。改为：

```scss
/* 居中补偿。−1.5rpx（游标宽 3rpx 的一半）与 −50% 等价，两种写法都合法；
   具名豁免清单见 docs/DESIGN_SYSTEM.md v1.7.3 C.0 ⑤ @ 2a63cc8。
   注意位移必须写在 scaleX 左侧，否则会被缩放吃掉。 */
```

**理由**：读代码注释的人正站在那行代码前面，不会再去翻文档；过时的代码注释比过时的文档更有害。

### P2 · 后续可排期

- 朗读记录列表 / 详情页（后端接口已就绪，前端未做）
- 录音回放 UI（本次刻意不做，避免加一个没验证过的入口）
- 首页「今日朗读 / 今日口语」并列展示（**只能并列，不得合并、换算、求和**）
- 后端雅思 Band 换算（五维百分制 → 三维 band）
- 其余页面：topics / records / profile / activate / settings

---

## 4. 环境配置

### 4.1 启动

```
项目根目录: D:\WorkBuddy\工作\言练AI
一键启动:   双击 0_一键启动.bat  → 调 _launcher.ps1，日志写 launcher.log
后端:       1_启动后端.bat
前端 H5:    2_启动前端H5.bat
```

> **所有 `.bat` 必须是 CRLF + 纯 ASCII。** LF 换行会让 `if (...)` 括号块解析失败并闪退。

### 4.2 Python

```
虚拟环境:  backend/.venv   （用 backend/.venv/Scripts/python.exe，不要用系统 python）
装依赖:    backend/.venv/Scripts/python.exe -m pip install -r backend/requirements.txt
跑测试:    cd backend && ./.venv/Scripts/python.exe -m pytest tests/ -q
起服务:    cd backend && ./.venv/Scripts/python.exe -m uvicorn app.main:app --port 8000
```

配置在 `backend/.env`（**已存在**）：
- `DEEPSEEK_API_KEY` 已配（35 位，模型 `deepseek-chat`）
- `APP_ENV=development` —— 本地不带令牌时走 `dev-local` 虚拟身份并放行
- `VOSK_CN_MODEL_DIR` / `VOSK_EN_MODEL_DIR` 可覆盖模型路径

### 4.3 Vosk 模型（**路径必须是纯英文**）

```
D:/wb-models/vosk-model-small-cn-0.22      中文（已存在）
D:/wb-models/vosk-model-small-en-us-0.15   英文（已存在）
```

> **Vosk 的 C++ 层不支持非 ASCII 路径。** 项目目录里有中文，所以模型必须放在 `D:/wb-models` 这种纯英文目录下。这条踩过坑，别挪回项目内。

### 4.4 前端

```
cd frontend
npm run build:h5          # H5
npm run build:mp-weixin   # 微信小程序（本次没跑，必须跑）
```

- 技术栈：uni-app（Vue3 `<script setup lang="ts">`）+ Vite 5.2.8，750rpx 基准（375pt）
- 源码目录：`frontend/src/{pages,components,services,styles}`
- tokens / mixins：`src/styles/tokens.scss`（121 个变量）、`src/styles/mixins.scss`

---

## 5. 注意事项（踩过的坑，别再踩）

### 5.1 流程规矩（本项目反复出问题的地方）

1. **「落盘」= 已提交（commit）**。未提交的改动对别人不存在——不可被 grep、不可被引用、不可被 review。发消息说"已改完"不算，`git status` 干净才算。
2. **行号必须当场 grep，并把命令贴进消息，且带 commit hash**。格式：`v1.7.3 @ 2a63cc8 第 N 行`。**不带 hash 的行号只是一个当时为真的数字**——本轮就发生过：grep 出 2542/2623/2690 发给前端，随后文档升版整体挪了 2–6 行，前端无从知道已过期。
3. **不要用计数型判据**（"grep 应为 2 处"、"差异只允许两处"、"8/12 行号"）。计数把"哪些允许"压缩成一个数字，数字一变知识就丢，而且**不会报错**。改用**具名清单**或**归类判据**（"归不进去就是实现走样"）。本轮它已经失效四次。
4. **示意图属于规格的一部分**。图里画错的，正文解释不回来——抄的人一定抄图。
5. **代码注释必须与文档结论一致**。文档已放开的规则，注释若还在写"不要改成 X"，就是缺陷。

### 5.2 产品红线

1. **绝不让 AI 猜发音分**。假分数比没分数更伤人。发音位恒为 `null`，用 `CriterionAbsent` 呈现客观测量。
2. **朗读分不进雅思 Band 体系**。0–100 与 1–9 不合并不换算不求和；首页可以并列，报告不合并。`ScoreBar` 不许出现在雅思报告里，`BandBar` 不许出现在朗读报告里。
3. **AI 点评不许推翻分数**。prompt 里钉死"已有评分不可推翻"，且只允许引用错读清单里出现过的词。点评失败时整块隐藏，不留空标题，但**必须打日志**。
4. **录音中不显示实时字幕**。边读边看识别结果会让人改口追字，破坏节奏。
5. **朱砂面积 ≤2%，白名单只有 5 条**（当前项 / 警示 / 评分刻度上的目标线 / 录音中 / 未达标标记）。"高分""强调""达标"都不在其中。替代方案是**字重 + 墨色浓淡**（`600 字重 + $ink-900`）。
6. **小程序主体是个人，站内不做支付**，只做激活码兑换。小程序内不得出现价格、购买按钮、收款码、跳转外部购买的文案。提审必须附测试激活码写进审核备注。

### 5.3 技术坑

1. **三端差异是主要 bug 来源**：`AudioWorklet`、`window.speechSynthesis`、`new WebSocket` 都是浏览器专有，小程序必须走 `wx.getRecorderManager` / `uni.createInnerAudioContext` / `uni.connectSocket`。平台差异已封在 `src/services/recording-capture.ts`，**这个文件不要改**。
2. **Easycom 只认 kebab**：模板里必须写 `<criterion-absent>`，写 `<CriterionAbsent>` 渲染不出来，`grep` 也搜不到。
3. **发丝线是 `1px` + `transform: scaleY(0.5)`**，不是裸 `1rpx`（Android 3x 屏上 1rpx 会被 round 成 0，线消失）。分数条是"面"不是"线"，用 `4rpx`，不要套 `hairline`。位移补偿必须写在 `scaleX` **左侧**，否则被缩放吃掉。
4. **鉴权缺失类 bug 在本地永远测不出来**：`APP_ENV` 为 development/dev/test 时匿名放行。**必须显式检查新写的请求封装是否带 `Authorization`**。
5. **FastAPI `TestClient` 每个请求一个事件循环**，共享的 `httpx.AsyncClient` 会报 `Event loop is closed`，会**误判 AI 点评失败**。验证 AI 链路必须真起 uvicorn。
6. **小程序 `preserveModules` 导致跨文件 tree-shaking 不生效**。要彻底移除某段代码，必须用 Vite `resolve.alias` 指向 stub 文件，光加 `if (false)` 守卫摇不掉。
7. **验收位置类规则要量距离，不要看注释**。注释记录意图，代码实现结果，背离时代码胜出。
8. **`margin-left: auto` / `flex-end` / `space-between` 不许把"标签"推向容器边缘**；但**数据列**（分值、日期、时长）靠右是正确的，它走全站统一右竖轴。两者外形相似、语义相反。

---

## 6. 资源链接

### 6.1 代码与文档路径

```
D:\WorkBuddy\工作\言练AI\
├── docs\
│   ├── READING_MODULE.md        朗读模块施工依据（本次新增）
│   ├── DESIGN_SYSTEM.md         视觉规范 v1.7.3（冻结版）
│   ├── IA_AND_FLOWS.md          信息架构与交互流程 v1.5
│   └── PRD.md / RELEASE.md / ACTIVATION.md / VOICE_SETUP.md / WECHAT_LOGIN.md
├── backend\
│   ├── .venv\                   Python 虚拟环境
│   ├── .env                     配置（含 DeepSeek key）
│   ├── app\
│   │   ├── api\reading_routes.py
│   │   └── services\
│   │       ├── reading_service.py
│   │       ├── reading_store.py
│   │       └── asr_en_service.py
│   ├── tests\test_reading_score.py
│   └── scripts\probe_reading.py  真链路探针（跑法见文件头注释）
└── frontend\
    └── src\
        ├── pages\reading\reading.vue      ← 未提交，待修
        ├── services\reading-api.ts        ← 未提交，待修
        ├── pages\report\report.vue        ← 路由待改
        └── components\criterion-absent\   发音缺席格（复用，勿改）
```

### 6.2 关键提交

| hash | 内容 |
|---|---|
| `2a63cc8` | DESIGN_SYSTEM v1.7.3：行号凭据机械化 + 骨架表改顺序判据 |
| `380b283` | READING_MODULE：示意块数值列对齐到同一竖轴 |
| `bb6dfa4` | v1.7.2：等级背景带禁令 + 骨架表去计数化 |
| `8422b7a` | READING_MODULE：等级词墨色 + 几何分工口径 |
| `1338ada` | v1.7.1：清除过期实现标记 + 数据列与随行标签 |
| `7f283a9` | READING_MODULE：报告版式修订 |
| `9bdf10f` | v1.7：ScoreBar 数值列移到右端 |
| `54de6ba` | 后端修复：录音地址归路由层、点评失败不静默、中英 status 对齐 |
| `aff685f` | **朗读打分后端主干** |
| `5be8183` | 雅思口语训练页（12 状态机） |

### 6.3 接手建议的推进顺序

1. 先跑一遍 `backend/tests` 与 `scripts/probe_reading.py zh`，确认后端仍然通（**后端是稳定底座，先建立信心**）
2. 修 3.1 的 5 处样式偏差 + 3.3 的 3 处类型，再跑 `npm run build:h5` + `build:mp-weixin`
3. 浏览器真机走一遍：生成文章 → 读一段 → 看报告 → 再读一遍
4. 改 3.2 的 `report.vue` 路由（或回退 `index.vue`），让两条入口一致
5. 改 3.5 的 `band-bar.vue` 注释
6. 全部改完再统一 commit，提交前 `git status` 必须为空

> **频控提醒**：两个执行者因 429 用量频控中断，**2026-11-25 10:48（UTC+8）重置**。重置前不要启动同类长任务，或改用其他模型继续。
