# 朗读打分模块 · 交接指令词

> 用法：把下面整段复制，直接贴进新的对话窗口。它自带上下文，新会话不需要读历史。

---

接手 `D:\WorkBuddy\工作\言练AI` 项目的**朗读打分模块收尾**。请先读完 `D:\WorkBuddy\工作\言练AI\docs\HANDOVER.md`（交接文档，含全部细节与行号），再动手。**直接改代码并验证，不要只给方案**——上一轮因为执行者中途断线，只留了半成品。

## 当前状态（一句话）

**后端已完整落地并验证通过；前端朗读页写了七成、被打回过一轮未修完、且未提交。**

- 后端（`aff685f` + `54de6ba`）：4 个文件 / 12 个接口 / 16 条测试全过 / 真起 uvicorn 走通全链路。**这是稳定底座，改动前先跑一遍 `cd backend && ./.venv/Scripts/python.exe -m pytest tests/ -q` 建立信心。**
- 文档：`docs/READING_MODULE.md`（`380b283`，本次模块的唯一施工依据）+ `docs/DESIGN_SYSTEM.md` v1.7.3（`2a63cc8`，视觉冻结版）。
- 前端（**全部未提交**）：`frontend/src/pages/reading/reading.vue`（1372 行）+ `frontend/src/services/reading-api.ts`（218 行）+ `frontend/src/pages.json` + `frontend/src/pages/index/index.vue`。

## 待办，按顺序做

**P0-1 修朗读页 5 处规格偏差**（`frontend/src/pages/reading/reading.vue`）

1. 维度块现在是三行（`dim__head`/`dim__track`/`dim__note`），应为**名称 + 轨道 + 数值同行**，说明文字下一行。数值列 `width: 72rpx; text-align: right`，三条落在同一条右竖轴。几何照抄 `DESIGN_SYSTEM.md` 附录 C.21。
2. `height: 3rpx`（约 1204、1210 行）改 `4rpx`。C.21 明确否决过 3rpx。
3. 手写的 `.dim--absent` / `.dim__dash` 删掉，改用 `<criterion-absent>` 组件（**easycom 只认 kebab，必须写 `<criterion-absent>`**，写 `<CriterionAbsent>` 渲染不出来）。传参：`:measures` 三项（语速 / 长停顿 / 有效发声，`silence_ratio == null` 时显示「不可用」**不要算成 0**），`:note` 用后端 `dimensions` 里 `key === 'pronunciation'` 那条的 `note` **原文**。组件自带顶部分隔线，外面**不要再包 hairline**。
4. `color: $accent-500`（约 1157、1169 行）改掉：等级词 `优秀` = `$ink-900`、其余 = `$ink-600`；**总分数字任何等级都是 `$ink-900`**，不绑状态。
5. `color: $accent-500`（约 1321 行，重点词）改 `$ink-900` + `$fw-semibold`，靠字重不靠颜色。

**P0-2 修 `reading-api.ts` 三处返回类型不符**：`record(id)` 应返回记录行结构（`passage` 是字符串、嵌套 `report` 里没有 `record_id`/`best_before`/`review`）；`stats()` 应返回 `{ sessions, averages, recent }`（不是 `total_count`/`avg_score`）；`finishSession` 要么补全要么**直接删掉**（本次页面不用它）。判断标准：**每个导出都得有人用，没人用的删掉**。

**P0-3 修跨模块路由不一致**：`frontend/src/pages/report/report.vue:224` 与 `:233` 仍跳 `/pages/practice-train/practice-train`，而首页已改成跳 `/pages/exam/exam?mode=…`。改法：两处都改成 `redirectTo({ url: '/pages/exam/exam?mode=' + mode })`，删掉 `report.vue` 里不再用的 `seedPracticeTask` import。**要么都改，要么把 `index.vue` 改回去，不要留一半。**

**P0-4 编译与真机验收**：`npm run build:h5` + **`npm run build:mp-weixin`（这次没跑过，`dist/build/mp-weixin` 是空的）**，然后浏览器真机走一遍：生成文章 → 读一段 → 看报告 → 再读一遍。

**P1** `frontend/src/components/band-bar/band-bar.vue:173-175` 的注释已过期（还写着"不要改成 -50%"，而 v1.7.3 具名豁免清单下两种写法都合法）。改成"两种都合法，豁免清单见 DESIGN_SYSTEM v1.7.3 C.0 ⑤ @ 2a63cc8"。

## 硬约束（踩过的坑，违反要返工）

1. **发音分恒为 `null`**，绝不让 AI 猜发音分。假分数比没分数更伤人。
2. **朗读分（0–100）不进雅思 Band（1–9）体系**：不合并不换算不求和。`ScoreBar` 不许出现在雅思报告，`BandBar` 不许出现在朗读报告。
3. **朱砂 `$accent-500` 面积 ≤2%，白名单只有 5 条**（当前项/警示/评分刻度上的目标线/录音中/未达标标记）。"高分""强调""达标"都不在其中。替代方案是**字重 + 墨色浓淡**。
4. **`frontend/src/services/recording-capture.ts` 不要改**——三条平台差异（H5 AudioWorklet / 小程序 onFrameRecorded / 整段降级）已封在里面，`practice-train` 与 `exam` 都在用。
5. **录音中不显示实时字幕**。`/reading/session/{id}/chunk` 只回进度不回文本，这是刻意的。
6. **所有细线用 `@include hairline(...)`**（`1px` + `scaleY(0.5)`），禁止手写裸 `1rpx`。分数条是"面"，用 `4rpx`，不要套 hairline。位移补偿必须写在 `scaleX` **左侧**。
7. **禁止用 `margin-left: auto` / `flex-end` / `space-between` 把"标签"推向容器边缘**；但**数据列**（分值/日期/时长）靠右是正确的，走全站右竖轴。两者外形相似、语义相反。
8. **AI 点评不许推翻分数**；点评失败时整块隐藏不留空标题，但后端必须打日志。
9. **验收位置类规则要量距离、看实际输出，不要看注释**。注释记录意图，代码实现结果，背离时代码胜出。

## 交付要求

- **提交前 `git status` 必须为空**，不要留半成品在工作区。
- 每条验收都要贴**命令的实际输出**，不要写"已通过"。至少贴这四条：
  ```
  cd frontend
  grep -n "accent" src/pages/reading/reading.vue
  grep -n "height: 3rpx" src/pages/reading/reading.vue
  grep -n "criterion-absent" src/pages/reading/reading.vue
  grep -n "dim__row\|dim__val" src/pages/reading/reading.vue
  ```
  外加 `npm run build:h5` / `build:mp-weixin` 的结尾输出和 `cd backend && ./.venv/Scripts/python.exe -m pytest tests/ -q` 的结果。
- **行号引用必须当场 grep，并带 commit hash**（格式：`v1.7.3 @ 2a63cc8 第 N 行`），否则那个行号只是个当时为真的数字。
- **不要用计数型判据**（"grep 应为 2 处""差异只允许两处"），改用具名清单或归类判据。
- 全部改完再统一 commit，commit message 写清改了什么、为什么。
