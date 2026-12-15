---
title: Speakpath 言练
emoji: 🎙️
colorFrom: blue
colorTo: indigo
sdk: docker
app_port: 7860
pinned: false
---

# 言练 AI 1.0

跨端 AI 表达训练产品：H5 + 微信小程序。

## 当前项目模块

- `frontend/`：uni-app + Vue 3 前端，包含中文表达训练入口、英语水平/模式选择、英语 AI 多轮对话页、英语口语复盘页。
- `backend/`：FastAPI 后端，包含 DeepSeek 中文表达分析、英语多轮对话、英语口语复盘、腾讯云 ASR 英语语音转文字接口。
- `docs/PRD.md`：产品需求文档。
- `docs/VOICE_SETUP.md`：语音服务配置和本地联调说明。

## 当前开发状态

- 英语对话闭环代码已接入：进入练习后 AI 开场，用户输入或语音转写后逐轮对话，支持结束后生成中文复盘。
- H5 语音输入使用浏览器 SpeechRecognition，语音播报使用 SpeechSynthesis；浏览器支持情况存在差异。
- 微信小程序录音通过 uni RecorderManager，录音上传到后端后由腾讯云 ASR 识别；AI 回复可通过腾讯云 TTS 合成 MP3 播报。均需配置腾讯云 SecretId/SecretKey。
- 真实 AI 请求需要配置 DeepSeek API Key。
- 当前对话记录暂存在前端页面内存，报告暂存在本地 Storage，尚未接入正式用户账号和云端历史数据库。
- 当前评分基于转写文本，不提供声学层面的发音/口音/语调准确率。

## 前置环境

- Node.js LTS
- HBuilderX 或 uni-app CLI
- Python 3.11+
- 微信开发者工具（小程序验收时使用）

## 启动后端

Windows PowerShell：

```powershell
cd backend
py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
# 编辑 .env，填写 DEEPSEEK_API_KEY；小程序语音识别另需腾讯云凭证
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

后端健康检查：`http://127.0.0.1:8000/api/v1/health`。API 文档：`http://127.0.0.1:8000/docs`。

## 启动 H5

```powershell
cd frontend
npm install
npm run dev:h5
```

浏览器打开 Vite 输出的本地地址。默认 API 地址在 `frontend/src/services/api.ts` 中设置。

## 微信小程序

使用 HBuilderX 导入 `frontend`，运行到微信开发者工具。正式真机调试前，将 `frontend/src/services/api.ts` 内 API 地址改为开发电脑可访问的局域网地址；正式发布前必须使用 HTTPS 域名并配置小程序合法域名。

## 安全提示

- 所有 API 密钥只放在 `backend/.env`。
- 不要把 `.env` 文件发给他人或提交到 Git。
- 当前版本是可联调开发版，不是已经完成账号、计费、风控和隐私合规验收的正式商业服务。
