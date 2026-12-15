# 网页版上线方案（零服务器 / 零域名，先用低成本验证付费意愿）

> 写于 2026-12-14。目标不是「做一个网页版产品」，而是**用最低成本回答一个问题：陌生人愿不愿意为这套评分付费**。
> 所以全篇按「先能发链接 → 再看数据 → 才投入」来排，不按「先把架构做对」来排。

---

## 一、结论（先看这一段）

| 阶段 | 做法 | 成本 | 上线耗时 | 目的 |
|---|---|---|---|---|
| **0 期** | 本机跑后端 + Cloudflare 快速隧道，前后端同源 | **0 元** | 半小时 | 把链接发给 5–20 个熟人/社群，看有没有人真的练完 |
| **1 期** | Hugging Face Spaces（Docker，免费 16G 内存） | **0 元** | 半天 | 固定域名、能给陌生人用、不怕本机关机 |
| **2 期** | 接数据库 + 账号 + 记录（Supabase 免费版） | 0 元 | 1–2 天 | 只在 1 期证明有人愿意用时才做 |

**不需要买服务器，也不需要买域名**：Cloudflare 隧道和 HF Spaces 都自带 HTTPS 地址。

---

## 二、四个硬约束（决定方案上限，先认清）

| # | 约束 | 实测数据 | 对方案的影响 |
|---|---|---|---|
| 1 | 语音识别是本地模型 | **Vosk small-en-us 68 MB**，纯 CPU，峰值内存约 300–400 MB | 免费平台的 512 MB 档会很紧张；16 GB 档（HF）宽裕 |
| 2 | `requirements.txt` **漏了 `vosk`** | 代码 `from vosk import Model`，依赖清单里没有 | 直接部署会 500，必须先补这一行 |
| 3 | 数据库是 SQLite 单文件 | `backend/data/yanlian.db`，140 KB | 本机跑没问题；容器平台重启会丢，需要外接存储或接受「不保存记录」 |
| 4 | 前端生产构建有守卫 | `validateProductionApiBase` 要求 `https://域名/api/v1` | 必须知道最终域名才能构建；域名会变的隧道方案需要改成同源 |

补充：网页版登录**已经有现成方案**（激活码 + 口令，`/auth/code/login`），不依赖微信，不需要小程序审核那套东西。

---

## 三、候选方案对比

| 方案 | 费用 | HTTPS | 内存 | 数据持久 | 改动量 | 适合 |
|---|---|---|---|---|---|---|
| **A. Cloudflare 快速隧道 + 本机** | 0 | ✅ 自带 | 你的电脑 | ✅ 本机 SQLite | 小（同源改造） | **极早期验证，10 人以内** |
| **B. Hugging Face Spaces** | 0 | ✅ `*.hf.space` 固定 | **16 GB** | ❌ 重启丢 | 中（Dockerfile） | **公开验证，几十到几百人** |
| **C. Render 免费 Web Service** | 0 | ✅ `*.onrender.com` | 512 MB | ❌ | 中 | 能跑，但 Vosk 有 OOM 风险，且 15 分钟无人访问就休眠 |
| **D. Vercel + Render 拆前后端** | 0 | ✅ | 同上 | ❌ | 大（跨域 + 两个平台） | 不推荐，徒增复杂度 |
| **E. 买轻量服务器** | ~68 元/年 | 需域名 + 备案 | 2 GB | ✅ | 小 | **本轮明确排除**（还在等备案，且验证阶段不必花） |

**淘汰理由**：C/D 的 512 MB 跑 Vosk 不稳，且冷启动 30–60 秒，第一次访问体验极差；E 与你「先验证再投入」的前提冲突。

---

## 四、推荐路线

### 0 期：今晚就能发链接（0 元，0 新代码）

> **状态：已落地并通过验收（2026-12-14）。** 本地与公网隧道两条都验过：
> 激活码登录 → 首页 → 题库 → 单题页，9 个请求全部同源 200，浏览器无报错。
> 本机隧道实测地址：`https://dont-utc-sphere-chess.trycloudflare.com`（重启会变，见下）。

**做法**：后端顺手把 H5 静态文件一起托管（同源），再用 Cloudflare 快速隧道把 `8000` 端口暴露出去。

同源的好处：不用配 CORS、不用两个域名、隧道域名变了前端也不用重新构建。

实际改动（三处，都不是新功能）：

1. `frontend/src/services/env.ts`——只在**生产的 H5 包**里把接口地址取成 `window.location.origin`：

```ts
const isProdH5 = meta.PROD === true && typeof window !== 'undefined' && !!window.location?.origin
const DEFAULT_BASE_URL = isProdH5 ? `${window.location.origin}/api/v1` : 'http://127.0.0.1:8000/api/v1'
```

   开发时页面在 5173、后端在 8000，同源会把请求打到没有后端的 5173 上，所以不能用 `typeof window` 一个条件判断；小程序端则根本没有 `window`。

2. `frontend/vite.config.ts`——构建守卫改成只管小程序：

```ts
const platform = process.env.UNI_PLATFORM || ''
if (mode === 'production' && platform !== 'h5') validateProductionApiBase(...)
```

   守卫的初衷是「别让小程序带着 127.0.0.1 上架」，那个地址是烘进包里的。H5 同源后地址跟着访问者走，没有可校验的域名，拦它反而要编一个假域名去骗自己的检查。

3. `backend/app/main.py`——挂静态目录，`/healthz` 探活：

```python
_h5_dir = Path(__file__).resolve().parents[1] / "h5"
if (_h5_dir / "index.html").is_file():
    app.mount("/", StaticFiles(directory=str(_h5_dir), html=True), name="h5")
```

   **坑**：挂载点必须是最后一个注册的路由。Starlette 按注册顺序匹配，`/` 会吞掉后面注册的一切——`/healthz` 一开始写在挂载之后，直接 404。

启动与暴露：

```bash
# 1. 构建 H5 并把产物拷到后端静态目录（backend/h5 已在 .gitignore）
cd frontend && npm run build:h5 && cp -r dist/build/h5 ../backend/h5

# 2. 启后端（必须 0.0.0.0，否则隧道连不进来）
cd ../backend && ./.venv/Scripts/python.exe -m uvicorn app.main:app --host 0.0.0.0 --port 8000

# 3. 开隧道（另开一个窗口）
#    cloudflared 装法：winget install Cloudflare.cloudflared 会要管理员权限、且从 GitHub
#    拉 msi 很慢（本机 4 分钟都没下完）。直接下免安装的单文件更省事（53 MB）：
#    curl -L -o cloudflared.exe https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-windows-amd64.exe
#    本机已放在 _verify/bin/cloudflared.exe（_verify/ 已 gitignore）。
./_verify/bin/cloudflared.exe tunnel --no-autoupdate --url http://localhost:8000
# 输出形如 https://xxx-yyy-zzz.trycloudflare.com —— 这就是发给别人点开的地址
```

本机自测：浏览器直接开 `http://localhost:8000`，页面和接口是同一个端口，不需要另起前端服务。

**两个本机环境坑**（都踩过）：

- 这台机器的 shell 里有 `http_proxy=127.0.0.1:54811`，`curl localhost` 会走代理拿到 502 → 测本机服务要加 `--noproxy '*'`；
- uvicorn 绑 `0.0.0.0` 只监听 IPv4，用 `nohup ... &` 挂会在 shell 退出时一起死掉，要么留一个终端窗口，要么用进程管理器常驻。

**注意**：隧道地址每次重启都会变，重启后要重新发链接。验证期够用，别在这上面花时间。

**隧道连通的预检提示**：本机 `cloudflared` 预检里 `region2` 的 QUIC 失败、自动降级到 `http2`，实测不影响访问（`healthz`、首页、接口、浏览器全链路都通）。日志里那行 `Environment ready with degraded transport` 可以忽略。

### 1 期：换成固定地址（0 元，半天）

> **状态：1a 已落地并上线（2026-12-15）**。原计划用 HF Spaces，但 2026-09 起 HF 免费账号只能开静态 Space，
> Docker Space 需要 PRO（约 $9/月），实测创建返回 402；因此实际改用 **Render 免费 Web Service**，
> 部署信息与更新方法见 `docs/RENDER_DEPLOY.md`。代码侧已完成：`Dockerfile`（Node 构 H5 + Python 装依赖 +
> 构建期下 Vosk 英文模型 + uvicorn 监听 `$PORT`）、`render.yaml`、`.dockerignore`、后端 `OPEN_MODE` 开放模式
> （匿名访客全量可用、评分不落库/不存录音、`/ielts/status` 公开 `open_mode`）、
> 前端开放模式适配（免登录进首页，隐藏个人页会员卡/训练记录/激活入口、底部「报告」、题库收藏）。
> 本机以 `APP_ENV=production OPEN_MODE=true` 跑过同源链路与浏览器验收；线上地址 `https://speakpath.onrender.com`。

1. 建一个 HF 账号 → New Space → SDK 选 **Docker** → 免费 CPU 档（2 vCPU / 16 GB）；
2. 仓库里放 `Dockerfile`：装依赖 → 下载 Vosk 模型（68 MB，构建时拉，别塞进 git）→ 拷贝 H5 → 起 uvicorn；
3. 关键：`requirements.txt` 补 `vosk>=0.3.45`；
4. 环境变量：`APP_ENV=production`、`DEEPSEEK_API_KEY`、`ADMIN_TOKEN`、`FRONTEND_ORIGINS=https://<你的>.hf.space`；
5. 构建前端时把 API 写成 `https://<你的>.hf.space/api/v1`。

**必须先接受的取舍**：HF 免费容器重启后磁盘重置 → 用户账号、激活码、练习记录都会回到初始状态。

三个选择，按成本排：

- **1a（推荐先做）**：验证期**不要账号**。打开即练、评分即出、记录不存。省掉全部持久化问题；
- **1b**：用 Litestream 把 SQLite 实时复制到 Cloudflare R2（免费 10 GB），代码零改动，但 R2 需要绑支付方式；
- **1c**：换 Supabase 免费 Postgres（500 MB，不绑卡），但要改所有 SQL（`?` 占位符、`INSERT OR IGNORE`、`PRAGMA` 全是 SQLite 方言），1–2 天。

### 2 期：等有信号再做

账号体系、练习记录、会员 SKU（已经做好的 7 种范围）、数据看板。

---

## 五、功能取舍（哪些先做，哪些后做）

| 功能 | 0 期 | 1 期 | 理由 |
|---|---|---|---|
| 题库浏览（Part 1/2/3 + 参考答案） | ✅ 保留 | ✅ | 已有，纯读接口，无副作用 |
| 文字答题 + 评分 + 报告 | ✅ **主推** | ✅ | 不依赖录音，链路最短，失败率最低 |
| 语音答题（录音 → Vosk → 评分） | ⚠️ 可开 | ✅ | 口语产品的核心，但浏览器的麦克风权限 + HTTPS + 模型冷启动会拉高首访失败率 |
| 激活码登录 | ✅ 已有 | 1a 可关 | 验证期不拦人更好；要控量时再开 |
| 练习记录 / 收藏 | ❌ 关掉 | 2 期 | 需要持久化，是成本大头 |
| 会员 7 种 SKU | ❌ 隐藏 | 2 期 | 已验证完逻辑，但验证期不卖 |
| 微信登录 | ❌ | ❌ | 网页版用不上，已有激活码方案 |
| TTS 朗读题目 | ⚠️ | ✅ | 走 Edge TTS，免费；但容器网络不通时会静默失败 |

**判断标准只有一条**：能不能让一个陌生人 3 分钟内看到「AI 给我的口语打了分，而且说得像那么回事」。

---

## 六、成本

| 项 | 0 期 | 1 期 |
|---|---|---|
| 服务器 | 0（本机） | 0（HF 免费） |
| 域名 / HTTPS | 0（隧道自带） | 0（`*.hf.space`） |
| 评分 API（DeepSeek） | 每次约 0.003 元 | 同左 |
| 100 次练习总成本 | **≈ 0.3 元** | **≈ 0.3 元** |

真正的成本是你的时间，不是钱。所以别为了省 68 元/年的服务器把架构搞复杂。

---

## 七、怎么判断「有人愿意付费」

别用「有没有人访问」当指标，那没有意义。看这三个：

1. **完成率**：打开的人里，有多少真的录/打完一整题并看到报告（目标 ≥ 30%）；
2. **复用**：同一人 7 天内回来第二次（目标 ≥ 10 人里有 2 人）；
3. **主动问价**：有多少人主动问「怎么买 / 多少钱 / 能不能长期用」（≥ 3 人就算有信号）。

第 3 条最重要。前两条能刷，第 3 条刷不出来。

网页版不受小程序审核限制，可以在页面底部放「想长期使用？加微信」——这是验证付费意愿最直接的钩子。

---

## 八、风险清单

| 风险 | 后果 | 应对 |
|---|---|---|
| 容器内存不足 | Vosk 加载失败，语音评分全挂 | 选 16 GB 档；或先只开文字模式 |
| 冷启动 30–60 秒 | 第一个访问的人以为网站坏了 | 页面加载时显示「正在唤醒服务，约 30 秒」；或定时 ping 保活 |
| 隧道域名变化 | 已发出的链接失效 | 0 期只发给熟人，重启后重发 |
| DeepSeek Key 泄露 | 被刷爆 | Key 只放服务端环境变量，前端永不接触 |
| 数据丢失（1 期） | 用户账号消失 | 1a 故意不做账号；要记录就上 1b/1c |
| 模型文件进 git | 仓库膨胀 68 MB | 构建时下载，或放 `.gitignore` 用外部链接 |

---

## 九、我的建议

**今晚做 0 期，不要做 1 期。**

理由：0 期能在半小时内把「能不能用、好不好用」验证掉一大半——录音在浏览器里能不能跑、评分准不准、报告有没有说服力。这些问题在 HF 上一样会遇到，但排查成本高得多（每次改代码要重新构建镜像）。

等 0 期跑通、有 3–5 个人真的练完，再花半天搬上 HF。搬的时候只需换 Dockerfile 和环境变量，业务代码一行不用动。
