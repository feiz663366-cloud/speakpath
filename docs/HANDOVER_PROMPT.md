# Speakpath 言练 · 新对话开场指令词

> ⚠️ **已过期（2026-12-15 标注）**：下面的指令词指向 2026-12-02 的 HANDOVER.md，其中的「这一轮要做的 A 档」早已做完，
> 「不做网页版」的结论也已作废。**请改用 `docs/HANDOVER_2026-12-15.md` 文末的「开场指令」。**

> 用法：**新对话的工作目录必须是 `D:\WorkBuddy\工作\言练AI`**（不是上一级 `D:\WorkBuddy\工作`，否则下面的相对路径读不到）。然后把 `---` 以下的全部内容复制，贴进新对话窗口。它自带上下文，新会话不需要读历史。

---

接手 `D:\WorkBuddy\工作\言练AI`（Speakpath 言练，雅思口语工具，uni-app + FastAPI）。

**先完整读 `D:\WorkBuddy\工作\言练AI\docs\HANDOVER.md`**（交接文档，含当前 commit、硬约束、审计结论、全部踩坑清单），读完再动手。**直接改代码并验证，不要只给方案。** 上一轮多次出现「只输出方案不动手」和「凭记忆复述行号」，这两件事都不要做。

## 当前状态（一句话）

雅思口语主体功能能跑通（模考 / Part 快练 / 报告 / 激活码 / 听力 / 网页登录），问题是**不像雅思**：报告不给可学的东西、题目天天重复、题库有语法错误、额度拦在练完之后。

工作区干净，对应 commit `c6253ee`。后端 45 条测试全过，H5 与微信小程序两端构建均通过。

## 这一轮要做的（A 档，5 条，按顺序）

1. **报告补渲染 `highlights` / `improvements` / `sample_answer` / `evidence`**（`frontend/src/pages/report/report.vue`）。这四个字段前端已经拿到了但 `grep -c` 结果是 0 —— 完全没有渲染。旧页 `frontend/src/pages/practice-report/practice-report.vue:189/198/228` 是渲染的，可以照抄结构，**这是回退不是新功能**。
   两道闸必须加：按 mode 定长（Part 1 短、Part 2 长）；`count_english_words()` 与 `has_cjk()` 校验，不合规就整块不渲染，不要渲染半截。
2. **`next_task` 契约扩宽**。后端 `backend/app/services/ielts_service.py:596-598` 现在只回 `{"text": ...}`，前端 `report.vue:245` 只能硬编码跳 `drill_p2`。改成 `{"text", "mode", "script_id"}`，「就练这个」按它跳。
3. **报告顶部补 `topic` 一行**（这次练的是哪道题）。现在报告看不出练了什么。
4. **修 `backend/data/ielts_topics.json:394`** 的 `"Is traditional newspapers likely to disappear?"`（主谓不一致），并**通读 24 张 cue card** 查同类错误。考官英语必须比考生好。
5. **额度前置拦截**。`exam.vue` 现在没有预检，用户说完 9 分钟点提交才撞 403（后端闸在 `backend/app/api/ielts_routes.py:361-365`）。`GET /api/v1/ielts/quota`（同文件 :528）已经有了，返回 `mock_left` / `drill_left`，进考试页先查一次。
   **用户已拍板**：mock 额度维持终身 1 次，但改成**进入前拦住**，加第三态文案「诊断需激活」，用完点 mock 直接落激活页。

## 硬约束（违反要返工）

1. **发音维度恒 unavailable**，绝不让 AI 凭文本猜发音分。总分是三维估算，必须标 `ESTIMATED BAND · 3 项平均 · 不含发音`。
2. **考试中不显示实时转写字幕**；**倒计时永不变色、不变字重、不闪烁、不改位置**。
3. **两条产品线两套量纲不许混**：`/practice` 五维百分制（已下架，代码保留），`/ielts` band 制。任何页面显示分数必须带单位。统计不得跨线求平均。
4. **英文口语必须走 `/ielts/asr/*`**，走 `/practice/asr/*` 会产出同音汉字，且本地完全测不出来。
5. **总分只由纯函数 `derive_overall` 算**，模型无权指定；模型不合规重试一次，仍不合规抛错，**绝不降级伪造**。
6. **CSS 变量只有** `$sp-1..11` / `$fs-display|h1|h2|h3|body|body-sm|caption|label` / `$r-0..3|$r-full` / `$fw-*` / `$ink-*` / `$paper-*` / `$accent-500`。`$space-*` / `$font-xs` / `$radius-*` **不存在**，写了编译直接炸。动手前先读 `frontend/src/styles/tokens.scss`。
7. **`docs/DESIGN_SYSTEM.md` 已冻结**（v1.8.0 @ `e4aff54`），只记录已落地的变更，不再作为待施工规格书。

## 验证要求

```bash
cd backend && ./.venv/Scripts/python.exe -m pytest tests/ -q     # 45 passed 是基线
cd frontend && npm run build:h5
cd frontend && npm run build:mp-weixin                            # 这次也要跑，别只跑一端
```

- **`rm -rf dist/build/h5` 必须前台单独跑一次**。后台任务里 `rm` 会被沙箱静默拦掉，然后构建撞 `SAFE_DELETE_BULK_CONFIRM_REQUIRED`，看起来像编译失败。
- 每条验收贴**命令的实际输出**，不要写「已通过」。
- **行号必须当场 `grep -n` 取，并带 commit hash**（`report.vue:245 @ c6253ee`）。
- **不要用计数型判据**（「grep 应为 2 处」），用**具名清单**或**归类判据**。
- 真机验收要用 Playwright（`_verify/*.mjs` 已有 4 个脚本可抄）。四个必备动作：`playwright-core` 走 `createRequire('C:/Users/胡嘉程/.workbuddy/binaries/node/workspace/anchor.js')`、`executablePath: 'C:/Program Files/Google/Chrome/Application/chrome.exe'`、Chrome 加 `--no-proxy-server`、curl 加 `--noproxy '*'`。H5 首屏有 token 守卫，测试要用 `page.addInitScript` 往 `localStorage['yanlianAccessToken']` 塞令牌（后端 `issue_token(user_id, openid)` 自签）。

## 交付要求

- **提交前 `git status` 必须为空**，不要留半成品在工作区。
- 全部改完再统一 commit，message 写清改了什么、为什么。
- 上线前的清单与备案进度看 `docs/发布路线图.md`，**不要重复问用户已拍板的事**（`docs/HANDOVER.md` §6 列了 5 条）。
