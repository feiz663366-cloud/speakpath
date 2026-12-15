# Speakpath 言练 · 交接文档

> ⚠️ **已过期（2026-12-15 标注）**：本文快照于 2026-12-02，之后又做了会员 SKU 化、题库全量答案+单题页、
> 全站白底、网页版 0 期上线等大量改动，且文中「不做网页版」的结论已经作废。
> **新对话请读 `docs/HANDOVER_2026-12-15.md`**，本文仅作历史细节参考。

> 生成时间：2026-12-02（GMT+8）　｜　基线 commit：`c6253ee`（A 档落地后见 git log 顶部）
> 工作区状态：**干净**（`git status` 无输出）。后端 150 条测试（45 基线 + A 档内容 12 + 选题轮换 11 + 激活闸 15 + 词汇 5 + 机经导入 10 + 答题骨架 38 + 同义替换 14）；H5 与微信小程序两端构建均通过。
>
> ⚠️ **状态是会过期的，命令不会。动手前先跑这两条，以它们的输出为准：**
> ```bash
> git status --short          # 有没有在飞的改动
> git log --oneline -5        # 现在到底在哪个 commit
> ```
> 本文的 §0 与 §2 是 2026-12-02 21:00 的快照。如果 `git log` 已经跑在新 commit 上，
> 那说明有人（可能是并行 agent）已经动过代码了，先读 `git log` 再决定要不要重做。
>
> **这份文档写给「一个新的对话窗口」用。** 它自带全部上下文，新会话不需要读历史记录。
> 配合 `docs/HANDOVER_PROMPT.md`（可直接复制的开场指令词）一起用。
> 旧的朗读模块交接文档已归档到 `docs/archive/HANDOVER-2026-11-24-朗读模块.md`，**不要再照着它施工**——它描述的「朗读打分模块未完成前端」是上上个阶段的状态。

---

## 0. 一句话交接

**雅思口语工具的主体功能已经能跑通（模考 / Part 快练 / 报告 / 激活码 / 听力 / 网页登录）。A 档五条已落地；**已经没有任何免费试用**——未激活只能看首页，所有功能入口先弹「需要激活」（§0.1）。剩下的是 B 档：题目天天重复（选题种子只有日期）、引文不可定位、Part 2 没有范文、英文段落错用中文字体。**

### 0.0 A 档五条已完成 —— 不要再重做

| # | 做了什么 | 验收凭据 |
|---|---|---|
| A1 | 报告补渲染 `highlights` / `improvements` / `sample_answer` / `evidence`；示范答案两道闸（`has_cjk` 语言闸 + 按 mode 定长闸），不合规整块不渲染 | `report.vue` 的 `highlights` / `improvements` / `sampleAnswer` + `band-bar.evidence`；Playwright 8 项断言 |
| A2 | `next_task` 契约扩成 `{text, mode, script_id}`；`/ielts/scripts` 按 mode 段位解析 `script_id`（Part 1/3 的 id 不再 404） | `ielts_service.next_task_payload()`、`ielts_routes._find_script()`；实测「就练这个」跳 mode=drill_p1 + script=p1-places-home |
| A3 | 报告顶部补 `THIS TASK` 一行；评分上送前按模式取题面（Part 1/3 曾退化成 slug） | `report.vue` `.task`、`exam-scripts.ts` 的 `ExamScript.topic` |
| A4 | `ielts_topics.json` 修 `Is traditional newspapers` → `Are ...`；24 张 cue card 通读，另修 1 处 `a piece of work or study` 搭配错误 | `tests/test_ielts_content.py::test_topics_agreement_regression` |
| A5 | 进考场前查 `/ielts/quota`，未激活进闸门（一屏解释 + 「去激活」→ 激活页 `?from=gate`）；后端 403 保留为兜底。**第二轮已把免费额度归零，闸门文案统一为「需要激活」**（见 §0.1） | `exam.vue` `checkAccess()` + `phase='quota'` |

**A 档顺带修掉的两个仓库缺陷（容易再犯）**

1. `.gitignore` 原本 `backend/data/` 整目录忽略 —— **题库文件从未入过版本管理**，clone 下来 `/ielts/topics` 直接 503。已改为 `backend/data/*` + `!backend/data/ielts_topics.json`（记录库与录音仍忽略）。
2. 评分 prompt 里 `sample_answer` 对所有模式都写「120 词左右」，Part 1 会拿到一段两分钟的独白。已改为按 mode 给长度（`_SAMPLE_HINT`），与 `SAMPLE_WORDS` 闸门区间必须相容。

### 0.1 取消免费试用（2026-12-02 第二轮，已落地）

规则：**不存在任何免费赠送或免费试用**。未激活只能看首页展示内容；任何功能入口
（首页四张卡、底部导航「记录」、我的页「训练记录 / 题库」、报告页，以及所有 deep link）
都先弹「需要激活」，引导去输激活码。

| 层 | 做法 |
|---|---|
| 后端（权威） | `/ielts` 的训练类接口（topics / scripts / asr / evaluate / records / audio）、`/english/*`、`/speech/*`、`/practice/analyze` 全部挂 `require_active_user`，未激活 403 NEED_ACTIVATION。仍可用的只有三个「判断用」接口：`/ielts/status`、`/ielts/quota`、`/ielts/prefs` |
| 额度 | `FREE_MOCK_TOTAL = FREE_DRILL_TOTAL = 0`；`quota()` 对未激活返回 total/left 全 0，`unlimited` 只对已激活为 true |
| 前端 | `services/activation-guard.ts` 是唯一判断口：`promptActivation()`（入口点击）/ `guardEntry()`（页面 onLoad，管 deep link）。激活成功、登录成功都会清缓存 |
| 文案 | 站内**不出现「购买 / 价格 / 收款码」**（个人主体审核红线，见 §6.5），统一说「激活后解锁全部训练」「去激活」 |

**验收**：`_verify/e2e_activation_gate.mjs`（14 项断言）——未激活首页四卡仍在但点了不跳转、
弹「需要激活」；deep link 进考试页被闸门拦住且没有「开始」；进报告页被拦并退回首页；
已激活账号同样点卡片能正常进开考页。接口侧见 `tests/test_activation_gate.py`（14 条）。

**A 档没做的事（有意留白）**：首页没有 mock 入口（4 张卡是 talk/qa/chat/listen，`mode=mock` 只能经深链进入）。加第 5 张卡会打断 `e2e_home_modes.mjs` 的 4 卡断言，且属于产品决策，留给 B 档或单独一拍。

### 0.2 B1 / B2 落地（2026-12-02 第三轮）

**产品前提**：用户 2026-12-02 明确「**不做网页版**」。H5 从此**不是交付目标**，
只是 Playwright 自动化的运行载体；验收只以微信小程序构建为准（`npm run build:mp-weixin`）。
`/pages/login` 与网页版相关的代码先保留不动，要不要删另议。

| 项 | 做法 | 位置 |
|---|---|---|
| B1 选题轮换 | 种子仍按「用户 + 日期 + 模式 + 族」给**当天起点**，再用 `count_today()`（今天已落库的评分次数）当**步长**往后走格子：第 1 次是当天起点（刷新不换题），第 2 次是下一张，走满一圈才回到起点。模考的 Part 1 / Part 3 以前写死 `[0]`，现在同规则轮换 | `ielts_routes.py` `_pick_card` / `_rotate`；`ielts_service.py` `count_today` |
| B2 引文定位 | 报告新增 `TRANSCRIPT` 分节（默认收起，带词数）：把转写按句切开展示；点三维评分里的任何一句引文 → 自动展开 + 高亮那一句 + 滚到视口（顶部留 120px，不让它贴着屏幕边） | `report.vue` `locateQuote` / `scrollToSentence`；`band-bar.vue` 抛出 `locate` 事件 |

**注意**：`scrollToSentence` 不能用 `pageScrollTo({ selector, offsetTop })`——H5 上 `offsetTop` 被忽略，
高亮句会贴在 `top≈0`（实测 -0.19px）。要自己量 `boundingClientRect + scrollOffset` 算数值。

**验收**：`tests/test_ielts_rotation.py`（11 条：同轮稳定 / 相邻不撞 / 一圈回到起点 / 模考 P1·P3 轮换）；
`_verify/e2e_report_locate.mjs`（9 项：默认收起、引文可点、恰好高亮一句、高亮句就是引文出处、
滚动到位 top=120px、可再次收起）；接口侧另用真实记录实测连取 4 次得到 4 张不同的卡。

### 0.3 教研资料导入（2026-12-03，commit `2d78f62`）

用户提供百度网盘资料（听力/阅读/作文/口语四个文件夹，125 个文件）。
**匿名取不到**：`/api/sharedownload` 要 jsToken（返回 errno 113），`/api/filemetas` 给的 dlink
带签名，`fetch` / `curl` / 浏览器直接导航一律 `403 sign error (31362)`；
只有「在页面里勾选 → 点下载」这条路有效，且**多选会被百度塞给客户端**，必须一次一个。
原始 PDF 落在 `资料/`（**已 gitignore**：第三方版权 + 45MB），入库的只有派生数据。

从《2026Q1 口语机经库（答案版）》导入（脚本：`_verify/parse_kaojing2.py` → `_verify/build_bank.py`）：

| 段 | 导入量 | 说明 |
|---|---|---|
| Part 1 | 35 话题 / 176 问 → **49 组** | 按每 4 题切组，`p1-q1-*` |
| Part 2 | **58 张卡**（四条提示齐全）+ **58 篇教研范文**（均值 283 词，150–520） | `p2-q1-*`，范文只走报告 |
| Part 3 | 239 个追问 → **80 组** | 每 3 问一组，`p3-q1-*` |

题库总量：**16 / 24 / 16 → 65 / 82 / 96**。这是「题目天天重复」的正解——轮换只是推迟重复，
题量才决定能练多久。

| 文件 | 作用 |
|---|---|
| `backend/data/ielts_topics_2026q1.json` | 季更题库，与人工维护的 `ielts_topics.json` **分文件**存；`load_topics()` 按 `family.key` 合并，同 id 人工集优先 |
| `ielts_routes.py` `evaluate` | `script_id` 命中机经卡时带出 `reference_answer`；题面接口一律不带 `sample_answer` |
| `report.vue` `REFERENCE` 分节 | 教研范文与 AI 现写的 `SAMPLE` 并存：前者是标准答案，后者是这次的改法；左侧细线区分 |

**踩到的坑**：`script_id` 的 `max_length=40` 会把机经题号（Describe 句子转 slug，最长 48）
全部挡成 422；已放宽到 64，改题号格式时记得同步。

### 0.4 场景词汇栏目（2026-12-03，承接 §0.3）

把《雅思听力场景词汇》做成了产品里的「场景词汇」页：2 个场景 / 41 个小节 / **856 条**。

| 层 | 做法 |
|---|---|
| 数据 | `backend/data/ielts_vocab.json`（67KB，`_verify/build_vocab.py` 生成） |
| 接口 | `GET /ielts/vocab`（需激活）；一次全给，前端本地搜，不打分页 |
| 页面 | `pages/vocab/vocab`：搜索（中英都行，跨场景）+ 场景切换 + 分组词表 |
| 入口 | 我的 → 场景词汇（过 `promptActivation`，与题库同规则） |

**这份 PDF 必须按版面还原，不能按文字顺序抓**：册子是双栏，且每个大场景里又纵向切
2–3 个小节，纯文本顺序会把「房东/租客」归到「费用」下面。`build_vocab.py` 用
PyMuPDF 的 span 坐标做三件事：字号 ≥13 的是标题（19=场景、14=小节）；同一行
（y 差 <3）的英文 span 配右侧最近的中文 span；标题以下的词条按纵向分区归属。
`tests/test_ielts_vocab.py` 锁了三个锚点（landlord→people、deposit→fees、
theme park→tourist-attraction），换解析方式必须先过这三条。

**验收**：pytest 98 passed（当轮基线）；`_verify/e2e_vocab.mjs` 11 项（总数 / 首组是「人物」/
行数 / 中英齐全 / 场景切换 / 搜 rent 命中 4 条 / 中文搜「押金」/ 未激活看不到词条且有提示）。

**未接入的资料**（看过、判断不该硬塞）：听力/阅读/写作讲义与词汇、阅读错题表、写作机经
——程序里没有对应的练习栏目，硬塞只能塞成「资料下载区」，那不是产品。
剑 10–20 同义替换词已接入（见 §0.5）。官方《口语评分标准》PDF 与代码里
`BAND_DESCRIPTORS`（overall band 的 9 档措辞）一致，无需改。

### 0.5 答题骨架 + 同义替换（2026-12-03，B4 落地）

报告补上「这类问题怎么答」，并把真题同义替换接进「词汇」这一格。

| 项 | 做法 |
|---|---|
| 骨架库 | `app/services/answer_frames.py`：Part 1 六类（频率/经历/变化/观点/喜好/描述）、Part 3 四类（比较/预测/评价对策/观点理由）。每类三步：中文讲做什么 + 英文可套用句式（`___` 空位）+ 一个 47–70 词范例 + 一句常见错法 |
| 选类 | 关键词规则（`classify()`），**不调模型**：同一类问题每次给同样的结构才学得到模式；模型分类错了还会编出不存在的类型。用「这组题的第一题」定类型（第一题决定整组答题姿态） |
| 报告字段 | `answer_frame`，只对 `drill_p1` / `drill_p3` 有；模考与 Part 2 为 `null`（一场模考里 P1/P3 类型混杂，给一个等于暗示全场都用这个结构） |
| 同义替换 | `backend/data/ielts_synonyms.json`（2152 对，`_verify/build_synonyms.py` 解析）+ `app/services/synonyms.py`。报告字段 `vocab_hints`：考生用过、且真题里出现过更具体说法的词，最多 4 组 |
| 方向 | 只认「基础内容词 → 非基础词」。表里两列是「题目词汇 / 原文词汇」，谁更地道不固定，双向都用会给出反向建议。另有人工黑名单（use→cultivate、move→travel 等）与词性护栏（动词不给名词化、名词不给形容词） |

**解析这两份 PDF 的坑**：五列表格 + 纵向合并单元格。`find_tables()` 会丢翻译
（合并组从第二行起整格为空，「improve/refurbish」那两行的中文直接没了）；
按文本行读则完全错位。最后按 span 坐标：固定列区间（`0-80 / 80-105 / 105-245 /
245-395 / 395+`）+ 以「题号」为行锚点、每个 span 归给纵向最近的一行（±25pt）。
中文列还要按 8pt 分桶再按 x 排，否则逗号会被甩到句尾（`改善翻新整修,,`）。

**验收**：pytest 150 passed；`_verify/e2e_frame_vocab.mjs` 19 项（骨架分节/类型标注/题目行/
三步齐全/中文说明/英文句式含空位/范例与后端一致/词数标注/常见错法；同义替换条数/用词对得上/
替换说法/英文列无汉字/来源说明；Part 2 无骨架、字段为空整块不渲染、脏数据整块不渲染）。


---

## 1. 项目定位与技术栈

**Speakpath 言练**：雅思口语备考工具，H5 + 微信小程序双端。目标用户是 2–8 周内要考试、有明确出分诉求的考生。核心卖点是 Part 1/2/3 全真模拟 + 四维评分 + 逐句批改。

| 层 | 技术 |
|---|---|
| 前端 | uni-app（Vue3 CLI，`<script setup lang="ts">`）+ Vite 5.2.8 |
| 后端 | FastAPI + SQLite + SQLAlchemy |
| 模型 | DeepSeek（评分/点评）+ Edge TTS（考官语音）+ Vosk（本地离线 ASR） |

工作目录：`D:\WorkBuddy\工作\言练AI`

### 常用命令

```bash
# 后端测试（改任何后端代码前后都跑一遍，1.5 秒）
cd backend && ./.venv/Scripts/python.exe -m pytest tests/ -q     # 150 passed

# 两端构建
cd frontend && npm run build:h5
cd frontend && npm run build:mp-weixin

# 起服务：双击 0_一键启动.bat（薄入口）→ _launcher.ps1（真逻辑，支持 -DryRun）
# 后端 http://127.0.0.1:8000/docs ｜ 前端 http://localhost:5173
```

**构建必读坑**：`rm -rf dist/build/h5` 必须在**前台单独跑一次**。后台任务里 `rm` 会被沙箱静默拦掉，然后 `uni build` 撞上 `SAFE_DELETE_BULK_CONFIRM_REQUIRED` 报错，看起来像构建失败，其实是没删掉。

---

## 2. 当前 git 状态

工作区干净，最近的提交按时间倒序：

```
c6253ee fix(speech): 语速档位收口到播放器，预热不再与播放错配   ← 本 doc 对应
aaafb0e refactor(activate): 字号/字重/颜色一次清完
e4aff54 docs(design): v1.8.0 容器三族裁定 + 文档冻结
17402ce fix(reading): 维度块回到 C.21 单行几何
e0430dd fix(exam): 模考不再承诺它给不了的时长；报告标题不再恒写 PART 2
b597940 feat(frontend): 中文训练整体下架，首页收成四个英语模式
cfe77e4 docs(cost): 补齐发布成本与域名选型的实测口径
d924a05 fix(exam): 快练开考页的说明行按实际 Part 说
33ca5fc fix(voice): 录音「抓不到麦克风」与考官发音「像机器人」的根因修复
1c2e992 fix(exam): 修掉「点雅思口语报评分没有完成 + 退不回首页」的三处硬 bug
2dabb36 feat(web): 网页版账号 —— 激活码 + 口令登录
65fcb55 docs(release): 新增域名与服务器购买路径
```

`c6253ee` 值得单独说，因为它带着三条**不能再犯**的教训：

1. **预热与播放必须同档**。后端 TTS 缓存键是 `(text, level)` 二元组。历史上页面自己拼 level 去预热（传 `'elementary'`），播放却用 `SpeechPlayer` 内部的 level —— 一旦不一致，预热 100% 不命中，**且不报任何错**，只在真机上表现为「第一句特别慢」。现在档位只存在于播放器内部，页面只能调 `player.warm(texts)`。
2. **默认语速本来该是 1.0，不是 0.95**。`levelOfRate(0.95)` 恰好落在 `elementary` 档，等于考官一直在用放慢的语速读题，而它同时也是「示范答案」的音源。放慢练会给人「我听得懂考官」的错觉。**慢是特例，需要慢的地方显式 `setRate`。**
3. **预热不要截断**。mock 队列顺序是 Part 1 四题 → Part 2 cue card → Part 3，`slice(0,4)` 恰好把第 5 个（最长、合成最慢、用户盯着等）漏在外面。

---

## 3. 两条产品线两套量纲（最容易出错的地方）

| 线 | 路由 | 量纲 | 存储表 | 付费闸 |
|---|---|---|---|---|
| `/practice` 中文口才 | `practice-train` / `practice-report` / `growth` | 五维百分制 | `practice_records` | 要激活 |
| `/ielts` 雅思口语 | `exam` / `report` / `topics` / `listening` | **band 1–9** | `ielts_records` | 登录 + 免费 3 次 |

**纪律：任何页面显示分数必须带单位**（`分` vs `BAND`）；统计不得跨线求平均；朗读分（0–100）不进 band 体系，不合并不换算。

### 三条硬约束（违反就是产品事故，不是样式问题）

1. **发音维度恒为 unavailable**。后端没有音素引擎。报告第四格留白（1rpx 虚线 + 三个客观测量：语速 / 长停顿 / 有效发言），总分标 `ESTIMATED BAND · 3 项平均 · 不含发音`，并带 `meta.band_estimated`。**绝不让 AI 凭文本猜发音分——假分数比没分数更伤人。**
2. **考试中不显示实时转写字幕**。一屏出现文字用户就会读稿，语速停顿失真，F&C 测量随之失效。
3. **倒计时永不变色、不变字重、不闪烁、不改位置**，只换三段文案。理由不是审美：强视觉紧迫提示会让用户提前收尾，直接拉低 F&C——而 F&C 是唯一能靠时间戳真实测出来的维度。要升级用声音（TTS「one minute remaining」）。

另外两条工程侧的：

4. **英文口语必须走 `/ielts/asr/*`**（`asr_en_service`）。走 `/practice/asr/*`（中文模型）会产出同音汉字，**且本地测试完全测不出来**（界面正常出字出分）。
5. **`?preview=1` 是品牌风险**，曾等于「可截出 7.5 分假成绩单」的入口。已改 `VITE_ENABLE_PREVIEW` 构建开关 + vite alias 指向 stub。验收方式：产物 grep 示例数据 = 0 处。

### 评分内核的边界

`backend/app/services/ielts_service.py`：客观测量（英文词数 / wpm / 15s 滑窗 / 停顿 / Part 2 分段）全是纯函数；分维 band 由模型给但必须过校验器（1–9 且 0.5 步进、引文须能在转写里找到）；**总分只由纯函数 `derive_overall` 算**（`floor(mean*2+0.5)/2`）。模型不合规重试一次，仍不合规则抛错，**绝不降级伪造**。

---

## 4. 中文下架的双轨机制（以及怎么恢复）

中文训练已整体下架，但**代码一行没删**。恢复是两处开关，不是重写。

### 轨道一：运行时开关

`frontend/src/config/features.ts`

```ts
export const CHINESE_CONTENT_ENABLED = false
```

改成 `true` 即可恢复这些运行时行为：

| 文件 | 受控行为 |
|---|---|
| `pages/index/index.vue` | 首页 4 张英语模式卡（`HOME_MODES`），flag 为 true 时回到原来的菜单 |
| `components/app-bottom-nav/app-bottom-nav.vue` | 中间项 `记录` ↔ `成长`（`goMid` 跳 `practice-history` 或 `growth`） |
| `pages/profile/profile.vue` | 是否调 `practiceApi.stats('all')`、是否显示「成长记录」菜单 |
| `pages/practice-history/practice-history.vue` | 只取 `ieltsApi.records()` 还是也取中文记录 |
| `pages/reading/reading.vue` | 语言分段控件 `zh/en` 是否显示（默认锁 `en`） |

### 轨道二：构建期注册

`pages.json` 是构建期配置，运行时开关管不了它。被移除的三条注册（`growth` / `practice-train` / `practice-report`）原样备份在：

```
frontend/pages.zh.bak.json
```

恢复时把这三段粘回 `src/pages.json` 的 `pages` 数组即可（注意顺序，`practice-history` 之后、`activate` 之前）。

### 首页四模式（下架后的形态）

| key | 文案（卡片上的中文名 + 英文小标题 + 一句介绍） | 跳转 |
|---|---|---|
| `talk` | 对话模式 · REAL CONVERSATION · 与 AI 实时交流，模拟真实口语对话。 | `/pages/english-call/english-call?mode=scene&topic=daily&level=beginner` |
| `qa` | 问答模式 · IELTS Q&A · 模拟雅思考官提问，练习即时回答。 | `/pages/exam/exam?mode=drill_p1` |
| `chat` | 日常聊天模式 · DAILY ENGLISH · 用英语聊生活，在交流中提升表达。 | `/pages/english-chat/english-chat?mode=free&topic=daily&level=beginner` |
| `listen` | 听力模式 · LISTENING TRAINING · 逐句听辨、跟读对比，训练英语听力。 | `/pages/listening/listening` |

**布局（2026-12 起）**：手机竖屏优先，四张卡始终两列；页面尺寸全部用 rpx，按 393pt 稿量。
小程序端的 safe-area、右上角原生胶囊、H5 宽屏的根字号锁定三件事写在 `DESIGN_SYSTEM.md` 附录 E.3，
改首页前先读那一节，否则很容易「桌面看着对、真机上被胶囊盖住 / 底栏压住手势条」。

**为什么要双轨**：只关开关，页面仍能被 deep link 打开；只改 `pages.json`，UI 里仍到处是中文入口。两处都必须动。

---

## 5. 审计结论：为什么「感觉死板、不像雅思」

上一轮做过一次完整体检（视觉 15 条 + 体验 14 条诊断，处方 11 条分 A/B/C 三档）。下面是**精华 + 我逐条复核过、能落到行号的硬证据**。诊断原文只在旧会话里，这里给的是可以直接施工的部分。

### 5.1 六条硬证据（每条都当场 grep 过，行号以 `c6253ee` 为准）

| # | 事实 | 位置 | 状态 |
|---|---|---|---|
| 1 | 报告底部「就练这个 →」**硬编码跳 `drill_p2`**，而后端 `next_task` 只回 `{text}` 字符串，没有 `mode` / `script_id`，前端只能猜 | `report.vue:245` ← `ielts_service.py:596-598` @ `c6253ee` | **已修**（A2） |
| 2 | `totalLabel` 曾对所有非 mock 记录返回 `'PART 2 · ESTIMATE'`，而首页唯一入口是 `drill_p1` → 免费用户第一份报告标题就是错的 | `report.vue:62-65` | **已修**（`e0430dd`，改查表 `PART_OF`） |
| 3 | `sample_answer` / `improvements` / `highlights` / `evidence` 在 `report.vue` **零处渲染**（`grep -c` = 0），但**旧页 `practice-report.vue:189/198/228` 是渲染的** → 这是**回退**不是遗漏 | `report.vue` vs `practice-report.vue` | **已修**（A1，走回旧页结构） |
| 4 | `ielts_topics.json:394` `"Is traditional newspapers likely to disappear?"` 主谓不一致 —— **考官英文本身是错的**，而考生会把它当范文语料 | `backend/data/ielts_topics.json:394` | **已修**（A4，另修 24 张卡通读发现的 1 处搭配错误） |
| 5 | 选题种子只含日期：`random.Random(f"{user['id']}-{_now()[:10]}-{mode}-{family}")` → **同一天练 5 次拿到同样 4 道题** | `ielts_routes.py:171` | **未修** |
| 6 | 模考文案曾承诺「全程约 12 分钟」，实际只有 8 分钟（4×45 + 120 + 3×60 = 480s，含准备 540s = 9 分钟） | `exam.vue` `mockMinutes` | **已修**（`e0430dd`，时长改为按实际队列累加） |

### 5.2 另外两个结构性问题（不需要行号也能感受到）

- **额度完全拦在结束之后**（**已修**，A5）：`exam.vue` 曾没有任何额度预检，后端闸在 `/ielts/evaluate`（`ielts_routes.py:361-365`）。用户认真说完 9 分钟、点了提交，才撞 403。现在进页面先查 `GET /api/v1/ielts/quota`（`ielts_routes.py:528`），mock 用完直接进「诊断需激活」闸门；403 只作兜底。
- **报告只有分数，没有可以学走的东西**（**已修**，A1）：`corrections`（逐句批改）原本是唯一能学的内容，「你哪里说得好」「该怎么改」「示范答案」全是空的。用户读完知道自己 6.0，但不知道下一步做什么——这是「死板感」最大的来源，比任何视觉问题都重。

### 5.3 处方 11 条，分三档

**A 档：不做完，产品就不成立（约 1.5 天）—— 五条已全部落地，见 §0.0**

| # | 动作 | 解决什么问题 | 状态 |
|---|---|---|---|
| A1 | 报告补渲染 `highlights` / `improvements` / `sample_answer` / `evidence` | 报告从「分数单」变成「可学的材料」。这是本阶段最高优先级 | **已完成** |
| A2 | `next_task` 从 `{text}` 扩成 `{text, mode, script_id}`，「就练这个」按它跳 | 消掉硬编码 `drill_p2`，让推荐真的可执行 | **已完成** |
| A3 | 报告顶部补 `topic` 一行（这次考的是哪道题） | 现在的报告看不出练了什么题，无法回看、无法对比 | **已完成** |
| A4 | 修 `ielts_topics.json:394` 的语法错误，并**通读一遍 24 张 cue card** | 考官英语必须比考生好，否则整份材料的可信度崩掉 | **已完成** |
| A5 | 额度前置拦截（考试页进入前查 `/ielts/quota`） | 不再让用户白练 9 分钟；mock 额度维持终身 1 次但**改成进入前拦住**（用户已拍板方案 A：加第三态「诊断需激活」） | **已完成**（mock 用完 → 闸门 → 去激活；后端 403 兜底保留） |

**B 档：决定「像不像雅思」（约 2 天）**

| # | 动作 | 解决什么问题 |
|---|---|---|
| B1 | 选题种子加轮次/时间分量（日期 + 当日第几次），同一天不重复 | 现在同一天练 5 次拿到同样 4 道题，「刷题」这件事不成立 | **已完成**（见 §0.2） |
| B2 | 报告「评分依据」逐维展开 `evidence` 引文，点一下能定位到转写里的那一句 | 让 6.0 变得可解释、可争辩。这是「credibility」对「confidence」的分界 | **已完成**（见 §0.2） |
| B3 | Part 2 二十四张卡各补一篇 ≈200 词高分示范（用户可读、可听、可对照自己的转写） | 没有范文，Part 2 就只是「说满 2 分钟」，学不到结构 | **已完成**（§0.3：机经 58 张卡各带一篇，报告 REFERENCE 分节；「可听」未做） |
| B4 | Part 1 五类 / Part 3 四类各补 1 个骨架 + 1 个填好的范例（24 长 + 18 短） | 快练报告现在是「三句话点评」，学员拿不走 | **已完成**（§0.5：P1 六类 + P3 四类，报告 STRUCTURE 分节；范例按类型通用，不按题定制） |
| B5 | 英文排版通道：`prose` / `quote-block` 两个 mixin 加可选 `$font` 参数，一次性全量替换 | 中文用 `$font-cn`、英文用 `$font-en`，现在英文段落错用中文字体，字形与字重都发虚——「死板感」一半来自这个 |

**C 档：打磨（可排到上线后）**

| # | 动作 | 解决什么问题 |
|---|---|---|
| C1 | 报告底部「再练一次 / 换一题」改成「这次的问题在哪 → 练什么 → 去哪练」三段式 | 现在两个按钮语义接近，用户不知道点哪个 |
| C2 | `profile.vue` 头像区「微信用户」在网页版语境下改成与登录方式一致的文案 | 网页买家看到「微信用户」会困惑 |

---

## 6. 用户已拍板的决定（不要再问一遍）

1. ~~**mock 免费额度维持终身 1 次**，改成进入前拦住。~~ **已作废（2026-12-02 第二轮）**：用户改为「不存在任何免费赠送或试用」，额度归零，所有功能必须激活后使用，见 §0.1。
2. **批次 0 + 批次 1 都做**（批次 0 = 本次交接；批次 1 = A 档）。
3. **中文训练下架，但不删代码**（双轨机制见 §4）。
4. **`docs/DESIGN_SYSTEM.md` 已冻结**（v1.8.0 @ `e4aff54`）。它现在只记录已落地的代码变更，**不再作为待施工的规格书**。新增视觉决策要新开一节，不要重排全文。
5. **发布形态**：小程序主体是个人，**站外售卡、站内只兑换激活码**。小程序内不得出现价格、购买按钮、收款二维码、跳转外部购买、「加客服购买」字样。用「激活码」「激活后解锁全部训练」是安全的。

---

## 7. 待办清单与建议顺序

### 代码侧

| 顺序 | 事项 | 验收方式 |
|---|---|---|
| 1 | ~~**A 档 A1–A5**~~ **已完成**（见 §0.0） | 实测凭据：Part 1 快练报告含 2 条 highlight / 1 条 improvement / 66 词 sample_answer / 每维 2–3 条引文；「就练这个」跳 mode=drill_p1&script=p1-places-home；mock 用完进「诊断需激活」闸门而不是说完才 403 |
| 2 | **B 档 B1–B5** | 演示答案能被朗读且语速正常；报告引文能 grep 到转写原文；英文段落用的是 `$font-en` |
| 3 | **C 档** | 按需 |

**B5 有额外约束**：`prose` / `quote-block` 是 mixin，加参数会波及全站。必须**一次性全量替换并两端构建**，不要留一半——上一轮「要么都改，要么别改，不要留一半」就是这条。

### 上线侧（用户自己做）

- [ ] 买服务器 99 元/年（2 核 2G，**同价续费档**，不是 400+）
- [ ] 注册域名 `speakpath.cn` 33 元/年（`.com` 已占、`yanlian.cn` 已占；`.cloud/.io/.app/.dev/.ai` **一律不要**，备不了案）
- [ ] **重新提交小程序备案**：备案被退回的原因是 12381 短信 24 小时内核验没做。路径：微信后台「小程序备案 →【去完善】→ 重新提交」→ 新短信 24 小时内填进**管局网页**（是填网页，不是回短信），错 5 次订单直接退回
- [ ] 拿到 AppSecret 后填 `backend/.env` 的 `WECHAT_APP_SECRET`

代码侧上线前还差 4 个值（详见 `docs/发布路线图.md` §六）：`APP_ENV=production`、`FRONTEND_ORIGINS=https://你的域名`、`WECHAT_APP_SECRET`、`frontend/.env.production` 的 `VITE_API_BASE_URL`。

### 上线前清理（容易忘）

- 6 张测试激活码（批次 `e2e-mic` / `e2e-mic2` / `webtest`）
- 1 条测试雅思记录
- 提审**必须附带测试激活码**并写进审核备注，否则审核员用不了核心功能，会以「功能不完整」驳回

---

## 8. 验证环境怎么起

```bash
# 1) 后端
cd backend && ./.venv/Scripts/python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000

# 2) H5 dev（5173，必须用 5173 —— FRONTEND_ORIGINS 只放行 5173/5174）
cd frontend && npm run dev:h5
```

### 已有验证脚本（`_verify/*.mjs`，Playwright）

| 脚本 | 覆盖 |
|---|---|
| `e2e_home_modes.mjs` | 首页 4 张模式卡 → 各自落地页，13 项断言 |
| `e2e_entries_after_zh_off.mjs` | 中文下架后无中文入口暴露，7 项断言 |
| `e2e_mic_and_tts.mjs` | 麦克风抓音 + 考官 TTS 链路 |
| `_check_mock_brief.mjs` | 模考开考页的时长与题量自洽（分 Part 合计 = 总时长） |
| `e2e_report_learnable.mjs` | 报告可学材料（题目行 / 亮点 / 改进 / 示范答案 / 引文）+「就练这个」按 next_task 跳 + 激活闸门，18 项断言 |
| `e2e_activation_gate.mjs` | 未激活只能看首页：卡片点击弹提示、deep link 被拦、取消回首页；已激活能正常进，14 项断言 |

**A 档验收的三个配套脚本**（都在 `_verify/`，被 gitignore，重跑要重新生成数据）：
`gen_report_p1.py`（真实评分 → `out/report_p1.json`）、`make_gate_user.py`（造一个 mock 额度用完的账号 → `out/gate_user.json`）、`cleanup_gate_user.py`（删掉那个账号的记录）。

**起 Playwright 的四个必备动作**（少一个就跑不起来）：

1. `playwright-core` 走 `createRequire('C:/Users/胡嘉程/.workbuddy/binaries/node/workspace/anchor.js')` —— 本机没有 downloadable chromium
2. `executablePath: 'C:/Program Files/Google/Chrome/Application/chrome.exe'`
3. Chrome 启动必须加 `--no-proxy-server`（本机系统代理会拦 localhost，表现为 502）
4. curl 测后端必须加 `--noproxy '*'`

### 首屏守卫（H5 端）

`App.vue` 里没有 token 会直接 `reLaunch` 到登录页。测试脚本必须用 `page.addInitScript` 往 `localStorage['yanlianAccessToken']` 塞令牌。

令牌自签：

```python
from app.services.auth_service import issue_token
token = issue_token(user_id, openid)   # secret = 'change-me-in-production'
```

### 已知选择器坑

- uni-app H5 的 `<textarea>` 包在 `<uni-textarea>` 里，`.field__input` 上 `fill()` 报 "not an input"，要选 `.field__input textarea`
- easycom 只认 kebab：写 `<criterion-absent>`，写 `<CriterionAbsent>` 渲染不出来

---

## 9. 踩过的坑清单（按踩的次数排序）

| 坑 | 症状 | 正确做法 |
|---|---|---|
| **`$space-*` / `$font-xs` / `$radius-*` 这些变量在仓库里不存在** | 编译直接炸，报 undefined variable | 真实 token 只有 `$sp-1..11`、`$fs-display/h1/h2/h3/body/body-sm/caption/label`、`$r-0..3/$r-full`、`$fw-*`、`$ink-*`、`$paper-*`、`$accent-500`。动手前先读 `frontend/src/styles/tokens.scss` |
| **后台任务里 `rm` 被静默拦掉** | `uni build` 撞 `SAFE_DELETE_BULK_CONFIRM_REQUIRED`，看着像构建失败 | `rm -rf dist/build/h5` 前台单独跑一次 |
| **静态服务锁住 dist 目录** | 删除时报 `trash operation aborted` | 先停掉静态服务再删 |
| **本机系统代理拦 localhost** | 浏览器 502、curl 超时，但服务确实在跑 | Chrome `--no-proxy-server`；curl `--noproxy '*'` |
| **TTS 缓存键 `(text, level)` 错配** | 预热了但第一句照样慢 2–4 秒，且不报错 | 只能调 `player.warm()`，不要在页面里自己拼 level |
| **`setLevel` 只改远端合成档** | 远端挂掉那一刻语速突变（浏览器兜底读 `utterance.rate`） | 要变语速用 `setRate`，它同时定档与兜底语速 |
| **鉴权缺失类 bug 本地测不出来** | `APP_ENV=development` 时匿名放行 | 新写的请求封装必须显式检查是否带 `Authorization` |
| **`AudioWorklet` / `speechSynthesis` / `WebSocket` 是浏览器专有** | 小程序端静默失效 | 小程序走 `wx.getRecorderManager` / `uni.createInnerAudioContext` / `uni.connectSocket`。三端差异是主要 bug 来源 |
| **Web Audio 节点不接 destination 就不被驱动** | 麦克风「有声音但抓不到」 | AudioWorkletNode 必须接一个 `gain=0` 的 sink |
| **`detectBackend()` 看到 `speechSynthesis` 就选本地** | 考官发音像机器人（Windows SAPI 逐词拼接） | 远端优先 |
| **uni-app H5 的 `setStorageSync` 对对象包了一层 `{"type","data"}`** | Playwright 直接往 `localStorage` 塞裸 JSON，页面读回空值 → 报告页显示空状态，但选元素断言还能命中（自动等待的错觉） | 注入对象型缓存要写成 `JSON.stringify({type:'object', data})`；字符串（令牌）仍是裸值 |
| **`yl-button` 的 `kind="text"` 根元素是 `<text class="yl-btn-text">`** | 用 `.yl-btn` 找「就练这个」永远 0 命中；点内层 `<text>` 会被 `uni-button` 拦掉指针事件 | text 形态用 `.yl-btn-text`，其余形态点 `.yl-btn--primary` 这类根元素 |
| **`backend/data/` 整目录被 gitignore** | 题库 `ielts_topics.json` 从未入库，clone 后 `/ielts/topics` 503；改题库的提交看起来「没有改动」 | 已用 `backend/data/*` + `!backend/data/ielts_topics.json` 修正；以后往 `backend/data/` 放**内容资产**（题库、范文）必须同样加例外 |
| **断言在加载态取样** | 报告页 `loading` 与正文共用一个容器，`.report__inner` 一存在就读 innerText 会拿到空正文 | 等正文元素（如 `.task__text`）出现 + `.loading` detached 再取样 |

---

## 10. 文档地图

| 文档 | 作用 | 状态 |
|---|---|---|
| `docs/HANDOVER.md` | **本文档**，新会话入场必读 | 当前 |
| `docs/HANDOVER_PROMPT.md` | 可直接贴进新对话的开场指令词 | 当前 |
| `docs/DESIGN_SYSTEM.md` | 视觉系统 v1.8.0 | **已冻结**，只记录已落地的变更 |
| `docs/IA_AND_FLOWS.md` | 信息架构 v1.5，14 页 → 10 页 | 施工依据 |
| `docs/发布路线图.md` | 从「代码写完」到「用户能用」的每一步 | 备案进度以它为准 |
| `docs/域名与服务器购买路径.md` | 买什么、多少钱、哪些后缀备不了案 | 当前 |
| `docs/注册与备案清单.md` | 逐步点击路径 | 当前 |
| `docs/RELEASE.md` | 代码侧配置与提审材料 | 当前 |
| `docs/ACTIVATION.md` / `docs/网页版登录与激活码.md` | 激活码与登录链路 | 当前 |
| `docs/READING_MODULE.md` | 朗读模块规格（英文朗读页在用） | 当前 |
| `docs/archive/` | 历史交接文档，**不要照着施工** | 归档 |

### 两条文档纪律（上一轮反复踩）

1. **引用行号必须当场 `grep -n` 取，并带 commit hash**（格式：`report.vue:245 @ c6253ee`）。没有 commit 锚点的行号只是个当时为真的数字，很快会骗人。
2. **不要用计数型判据**（「grep 应为 2 处」「差异只允许两处」）。用**具名清单**或**归类判据**。计数判据在文件一变大就失效，而且无法判断「多出来的那处是对是错」。
