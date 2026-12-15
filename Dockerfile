# syntax=docker/dockerfile:1

# ============================================================
# 言练 Speakpath · 网页版 1 期（Hugging Face Spaces，Docker）
#
# 一个容器同时提供 H5 页面和 /api/v1 接口（同源），端口 7860。
# 默认按「验证期免账号」运行：APP_ENV=production + OPEN_MODE=true。
#   · 打开即练、评分即出、不保存训练记录/录音
#   · 只需要在 Space 里配一个 Secret：DEEPSEEK_API_KEY
# 容器重启后 SQLite 数据会重置（免费档没有持久盘），1a 方案刻意不做账号。
# ============================================================

# ---- 1) 构建 H5 静态产物 ----
FROM node:22-bookworm-slim AS web
ARG NPM_REGISTRY=
WORKDIR /build/frontend
# frontend/.npmrc 被 .gitignore 忽略，镜像构建不能依赖它；需要镜像源时用 --build-arg NPM_REGISTRY=...
COPY frontend/package.json frontend/package-lock.json ./
RUN if [ -n "$NPM_REGISTRY" ]; then npm config set registry "$NPM_REGISTRY"; fi \
    && npm ci --no-audit --no-fund
COPY frontend/ ./
# 生产 H5 包接口地址走同源（window.location.origin/api/v1），无需注入域名
RUN npm run build:h5

# ---- 2) 后端运行环境 ----
FROM python:3.11-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    APP_ENV=production \
    OPEN_MODE=true \
    VOSK_EN_MODEL_DIR=/opt/models/vosk-model-small-en-us-0.15 \
    VOSK_CN_MODEL_DIR=/opt/models/vosk-model-small-cn-0.22 \
    PORT=7860

WORKDIR /app

RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates curl unzip libgomp1 \
    && rm -rf /var/lib/apt/lists/*

COPY backend/requirements.txt /app/backend/requirements.txt
RUN pip install --no-cache-dir -r /app/backend/requirements.txt

# 英文口语识别模型（约 68 MB）：构建期下载，不塞进 git 仓库
RUN mkdir -p /opt/models \
    && curl -fsSL --retry 3 --retry-delay 2 -o /tmp/vosk-en.zip \
       https://alphacephei.com/vosk/models/vosk-model-small-en-us-0.15.zip \
    && unzip -q /tmp/vosk-en.zip -d /opt/models \
    && rm /tmp/vosk-en.zip

COPY backend/ /app/backend/
COPY --from=web /build/frontend/dist/build/h5 /app/backend/h5

WORKDIR /app/backend
EXPOSE 7860

CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-7860}"]
