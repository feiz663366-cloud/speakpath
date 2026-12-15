# 网页版 1 期 · Render 免费部署（2026-12-15 实际落地）

> **为什么不是 HF Spaces**：2026-09 起 Hugging Face 收紧政策，新免费账号只能创建 **Static Space**，
> Docker / Gradio Space 即使选免费 cpu-basic 也会在创建时返回 `402 Payment Required`（需要 PRO，约 $9/月）。
> 本机用新账号实测创建被 402 拒绝，因此 1 期改用 **Render 免费 Web Service（Docker）**，同样 0 元、自带 HTTPS。

## 当前部署信息

| 项 | 值 |
|---|---|
| 代码仓库 | `https://github.com/feiz663366-cloud/speakpath`（`main` 分支） |
| 部署配置 | 根目录 `Dockerfile` + `render.yaml` |
| Render 服务 | `speakpath`（Web Service · Docker · Free · Singapore，id `srv-dcgdp66c6qcc73ejr0b0`） |
| 访问地址 | `https://speakpath.onrender.com` |
| 登录方式 | **激活码 + 口令**（同 0 期流程）：打开网址 → 输入激活码 → 输入口令 → 进首页 |
| 当前体验码 | 激活码 `YL-MNHJ-6W2C-TMWF`，口令 `2468`（永久、Part 1/2/3 全开） |

## 环境变量（Render 服务里已配置）

| Key | 值/说明 |
|---|---|
| `APP_ENV` | `production` |
| `OPEN_MODE` | `false`（走正常激活码登录；改 `true` 可切回免账号验证模式） |
| `VOSK_EN_MODEL_DIR` | `/opt/models/vosk-model-small-en-us-0.15` |
| `DEEPSEEK_API_KEY` | 你的 DeepSeek Key（Secret） |
| `AUTH_TOKEN_SECRET` | 32 字节随机十六进制（登录令牌签名用，固定后不要随便改，改了需重新登录） |
| `WECHAT_APP_ID` / `WECHAT_APP_SECRET` | 生产自检要求非空；网页版走激活码登录用不到，填占位值 `web-only-disabled` |
| `FRONTEND_ORIGINS` | `https://speakpath.onrender.com` |
| `BOOTSTRAP_CODE` | `YL-MNHJ-6W2C-TMWF`（启动引导体验码，容器重启自动重建） |
| `BOOTSTRAP_PIN` | `2468` |
| `ADMIN_TOKEN` | 随机 32 位十六进制，管理接口 `X-Admin-Token` 用（批量发码/查码/停用码） |
| `SUPABASE_URL` | `https://wiszvjuuhyiicrqhmdqc.supabase.co` |
| `SUPABASE_SERVICE_KEY` | Supabase Secret key（服务端保存，勿泄露） |
| `STORAGE_BUCKET` | `speakpath-data`（私有桶） |
| `STORAGE_OBJECT` | `yanlian.db` |

## 2 期数据持久化（已上线，2026-12-15）

免费 Render 没有持久磁盘，所以 2 期把 SQLite 整库快照同步到 **Supabase Storage 免费私有桶**：

- 启动时：先从 `speakpath-data/yanlian.db` 下载最新快照覆盖本地库；云端没有快照（首次部署返回 404/400 NoSuchKey）才按新库启动。
  如果配置了 Supabase 但下载失败（网络/鉴权错误），服务会拒绝启动，避免空库启动后把云端旧数据覆盖掉。
- 运行中：每个写接口（POST/PUT/DELETE/PATCH）成功后，用 `sqlite3 backup` 生成一致性快照并上传覆盖同一对象；客户端收到成功即已落云端。
- 实测：新建两张激活码 → 激活其中一张并产生一条评分记录 → 手动重新部署（新容器、本地磁盘清空）→ 重启后未使用码仍可查到（fresh）、已用码可正常登录、练习记录还在、体验码仍可登录；`/healthz` 返回 `persist:true, persist_ok:true`。
- 未备份的内容：录音文件（`backend/data/audio/*.wav`）仍只在容器本地，重启后记录里的文字/分数还在但录音回放会失效；音频可后续按需加对象存储。
- Supabase 免费项目如果连续约 7 天完全无请求会自动暂停，需要到控制台点一次 Resume；正常发客户使用一般不会触发。

### 2 期其余部分现状

- 账号体系（网页版激活码 + 口令）、练习记录/收藏/进度、7 种会员范围 SKU、管理员发码/查码/停用接口：**已有，随本次持久化一起长期保存**。
- 数据看板：**已做**（2026-12-15）。打开 `https://speakpath.onrender.com/admin-dashboard`，输入 Render 环境变量里的 `ADMIN_TOKEN` 即可查看：
  - 打开设备数 / 完成练习设备数 / **完成率** / 7 天复用数 / **7 天复用率**
  - 激活码（已用/总量/未用）、激活用户、注册用户
  - 练习总次数 / 今日 / 7 天 / 平均 band / 练过的用户数
  - 最近 7 天每日打开设备与完成练习趋势
  - 前端在 `App.vue` 启动时上报匿名 `visit`（本地随机 visitor_id，不存 IP/设备信息），评分成功时上报 `complete`；接口 `/api/v1/analytics/event`（公开）与 `/api/v1/admin/overview`（需 X-Admin-Token）。
  - 「主动问价人数」属线下微信/私聊，系统无法自动统计，页面有备注提醒。

### 启动引导体验码（为什么需要）

Render 免费实例**没有持久磁盘**：容器重启/重新部署后 `backend/data/yanlian.db` 会重置，
普通激活码、用户、练习记录都会丢。为了让「打开网址输激活码」在重启后仍然可用，后端启动时会读
`BOOTSTRAP_CODE` / `BOOTSTRAP_PIN`，把这张码写成「已设口令 + 永久有效 + 全量 Part」的网页账号
（见 `activation_service.ensure_bootstrap_web_code`，幂等）。所以重启后体验码始终能登录，
但**客户自己新生成的码和练习记录不会跨重启保留**。

## 免费档限制（先接受再用）

- 内存 **512 MB**、CPU **0.1**（Vosk 英文识别已实测可用，8.3 秒音频约 17 秒；文字评分约 4 秒）；
- 15 分钟没人访问会休眠，下次打开**冷启动约 1 分钟**，第一次点开慢是正常的；
- 每月 750 实例小时，单个免费服务 24 小时挂着约 744 小时，够用；
- 本地磁盘仍是临时的，**业务数据靠 Supabase 快照持久化**（见上节）；重启后录音文件会丢。

## 怎么更新代码

本地改完并提交后推到 GitHub `main`，再到 Render 控制台点 **Manual Deploy**，或调 API 触发部署
（用 API 直接建的公开仓库服务收不到 GitHub webhook，`git push` 不一定自动构建）：

```bash
cd /d/WorkBuddy/工作/言练AI
git push <GitHub 远端或带 token 的地址> HEAD:main

# 手动触发部署（Render API Key）
# POST https://api.render.com/v1/services/srv-dcgdp66c6qcc73ejr0b0/deploys
```

## 线上验收记录（2026-12-15）

- `GET /healthz` → `{"status":"ok","web":true,"open_mode":false}`
- 无令牌 `GET /api/v1/ielts/quota` → `401`（未登录被挡，符合激活码模式）
- `GET /api/v1/auth/code/check?code=YL-MNHJ-6W2C-TMWF` → `state: "ready"`、`plan_name: "验证期体验"`
- `POST /api/v1/auth/code/login`（码 + 2468）→ 200 返回令牌；带令牌 `/auth/me` → `activated=true, is_permanent=true, scope=["p1","p2","p3"]`；`/ielts/quota` unlimited；`/ielts/topics` 200
- 浏览器实测：打开首页自动跳登录页 → 输码 → 输口令 → 进首页 4 张卡；底部导航 4 项；「我的」显示永久会员、全部训练已解锁、训练记录与激活码入口都在；控制台 0 报错
- 此前还验证过：Vosk 语音识别（8.3s 音频 17s）与真实 DeepSeek 评分（4s）都可以跑

## 维护备注（踩过的坑）

- 用 Render API 创建服务时，把 `envVars` 放在 `serviceDetails` 里**没有生效**（第一次部署因此缺 `DEEPSEEK_API_KEY` 失败）；
  必须创建后再调 `PUT /api/v1/services/{id}/env-vars`，用 `GET .../env-vars` 确认。
- 免费实例 15 分钟无访问会休眠；第一次打开可能等 30–60 秒，属正常。
- 以后要正式卖（多个客户各用一张码、记录长期保存）：免费 Render 不够，需要 2 期持久化数据库
  （见 `WEB_LAUNCH_PLAN.md` 的 1b/1c），或备案下来换自己的服务器。
