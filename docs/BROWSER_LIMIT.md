# 激活码浏览器名额限制（每码最多 3 个浏览器）

2026-12-16 上线。目标：一个激活码最多只能在 **3 个不同的浏览器**里激活/使用，超出后新浏览器被拦截；
卖家可在管理接口查看某张码绑定了哪些浏览器、解绑某个旧浏览器或全部重置。

## 1. 规则

- 网页版（H5）激活码走「码 + 口令 + 浏览器名额」：
  - 首次激活 `POST /api/v1/auth/code/activate`：设置口令，占第 1 个浏览器名额；
  - 再次登录 `POST /api/v1/auth/code/login`：已绑定浏览器直接进入；新浏览器在不足 3 个时占一个名额；
    已有 3 个且本浏览器不在列表里 → **403**，提示「该激活码最多只能在 3 个浏览器上激活使用，已达上限…」；
  - 输入码后的预检 `GET /api/v1/auth/code/check` 也会带浏览器身份，满 3 个时提前返回 403，前端直接显示原因。
- 同一张码的第 2、3 个浏览器可以是手机、电脑、不同浏览器（Chrome/Safari/Edge）或同一台电脑的不同浏览器配置，各算一个。
- 小程序端走微信登录，不经过网页版激活码，不受本限制影响。

## 2. 如何识别和区分不同浏览器

前端 `frontend/src/services/browser-identity.ts` 生成两个值，登录/激活接口一起提交：

| 字段 | 生成方式 | 作用 |
|---|---|---|
| `browser_id`（主标识） | 首次访问时生成 128 位随机数：`b_` + 32 位十六进制（`crypto.getRandomValues`） | **唯一身份**；同时写入 `localStorage.yanlianBrowserId` 和第一方 Cookie `yanlian_bid`（2 年、`SameSite=Lax`、HTTPS 下 `Secure`） |
| `browser_hint`（辅助指纹） | 把 `navigator.userAgent`、平台、语言列表、时区、屏幕分辨率/可用区域/色深、devicePixelRatio、CPU 核数、内存档位、最大触点数、Canvas 2D 绘制摘要拼成字符串，再做 FNV 双哈希得到 16 位十六进制 | **只用于本地 ID 被清空时认回同一个浏览器**，不单独作为身份 |

为什么主标识用本地随机 ID + 双存储：

- 不依赖硬件序列号，不采集 IP，不存设备唯一标识；
- 同一个浏览器的多个标签页天然共享 localStorage/Cookie，不会多占名额；
- 只清 localStorage 时还能从 Cookie 读回，只清 Cookie 时还能从 localStorage 读回；
- Cookie 是前端 JS 可读的（不是 HttpOnly），方便在 H5 端兜底同步；它只用于名额判断，不参与登录鉴权。

后端保存时做最小化处理：

- `browser_id` 必须符合 `[A-Za-z0-9._:-]{8,64}`，否则退回 `fp_<指纹前24位>` 或 `unknown-browser`；
- `browser_hint` 后端再做 sha256，只存前 32 位；
- User-Agent 只保存前 180 字符作为 `label`，方便管理端看清是哪台设备（如 iPhone Safari），列表接口不返回完整 UA。

## 3. 记录每个激活码已绑定的浏览器列表

新表 `activation_code_browsers`（在同一个 SQLite 里，随 Supabase 持久化快照一起保存）：

```sql
CREATE TABLE activation_code_browsers (
  code TEXT NOT NULL,
  browser_id TEXT NOT NULL,
  fingerprint TEXT,        -- 指纹哈希（可能为空）
  label TEXT,              -- UA 摘要
  created_at TEXT NOT NULL,
  last_seen_at TEXT NOT NULL,
  PRIMARY KEY (code, browser_id)
);
```

绑定/校验在同一个数据库事务内完成（`_db_lock` 串行化 + 先查后插，避免并发多占名额）：

- 已存在相同 `browser_id` → 更新 `last_seen_at`，不占新名额；
- 不存在相同 `browser_id`，但 `fingerprint` 与某条已绑定记录相同 → 视为清数据后的同一浏览器，
  把那条记录的 `browser_id` 改成新的（`recovered=True`），名额数量不变；
- 否则是新浏览器：已有 3 条 → 抛 403；不足 3 条 → 插入一条，返回当前 `browsers_used`。

## 4. 管理接口（客服解绑用）

均需请求头 `X-Admin-Token: <Render 环境变量 ADMIN_TOKEN>`：

```http
GET  /api/v1/admin/codes/{code}/browsers
     → {"code":"YL-...","max_browsers":3,"count":2,"browsers":[
          {"browser_id":"b_...","fingerprint":"a1b2c3d4","label":"Mozilla/5.0 (iPhone...)","created_at":"...","last_seen_at":"..."}]}

POST /api/v1/admin/codes/{code}/browsers/{browser_id}/unbind
     → {"removed":1}          # 只解绑某一个旧浏览器，空出一个名额

POST /api/v1/admin/codes/{code}/browsers/reset
     → {"removed":2}          # 清空这张码所有浏览器绑定（客户换新设备/全清数据时用）
```

激活码本身的 `status`、到期时间、口令不会被解绑/重置改变；解绑后客户在原浏览器再加口令可重新登录（会重新占名额）。

## 5. 边界情况与处理方式

| 场景 | 结果 |
|---|---|
| 同一浏览器刷新、开多个标签页 | 共用同一 `browser_id`，只占 1 个名额 |
| 只清 localStorage 或只清 Cookie | 从另一处读回同一个 `browser_id`，不占新名额 |
| 清空全部站点数据 / 无痕窗口 | 本地 ID 重新生成；前端仍上报指纹，若与已绑定的某条记录一致 → 认作同一浏览器，替换旧记录的 `browser_id`，**不占新名额**；指纹对不上 → 算新浏览器，3 个满了就 403 |
| 换手机 / 换电脑 / 换浏览器 | 新 `browser_id`，占 1 个名额；3 个满了提示联系卖家解绑旧浏览器 |
| 同型号同系统两台设备 | 指纹可能相同（如两台一样的 iPhone）；指纹只用于「找回」，可能把新设备误认成旧浏览器而免占名额。这是为「清数据不丢名额」做的取舍，防转发靠主 ID 随机性，不宣称强防复制 |
| 浏览器大版本升级 / 改语言 / 改时区 | `browser_id` 仍在 localStorage/Cookie 时不受影响；如果同时清了全部数据且指纹也变了，会被当成新浏览器 |
| 第三方浏览器禁用 Cookie 或 localStorage | 仍用本次会话生成/读取到的一个 ID；每次重开可能变化，届时按新浏览器计数 |
| 旧代码遗留的码/已签发登录令牌 | 新表初始为空，老客户下一次登录自动绑定当前浏览器为第 1 个名额；功能上线前已签发的 access_token 在有效期（30 天）内不会重新校验浏览器——重新登录后即受限制 |
| 体验/引导码 | 同样受 3 个浏览器限制；连测多个浏览器占满后用 `reset` 接口清空即可 |
| 客户忘记口令 | 属另一条流程（管理员重置），与浏览器名额独立 |

## 6. 已知边界（刻意接受）

- 这是**防激活码外传的产品级限制**，不是强 DRM：技术用户伪造新的 `browser_id` 请求可以绕过；
  复制已登录的 `access_token` 到别处，在 30 天有效期内也能继续用（鉴权层不查浏览器）。
- 要做到更强，需要把 `browser_id` 写进 token 并在每个业务接口校验，或加设备/IP 频控；目前未做，
  对小规模内测/早期售卖足够；如后续需要可继续增强。

## 7. 代码与测试

- 后端：`app/services/activation_service.py`（表、绑定/校验/解绑、`code_state/activate_web/login_web`）、
  `app/api/auth_routes.py`、`app/api/admin_routes.py`
- 前端：`src/services/browser-identity.ts`、`src/services/account.ts`（预检/激活/登录均带浏览器身份）
- 测试：`backend/tests/test_browser_limit.py`（3 个名额、第 4 个拦截、指纹认回、解绑/重置、HTTP 接口）、
  `frontend/tests/unit/regressions.test.cjs`（ID 随机生成、半清缓存不换 ID、全清后指纹不变）
