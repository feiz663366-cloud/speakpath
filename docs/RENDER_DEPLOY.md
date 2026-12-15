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
- 没有持久磁盘：重启/重新部署后除引导体验码外，其他激活码、用户、记录归零。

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
