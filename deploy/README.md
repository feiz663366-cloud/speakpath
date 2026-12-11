# 部署到云服务器：照着敲就行

> 适用：Ubuntu 22.04 / 24.04，1 核 2G 起。
> 前提：域名已解析到这台服务器的公网 IP，且 ICP 备案已通过（否则 80/443 会被运营商拦）。
> 全程约 20 分钟，除最后填 3 个值，其余都能直接复制粘贴。

---

## 0. 先准备好这 3 个值

部署过程要填进去，没有就往下走不通：

| 值 | 从哪拿 |
|---|---|
| 小程序 AppID | 微信后台 → 开发管理 → 开发设置 → AppID |
| 小程序 AppSecret | 同上，「重置」生成后只显示一次，当场复制 |
| 域名 | 你自己买的，例如 `say.yourdomain.com` |

DeepSeek Key 你已经有了（在本地 `backend/.env` 里），等下一起带上去。

---

## 1. 装环境

```bash
sudo apt update
sudo apt install -y python3.13 python3.13-venv nginx unzip ffmpeg
```

`ffmpeg` 不是必需的，但实时通话的音频转码用得上，装上省事。

```bash
# 建一个专用用户，别用 root 跑服务
sudo useradd -r -m -s /bin/bash yanlian
sudo mkdir -p /opt/yanlian
sudo chown -R yanlian:yanlian /opt/yanlian
```

---

## 2. 传代码

在**本地**项目根目录执行（Windows 用 Git Bash 或 PowerShell 都行，路径换成你的）：

```bash
cd "D:/WorkBuddy/工作/言练AI"
tar --exclude='backend/.venv' --exclude='backend/.env' --exclude='frontend/node_modules' \
    --exclude='frontend/dist' --exclude='backend/data/yanlian.db*' \
    --exclude='backend/data/audio' \
    -czf yanlian.tar.gz backend frontend/src frontend/package.json frontend/vite.config.ts
scp yanlian.tar.gz yanlian@你的服务器IP:/opt/yanlian/
```

> `backend/data` 中的题库、词汇和同义词 JSON 必须随代码包上传；这里只排除本地 SQLite 数据库及录音目录，避免部署时缺题库或覆盖线上用户数据。

服务器上解压：

```bash
cd /opt/yanlian
tar -xzf yanlian.tar.gz
rm yanlian.tar.gz
```

---

## 3. 装 Python 依赖

```bash
cd /opt/yanlian/backend
sudo -u yanlian python3.13 -m venv .venv
sudo -u yanlian .venv/bin/pip install -U pip
sudo -u yanlian .venv/bin/pip install -r requirements.txt
```

---

## 4. 放语音识别模型 ⚠️ 这一步最容易翻车

后端的中文识别模型是 Vosk，**C++ 层不支持非 ASCII 路径**，必须放在纯英文目录。

```bash
sudo mkdir -p /opt/models
cd /opt/models

# 中文（朗读/自由表达评分必需）
sudo wget https://alphacephei.com/vosk/models/vosk-model-small-cn-0.22.zip
sudo unzip vosk-model-small-cn-0.22.zip
sudo rm vosk-model-small-cn-0.22.zip

# 英文（英文朗读评分需要，不做英文朗读可不装）
sudo wget https://alphacephei.com/vosk/models/vosk-model-small-en-us-0.15.zip
sudo unzip vosk-model-small-en-us-0.15.zip
sudo rm vosk-model-small-en-us-0.15.zip

sudo chown -R yanlian:yanlian /opt/models
```

然后确认 `backend/.env` 里的路径改成 Linux 的：

```
VOSK_CN_MODEL_DIR=/opt/models/vosk-model-small-cn-0.22
VOSK_EN_MODEL_DIR=/opt/models/vosk-model-small-en-us-0.15
```

> ⚠️ **不改成 `/opt/models/...` 会怎样**：`.env` 里现在写的是 Windows 路径
> `D:/wb-models/vosk-model-small-cn-0.22`，Linux 上这个目录不存在，后端只会打印一行
> 「中文模型预热失败」然后继续启动。结果是小程序能开、能点录音，**但永远不出分**。
> 这是最容易误判成「代码坏了」的一处。

---

## 5. 写 .env

```bash
sudo -u yanlian cp /opt/yanlian/backend/.env.example /opt/yanlian/backend/.env
sudo -u yanlian nano /opt/yanlian/backend/.env
```

必须改的 6 项：

```ini
APP_ENV=production                              # ← 不改这行，任何人都能免激活白用
WECHAT_APP_ID=wx1234567890abcdef                # ← 第 0 步拿的
WECHAT_APP_SECRET=你的AppSecret                  # ← 第 0 步拿的
FRONTEND_ORIGINS=https://你的域名                # ← 本地地址要删掉，否则 H5 跨域失败
VOSK_CN_MODEL_DIR=/opt/models/vosk-model-small-cn-0.22
VOSK_EN_MODEL_DIR=/opt/models/vosk-model-small-en-us-0.15

# 这两项从本地 backend/.env 原样抄过来，不要重新生成
# AUTH_TOKEN_SECRET=...     ← 重新生成会让已发的令牌和已激活用户全部失效
# ADMIN_TOKEN=...
# DEEPSEEK_API_KEY=...
```

> 本地 `.env` 里还有一行 `VOSK_MODEL_DIR=D:/wb-models/...`。这个变量是早期遗留的，
> 现在代码里已经没人读（英文走 `VOSK_EN_MODEL_DIR`、中文走 `VOSK_CN_MODEL_DIR`）。
> 填不填都不影响，别以为改成 Linux 路径就能生效。

> **核对一句**：`APP_ENV=production` 是本次唯一一个「不改会出事、但界面上看不出来」的项。
> 改完启动时如果日志里出现 `[preflight] 生产环境自检通过`，说明配置齐了；
> 如果出现 `生产环境自检未通过，拒绝启动`，日志会列出具体缺哪一项，照着补。

---

## 6. 起服务

```bash
sudo cp /opt/yanlian/deploy/yanlian-api.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now yanlian-api

# 看是否起来了
sudo systemctl status yanlian-api
sudo journalctl -u yanlian-api -n 50 --no-pager
```

日志里应该依次出现：

```
[preflight] 生产环境自检通过（APP_ENV='production'）
[startup] 数据库就绪（含激活码表）
[startup] 中文识别模型已就绪
[startup] 英文朗读模型已就绪
```

看到这四行就对了。如果第二行之后直接没有第三行，回去做第 4 步。

本地验一下能不能通：

```bash
curl http://127.0.0.1:8000/docs -o /dev/null -w "%{http_code}\n"   # 应输出 200
```

---

## 7. 配 Nginx + HTTPS

```bash
sudo cp /opt/yanlian/deploy/nginx.conf /etc/nginx/sites-available/yanlian
sudo sed -i 's/your-domain.com/你的域名/g' /etc/nginx/sites-available/yanlian
sudo ln -sf /etc/nginx/sites-available/yanlian /etc/nginx/sites-enabled/yanlian
sudo rm -f /etc/nginx/sites-enabled/default

sudo nginx -t          # 必须看到 syntax is ok
sudo systemctl reload nginx
```

申请免费证书：

```bash
sudo apt install -y certbot python3-certbot-nginx
sudo certbot --nginx -d 你的域名
```

> certbot 会问要不要把 http 重定向到 https，选 **是**。它还会自动改 Nginx 配置，
> 改完的证书路径和上面模板里的 `/etc/letsencrypt/live/...` 是一致的。

验证外网可达：

```bash
curl https://你的域名/api/v1/health -o /dev/null -w "%{http_code}\n"
```

> 打不通先查两件事：① 云服务器安全组放行了 80/443 吗；② 备案下来了吗。
> 备案没下来时 80/443 会被运营商拦，`curl` 表现为超时而不是连接拒绝。

---

## 8. 生成审核测试激活码

```bash
cd /opt/yanlian/backend
sudo -u yanlian .venv/bin/python scripts/gen_codes.py \
    --count 1 --days 365 --name 审核测试 --batch review
```

把输出的那张码记下来，提审时写进审核备注里。

---

## 9. 小程序的最后三处

改完要在**本地**重新编译小程序，不是服务器上：

1. `frontend/src/manifest.json` 第 17 行 `"appid": ""` → 填 AppID
2. 新建 `frontend/.env.production`：
   ```
   VITE_API_BASE_URL=https://你的域名/api/v1
   ```
3. `cd frontend && npm run build:mp-weixin`
   产物在 `dist/build/mp-weixin`，用微信开发者工具「导入项目」选它

然后微信后台配四处服务器域名（request / socket / uploadFile / downloadFile 都填同一个域名）、
勾选隐私指引的麦克风、类目选「工具」，就能上传提审了。

---

## 日常运维

```bash
sudo systemctl restart yanlian-api              # 改了 .env 或代码后重启
sudo journalctl -u yanlian-api -f              # 跟日志
sudo -u yanlian .venv/bin/python scripts/gen_codes.py --stats   # 看激活码库存
sudo -u yanlian .venv/bin/python scripts/gen_codes.py --export-unused codes.txt
```

备份数据库（**激活码和用户都在里面，丢了没法恢复**）：

```bash
sudo cp /opt/yanlian/backend/data/yanlian.db /root/yanlian-$(date +%F).db
```

建议加进 crontab 每天备一次。
