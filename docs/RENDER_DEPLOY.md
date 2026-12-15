# 网页版 1 期 · Render 免费部署（2026-12-15 实际落地）

> **为什么不是 HF Spaces**：2026-09 起 Hugging Face 收紧政策，新免费账号只能创建 **Static Space**，
> Docker / Gradio Space 即使选免费 cpu-basic 也会在创建时返回 `402 Payment Required`（需要 PRO，约 $9/月）。
> 本机用新账号实测创建被 402 拒绝，因此 1 期改用 **Render 免费 Web Service（Docker）**，同样 0 元、自带 HTTPS。

## 当前部署信息

| 项 | 值 |
|---|---|
| 代码仓库 | `https://github.com/feiz663366-cloud/speakpath`（`main` 分支） |
| 部署配置 | 根目录 `Dockerfile` + `render.yaml` |
| Render 服务 | `speakpath`（Web Service · Docker · Free · Singapore） |
| 访问地址 | `https://speakpath.onrender.com` |
| 运行模式 | `APP_ENV=production`、`OPEN_MODE=true`（验证期免账号、不保存记录） |
| 环境变量 | `VOSK_EN_MODEL_DIR=/opt/models/vosk-model-small-en-us-0.15`；Secret `DEEPSEEK_API_KEY` 已配在 Render 服务里 |

## 免费档限制（先接受再用）

- 内存 **512 MB**、CPU **0.1**（Vosk 英文识别能跑但比本机慢，验证期建议先以**文字答题评分**为主）；
- 15 分钟没人访问会休眠，下次打开**冷启动约 1 分钟**，第一次点开慢是正常的；
- 没有持久磁盘：重启/重新部署后 SQLite 归零（1a 本就刻意不做账号、不保存记录）；
- 每月 750 实例小时，单个免费服务够用。

## 怎么更新代码

本地改完并提交后推到 GitHub `main`，Render 会自动重新构建部署：

```bash
cd /d/WorkBuddy/工作/言练AI
git push <你的 GitHub 远端或带 token 的地址> HEAD:main
```

## 怎么重新部署 / 看日志

- 控制台：<https://dashboard.render.com> → 服务 `speakpath` → Logs / Events；
- 或 API（需 Render API Key）：
  - 查部署状态：`GET https://api.render.com/v1/services/srv-dcgdp66c6qcc73ejr0b0/deploys?limit=1`
  - 手动触发部署：`POST https://api.render.com/v1/services/srv-dcgdp66c6qcc73ejr0b0/deploys`

## 验收命令

```bash
curl https://speakpath.onrender.com/healthz
# 期望：{"status":"ok","web":true,"open_mode":true}

curl https://speakpath.onrender.com/api/v1/ielts/status
# 期望含 "open_mode": true

curl https://speakpath.onrender.com/api/v1/ielts/quota
# 期望 activated=true, unlimited=true, scope=["p1","p2","p3"]
```

浏览器打开 `https://speakpath.onrender.com`：不跳登录页、直接进首页；个人页没有会员卡/训练记录/激活入口；
底部导航只有「训练 / 题库 / 我的」；题库没有收藏页签和星标；文字答题能正常出分（记录不保存）。

## 以后要正式账号时

在 Render 服务的 Environment 里把 `OPEN_MODE` 改为 `false`，补 `WECHAT_APP_ID`、`WECHAT_APP_SECRET`、
`AUTH_TOKEN_SECRET`（≥32 字符）、`FRONTEND_ORIGINS=https://speakpath.onrender.com`；前端无需重新构建。
但免费档重启丢 SQLite，真要留存账号/记录还需要持久化（Render 免费 Postgres 30 天后过期，
或按 `WEB_LAUNCH_PLAN.md` 的 1b/1c 方案，或备案后换服务器）。
