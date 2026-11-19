# 激活码运营手册

## 一、这套机制解决什么问题

小程序主体是**个人**，不能开通微信支付，教育类目收费也需要资质。
所以采用「站外交易 + 站内兑换」：

```
社媒平台（抖音/小红书/视频号）引流
        ↓  在站外完成收款（不走小程序）
买家拿到一串激活码
        ↓  回到小程序输入
小程序校验并绑定到他的微信 openid
        ↓
解锁全部训练功能
```

小程序内**不出现任何价格、购买入口、收款二维码、外部链接**，只保留一个中性的激活码输入框。

## 二、生成激活码

### 方式 A：命令行（推荐，你平时用这个）

在 `backend` 目录下打开 PowerShell，执行：

```powershell
# 生成 20 张年卡
.venv\Scripts\python.exe scripts\gen_codes.py --count 20 --days 365 --name 年卡 --batch 2026-11-首发

# 生成 10 张月卡
.venv\Scripts\python.exe scripts\gen_codes.py --count 10 --days 30 --name 月卡 --batch 2026-11-首发

# 生成 5 张永久卡（--days 0 就是永久）
.venv\Scripts\python.exe scripts\gen_codes.py --count 5 --days 0 --name 永久卡

# 看库存和激活人数
.venv\Scripts\python.exe scripts\gen_codes.py --stats

# 把未使用的码导出成 txt，方便逐条发给买家
.venv\Scripts\python.exe scripts\gen_codes.py --export-unused codes.txt

# 作废某张码（只有未使用的能作废，已卖出的不受影响）
.venv\Scripts\python.exe scripts\gen_codes.py --revoke YL-XXXX-XXXX-XXXX
```

**生成的码只显示一次，请当场复制保存。**

### 方式 B：HTTP 接口（程序化调用）

先在 `backend/.env` 里配一个管理口令：

```dotenv
ADMIN_TOKEN=你自己生成的长随机串
```

生成口令：`python -c "import secrets; print(secrets.token_urlsafe(32))"`

然后：

```bash
curl -X POST http://127.0.0.1:8000/api/v1/admin/codes/generate \
  -H "Content-Type: application/json" \
  -H "X-Admin-Token: 你的口令" \
  -d '{"count":20,"plan_days":365,"plan_name":"年卡","batch":"2026-11"}'
```

**没配 `ADMIN_TOKEN` 时，整个 `/admin/*` 返回 503**——默认关闭，避免线上被人拿来刷码。

## 三、激活码长什么样

```
YL-RTFB-GCR9-UJDE
```

- 前缀 `YL-`，共 12 位正文，四字一组便于手抄和拍照识别
- 字符集刻意剔除了 `0 O 1 I L`，因为这些字母数字在截图和手写里最容易看错
- 用户输入时会自动纠正：小写、无横杠、多空格都能识别

## 四、额度与权限

**当前策略：未激活不可使用训练功能。**

| 功能 | 未激活 | 已激活 |
|---|---|---|
| 浏览板块、素材标题与正文 | ✅ 可看 | ✅ |
| AI 出题 | ❌ 403 | ✅ |
| 录音识别（实时/整段） | ❌ 403 | ✅ |
| 评分与报告 | ❌ 403 | ✅ |
| 历史记录、成长曲线、录音回放 | ❌ 403 | ✅ |

素材浏览保持公开是刻意的：审核员和第一次进来的用户需要能看到产品里有什么，
否则会被判「功能不完整/无法体验」。真正的门槛设在「开始训练」这一步。

前端识别到 `403` 且 `detail === "NEED_ACTIVATION"` 时，应跳到激活页而不是报错。

## 五、有效期怎么算

- **时长卡**（`--days 365`）：从兑换那一刻起算；如果用户还有剩余时间，**在原到期日上继续叠加**，不会清零
- **永久卡**（`--days 0`）：到期时间写成 `9999-12-31 23:59:59`，前端显示「永久有效」
- 一个用户可以先买月卡、再买年卡，时长会累加

## 六、防刷与安全

- 一张码只能绑定一个 openid，换微信号也抢不走（兑换用条件更新，并发下也只有一个人成功）
- 同一用户连续输错 5 次，锁定 10 分钟
- 已使用的码如果被转卖，新买家兑换时会得到「该激活码已被使用」

## 七、前端是怎么串起来的（2026-11-18 补齐）

后端把门立起来以后，前端还得知道「什么叫未激活」，否则用户只会看到一句 `NEED_ACTIVATION` 或者莫名其妙的 401。这一层做了四件事：

### 1. 统一请求层 `frontend/src/services/http.ts`

以前 `practice-api.ts` 自己写了一套 `uni.request`，header 里只有 `Content-Type`，**不带登录令牌**。本地开发后端放行匿名，测不出来；一旦真机或生产，评分/记录/回放全部 401。

现在所有训练接口都走 `authRequest`：

- 自动带上 `Authorization: Bearer <token>`（小程序端首次调用会自动 `wx.login` 换 token）
- 把后端返回的 `403 + detail=NEED_ACTIVATION` 翻译成 `ApiError(code='NEED_ACTIVATION')`
- 提供 `handleActivationError(error)`：命中就给一句「跳激活页」并返回 `true`

页面里的写法统一成：

```ts
catch (error) {
  if (handleActivationError(error)) return   // 已跳激活页，不再弹错误框
  uni.showToast({ title: (error as Error).message, icon: 'none' })
}
```

目前已接入的页面：`practice-train`（开识别会话 / 结束识别 / 提交评分）、`practice-free`（生成题目 / 语音转文字）、`practice-history`（记录列表）、`practice-report`（按 id 读记录）。

### 2. 素材浏览保持公开

`practice-api.ts` 里维护了一个白名单：

```ts
const PUBLIC_PATHS = ['/practice/boards', '/practice/materials', '/practice/asr/status']
```

只有这三个接口不带登录、不要求激活。其余全部要登录 + 激活。

### 3. 激活页 `pages/activate/activate.vue`

- 输入框固定显示 `YL-` 前缀，用户只输后面 12 位
- 粘贴整串（含 `YL-`）会自动剥掉前缀，小写也会自动转大写
- 已激活用户进来看到的是绿色状态卡 +「剩余 X 天」，输入区变成「继续叠加时长」
- 从训练页因未激活跳过来时（`?from=gate`），激活成功后 1.2 秒自动返回原页面，用户不用再点一次

### 4. 「我的」页 `pages/profile/profile.vue`

原来是个空壳模板。现在显示：

- 会员状态（未激活 / 已激活 / 永久会员）+ 到期日 + 剩余天数进度条
- 累计训练次数、平均分、累计分钟
- 四个入口：开始训练 / 训练记录 / 成长记录 / 输入激活码
- 关于区块（产品说明 + 录音用途说明，审核会看这段）

首页也加了「我的 · 会员激活」入口；训练板块页在未激活时顶部会显示一条提示条，不用等点进训练才被拦。

## 八、录音回放的坑（已修）

`<audio src>` 和 `uni.createInnerAudioContext` 播放音频时，**浏览器不会带 `Authorization` 头**。所以即使已激活，录音也会 403。

修法：

- 后端 `/practice/audio/{filename}` 额外接受 `?token=` 查询参数（与登录令牌同一个）
- 前端 `audioUrl()` 在拼地址时自动带上令牌，`absoluteUrl()` 保持原样只拼域名
- 归属校验不变：文件名必须属于当前用户，否则 404

实测：本人 200 + `audio/wav`；他人 403/404；伪造令牌 401。

## 九、提审前必做（很重要）

微信审核员打开小程序时**没有激活码**。如果只能看到输入框，会以「功能不完整」驳回。

1. 生成一张专用测试卡：`.venv\Scripts\python.exe scripts\gen_codes.py --count 1 --days 365 --name 审核测试 --batch review`
2. 提审时在「补充说明」里写：
   > 本小程序为口语练习工具，需输入激活码后使用。审核测试激活码：`YL-XXXX-XXXX-XXXX`（已为您预留，可直接兑换，有效期一年）。
3. 小程序首屏做一个介绍页，展示产品能做什么 + 一份示例报告，不要一进来就是激活码输入框

## 十、验收记录（2026-11-18 实测）

| 场景 | 结果 |
|---|---|
| 兑换年卡 | 200，到期 2027-11-18 |
| 重复兑换同一张 | 409「该激活码你已经使用过了」 |
| 小写+无横杠输入同一张 | 409（正常识别） |
| 不存在的码 | 404 |
| 两张年卡叠加 | 2027-11-18 → 2028-11-17（正确累加 730 天） |
| 永久卡 | 9999-12-31，`is_permanent=true` |
| 未激活调评分/识别/记录 | 403 `NEED_ACTIVATION` |
| 未激活看素材列表 | 200（审核需要） |
| 已激活调评分 | 过了鉴权门（因内容太短返 400） |
| 连续输错 6 次 | 第 6 次 429，锁定 10 分钟 |
| 未配 ADMIN_TOKEN 调管理接口 | 503，默认禁用 |
