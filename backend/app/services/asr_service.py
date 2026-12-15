"""流式语音识别服务。

设计要点
--------
把"识别引擎"抽象为一个会话对象，上层（WebSocket 路由）只关心
`accept()` 返回的是中间结果还是最终结果，不关心底层是本地模型还是云服务。

目前支持：
- vosk（默认）：本地离线模型，逐帧流式识别，带端点检测，零成本、无需联网
- browser：前端浏览器识别（不经过本模块，仅作为可选项登记）
- tencent：腾讯云实时语音识别（预留，需在 .env 配置密钥后接入）

之所以默认用本地模型：Chrome 的 Web Speech API 依赖 Google 服务，
在中国大陆网络下不可用（本项目实测 google / speech.googleapis.com 均不可达）。
"""

from __future__ import annotations

import json
import logging
import threading
import asyncio
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from app.core.config import BACKEND_DIR, settings

logger = logging.getLogger("yanlian.asr")

# 16k / 16bit / 单声道：与前端 AudioWorklet 输出的 PCM 保持一致
SAMPLE_RATE = 16000

_model = None
_model_lock = threading.Lock()
_model_load_error: str | None = None
_vosk_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="vosk-en")


async def run_vosk(fn, *args):
    """Serialize native Vosk calls so concurrent WebSocket sessions cannot race."""
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(_vosk_executor, fn, *args)


def resolve_model_dir() -> Path:
    """定位模型目录。

    注意：Vosk 底层是 C++ 实现，在 Windows 上**不支持非 ASCII 路径**
    （项目路径含「工作/言练AI」会导致 "does not contain model files"）。
    因此模型必须放在纯英文路径下，默认候选如下，可通过 VOSK_MODEL_DIR 覆盖。
    """
    configured = (settings.vosk_model_dir or "").strip()
    if configured:
        return Path(configured).expanduser()
    # 容器（Render / Dockerfile）里同一个英文小模型由 VOSK_EN_MODEL_DIR 指向 /opt/models；
    # 之前这里只看旧变量 VOSK_MODEL_DIR 和本机 D:/ 路径，导致线上「AI 自由对话」
    # 连上了却报「未找到离线识别模型」。
    candidates = []
    en_configured = (settings.vosk_en_model_dir or "").strip()
    if en_configured:
        candidates.append(Path(en_configured).expanduser())
    candidates.extend(
        [
            Path("/opt/models/vosk-model-small-en-us-0.15"),
            Path("D:/wb-models/vosk-model-small-en-us-0.15"),
            BACKEND_DIR / "models" / "vosk-model-small-en-us-0.15",
        ]
    )
    for candidate in candidates:
        if candidate.exists():
            return candidate
    return candidates[-1]


def _load_model():
    """惰性加载模型（首次约 0.5-2 秒），之后进程内复用。"""
    global _model, _model_load_error
    if _model is not None:
        return _model
    with _model_lock:
        if _model is not None:
            return _model
        if _model_load_error:
            raise RuntimeError(_model_load_error)
        model_dir = resolve_model_dir()
        if not model_dir.exists():
            _model_load_error = (
                f"未找到离线识别模型：{model_dir}。"
                "请下载 vosk-model-small-en-us-0.15 并解压到 backend/models/ 下。"
            )
            raise RuntimeError(_model_load_error)
        try:
            from vosk import Model, SetLogLevel  # 延迟导入，未安装也不影响其它接口

            SetLogLevel(-1)  # 关掉 Kaldi 的冗余日志
            _model = Model(str(model_dir))
            logger.info("Vosk 模型加载完成：%s", model_dir)
            return _model
        except Exception as exc:  # noqa: BLE001
            _model_load_error = f"离线识别模型加载失败：{exc}"
            raise RuntimeError(_model_load_error) from exc


def asr_status() -> dict:
    """供 /health 或前端探测用，不触发模型加载。"""
    provider = (settings.asr_provider or "vosk").strip().lower()
    info = {"provider": provider, "model_dir": str(resolve_model_dir())}
    if provider == "vosk":
        info["model_ready"] = resolve_model_dir().exists()
    elif provider == "tencent":
        info["model_ready"] = bool(settings.tencent_secret_id and settings.tencent_secret_key)
    else:
        info["model_ready"] = True
    info["load_error"] = _model_load_error
    return info


class VoskStreamSession:
    """一次通话的识别会话：持续喂 PCM，随时取中间结果/最终结果。"""

    def __init__(self) -> None:
        from vosk import KaldiRecognizer

        model = _load_model()
        self._recognizer = KaldiRecognizer(model, SAMPLE_RATE)
        self._recognizer.SetWords(False)
        self._closed = False

    def accept(self, pcm: bytes) -> dict:
        """喂入一段 16k/16bit/单声道 PCM。

        返回 {"final": "..."} 表示一句话说完了；{"partial": "..."} 表示中间结果；
        {} 表示暂无有效内容。
        """
        if self._closed or not pcm:
            return {}
        # Vosk 要求 16bit 对齐
        if len(pcm) % 2:
            pcm = pcm[: len(pcm) - 1]
        try:
            if self._recognizer.AcceptWaveform(pcm):
                text = self._parse(self._recognizer.Result())
                return {"final": text} if text else {}
            partial = self._parse(self._recognizer.PartialResult(), key="partial")
            return {"partial": partial} if partial else {}
        except Exception as exc:  # noqa: BLE001
            logger.warning("Vosk 识别异常：%s", exc)
            return {}

    def force_final(self) -> dict:
        """用户主动结束（挂断/打断）时，把当前缓冲强制出结果。"""
        if self._closed:
            return {}
        try:
            text = self._parse(self._recognizer.FinalResult())
            return {"final": text} if text else {}
        except Exception:  # noqa: BLE001
            return {}

    def close(self) -> None:
        self._closed = True
        self._recognizer = None

    @staticmethod
    def _parse(payload: str, key: str = "text") -> str:
        try:
            data = json.loads(payload)
        except (json.JSONDecodeError, TypeError):
            return ""
        return (data.get(key) or "").strip()


def create_session() -> VoskStreamSession:
    provider = (settings.asr_provider or "vosk").strip().lower()
    if provider == "vosk":
        return VoskStreamSession()
    if provider == "tencent":
        raise RuntimeError(
            "腾讯云实时语音识别尚未接入。请在 backend/.env 中先把 ASR_PROVIDER 设为 vosk，"
            "或向开发者提供 TENCENT_SECRET_ID / TENCENT_SECRET_KEY 后再切换。"
        )
    raise RuntimeError(f"未知的 ASR_PROVIDER：{provider}")
