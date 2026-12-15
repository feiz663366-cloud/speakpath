# 网页版 1 期 · Hugging Face Spaces 部署清单（2026-12-15）

> ⚠️ **已过时说明（2026-12-15 实测）**：HF 新政策下，免费账号只能开 Static Space；
> 创建 Docker Space（即使选免费 cpu-basic）会返回 `402 Payment Required`，需要 PRO 订阅（约 $9/月）。
> 本项目 1 期实际已改部署到 **Render 免费 Web Service**，见 `docs/RENDER_DEPLOY.md`。
> 本文保留作为「以后开通 HF PRO 时的参考」。下面的 Dockerfile 与 OPEN_MODE 依然适用。

> 目标：把「本机 + 临时隧道」换成**固定 HTTPS 地址**，本机关机也能访问。
> 方案选的是 1a：**验证期不要账号**——打开即练、评分即出、记录不保存。
> 容器重启后 SQLite 会重置，所以账号、激活码、练习记录都不保留（这是刻意取舍，见 `docs/WEB_LAUNCH_PLAN.md`）。

## 已经准备好的东西

| 文件 | 作用 |
|---|---|
| `Dockerfile` | 两阶段构建：Node 构建 H5 → Python 装依赖并下载 Vosk 英文模型（68 MB，构建期下载，不进 git）→ 起 uvicorn，端口 7860 |
| `.dockerignore` | 排除 `.venv`、`node_modules`、`资料/`、本地数据库和录音，只把源码 + 题库 JSON 打进镜像 |
| `README.md` 顶部 | 已加 HF Spaces 识别的 frontmatter（`sdk: docker`、`app_port: 7860`） |
| 后端 `OPEN_MODE=true` | 匿名请求按访客放行、全部 Part 可用、评分不写记录也不保存录音；`/ielts/status` 返回 `open_mode: true` |
| 前端开放模式适配 | 免登录直接进首页；隐藏个人页会员卡/训练记录/激活入口、底部「报告」、题库收藏页签 |

本地不需要改任何业务代码就能部署；容器里的默认环境变量已经写在 `Dockerfile`：
`APP_ENV=production`、`OPEN_MODE=true`、`VOSK_EN_MODEL_DIR=/opt/models/vosk-model-small-en-us-0.15`。

## 部署步骤（约 10 分钟，免费）

1. **建 Space**：打开 <https://huggingface.co/new-space>：
   - Space name：例如 `speakpath`
   - License：随意
   - Select the Space SDK：选 **Docker**
   - Hardware：**CPU basic（2 vCPU / 16 GB，免费）**
   - Visibility：验证期建议 **Public**（任何人拿到链接都能打开，且链接不会被登录墙挡住）
   - 点 Create Space。

2. **推代码**（在项目根目录，确认工作区已提交干净）：

   ```bash
   cd /d/WorkBuddy/工作/言练AI
   # 如果还没配过 HF 远端，加一次即可（地址换成你的用户名和空间名）
   git remote add hf https://huggingface.co/spaces/<你的用户名>/<空间名>
   git push hf main
   ```

   推送时会要求输入 HF 账号密码：用户名填 HF 用户名，密码填 **Access Token**（在 <https://huggingface.co/settings/tokens> 新建一个 Write 权限的 token）。

3. **配唯一必填的 Secret**：进入 Space 页面 → **Settings** → **Variables and secrets** → **New secret**：
   - Name：`DEEPSEEK_API_KEY`
   - Value：本地 `backend/.env` 里的 DeepSeek Key（只放服务端，前端永远接触不到）

   可选：`ADMIN_TOKEN`（生成激活码接口用，验证期可不管）、`OPEN_MODE`（默认已为 `true`）。

4. **等构建完成**（首次约 5–10 分钟：npm 安装 + pip 安装 + 下载 68 MB 模型）。日志出现下面几行即成功：

   ```
   [preflight] 开放模式已开启（APP_ENV='production', OPEN_MODE=true）...
   [startup] 数据库就绪（含激活码表）
   [startup] 英文朗读模型已就绪
   ```

   注意：`中文模型预热失败` 那一行在容器里是正常的（网页版只用英文模型，镜像里没下中文模型），不影响使用。

5. **访问地址**：`https://<你的用户名>-<空间名>.hf.space`（Space 页面右上角也有直接链接）。
   先探活：`https://<你的用户名>-<空间名>.hf.space/healthz` 应返回：

   ```json
   {"status":"ok","web":true,"open_mode":true}
   ```

   免费 Space 一段时间没人访问会休眠，**冷启动约 30–60 秒**；第一次打开慢是正常的，等它醒过来。

6. **以后更新代码**：本地提交后 `git push hf main`，Space 会自动重新构建。
   注意 HF 的 git 远端只接受 fast-forward；如果本地和 Space 历史分叉，先 `git pull hf main --rebase` 再推。

## 本地验证（没有 Docker 时也能验）

本机没装 Docker 时，可以用与容器相同的环境变量把后端直接跑起来，验证「生产 + 开放模式」整条链路：

```bash
cd /d/WorkBuddy/工作/言练AI/frontend
npm run build:h5 && cp -r dist/build/h5 ../backend/h5

cd ../backend
APP_ENV=production OPEN_MODE=true AUTH_TOKEN_SECRET=unused-in-open-mode \
  VOSK_EN_MODEL_DIR=D:/wb-models/vosk-model-small-en-us-0.15 \
  ./.venv/Scripts/python.exe -m uvicorn app.main:app --host 0.0.0.0 --port 8000
```

浏览器打开 `http://localhost:8000`（注意本机 shell 有代理时 curl 要加 `--noproxy '*'`）：
- 不再跳登录页，直接进首页；
- 首页「考官问答」「完整模考」等入口可直接进入并能出分；
- 底部导航只剩「训练 / 题库 / 我的」；「我的」里没有会员卡、训练记录、输入激活码；题库没有收藏页签和星标；
- 评分完成后报告页照常显示，`/ielts/quota` 返回 `activated: true, unlimited: true`，`record_id` 为 `null`。

有 Docker 的机器上也可以本地构建运行：

```bash
docker build -t speakpath .
docker run --rm -p 7860:7860 -e DEEPSEEK_API_KEY=你的key speakpath
# 打开 http://localhost:7860
```

## 验收要点

| 检查 | 期望 |
|---|---|
| `GET /healthz` | `status=ok`、`web=true`、`open_mode=true` |
| `GET /api/v1/ielts/status` | 含 `"open_mode": true` |
| 无令牌 `GET /api/v1/ielts/quota` | `activated=true`、`unlimited=true`、`scope=["p1","p2","p3"]` |
| 无令牌 `POST /api/v1/ielts/evaluate`（`save=true`） | 200 出报告，`record_id=null`，不写记录/录音 |
| 浏览器首屏 | 不跳 `/pages/login/login`，无控制台报错 |
| 个人页 / 底部导航 / 题库 | 看不到会员卡、训练记录、激活入口、收藏 |

## 回退 / 以后要正式账号时

- 想回到「激活码登录」：在 Space Secrets 里设 `OPEN_MODE=false`，同时补 `WECHAT_APP_ID`、`WECHAT_APP_SECRET`、`AUTH_TOKEN_SECRET`（至少 32 字符）、`FRONTEND_ORIGINS=https://<你的>.hf.space`。前端无需重新构建，会自动回到登录页逻辑。
- 但免费 Space 重启会丢 SQLite，真要留存账号和记录得按 `docs/WEB_LAUNCH_PLAN.md` 的 1b（Litestream → R2）或 1c（Supabase Postgres）做持久化，或等备案下来换服务器。
