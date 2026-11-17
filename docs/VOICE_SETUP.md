# 英语口语语音能力配置

## 当前实现

- H5 语音输入：使用浏览器 Web Speech API（SpeechRecognition / webkitSpeechRecognition）。浏览器兼容性并不统一，建议使用较新版本 Chrome，并在 localhost 或 HTTPS 环境授权麦克风。
- H5 AI 语音播报：使用系统 SpeechSynthesis。声音、音色和可用语言由用户设备及浏览器决定。
- 微信小程序语音输入：使用 `uni.getRecorderManager()` 录制最多 55 秒的 MP3，再上传到后端。
- 小程序上传识别：后端通过腾讯云 ASR 一句话识别接口选择 `16k_en` 英语模型。腾讯云接口限制单段音频不超过 60 秒、3 MB；当前前端录音限制 55 秒，服务端也检查 3 MB。
- 当前版本评分依据是识别后的对话文本，不会伪称已分析音素发音、口音、重音或语调。

## 配置 DeepSeek

1. 复制 `backend/.env.example` 为 `backend/.env`。
2. 在 `DEEPSEEK_API_KEY` 填入你的 DeepSeek API Key。
3. 可按需调整 `DEEPSEEK_MODEL`。

## 配置腾讯云 ASR（微信小程序语音转文字）

1. 登录腾讯云并开通语音识别服务。
2. 在腾讯云访问管理中创建或使用 SecretId、SecretKey。不要把密钥发给前端，也不要提交到代码仓库。
3. 将凭证填写到 `backend/.env`：

```dotenv
TENCENT_SECRET_ID=你的SecretId
TENCENT_SECRET_KEY=你的SecretKey
TENCENT_REGION=ap-guangzhou
```

4. 在 `backend` 目录安装依赖：`pip install -r requirements.txt`。
5. 重启后端。小程序录音结束后会请求 `/api/v1/speech/transcribe-english`。

腾讯云接口说明：
- 一句话识别：https://cloud.tencent.com/document/product/1093/35646
- SDK 概览：https://cloud.tencent.cn/document/product/1093/52554

## 本地联调注意事项

- H5 本地开发默认 API 地址是 `http://127.0.0.1:8000/api/v1`，配置位于 `frontend/src/services/api.ts`。
- 微信开发者工具访问本机后端时，可将 API 地址改为开发电脑的局域网 IP；真机调试需满足微信开发者工具的网络校验设置。
- 正式小程序上线前，需要将 API 地址改为 HTTPS 域名，并在小程序后台配置 request/uploadFile 合法域名。
- ASR 一句话识别适合短轮次输入。若产品后续需要持续、低延迟的全双工语音对话，应升级为实时语音识别/WebSocket 方案，而不是将短音频识别接口当作实时流式识别。

## 配置 AI 英文语音播报（TTS）

1. 在腾讯云控制台开通语音合成服务（TTS）。
2. ASR 和 TTS 可使用同一腾讯云账号的 SecretId、SecretKey；仍只配置在后端 `.env`。
3. 默认音色 `TENCENT_TTS_VOICE_TYPE=402001`，为支持中/英文的云小团音色。可在腾讯云音色列表试听并选择其他支持英文的音色 ID。
4. 前端点击 AI 回复下方的“听 AI 朗读”时，请求 `/api/v1/speech/synthesize-english`，后端返回 MP3 Base64。
5. H5 优先播放云端 MP3；云端不可用时退回浏览器系统语音。微信小程序将 MP3 写入临时文件后播放，并在播放结束后删除临时文件。

腾讯云基础语音合成接口与音色列表：
- 基础语音合成：https://cloud.tencent.com/document/product/1073/37995
- 音色列表：https://cloud.tencent.com/document/product/1073/92668

提示：TTS 会产生额外的云服务调用成本。应在服务端为正式用户增加频次、文本长度和会员额度限制。
