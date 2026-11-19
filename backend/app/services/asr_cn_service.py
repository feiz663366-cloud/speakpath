"""中文语音识别服务（Vosk 本地离线）。

两种用法：
1. 会话式增量识别（推荐，H5 使用）：训练开始即创建会话，音频分块喂入，
   说完时识别基本已完成，用户几乎无需等待。
2. 整段识别（兼容小程序：录音文件录完一次性上传）。

Vosk 底层为 C++ 实现，模型路径必须是纯 ASCII，否则加载失败。
"""
from __future__ import annotations

import asyncio
import json
import threading
import uuid
import wave
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

from vosk import KaldiRecognizer, Model, SetLogLevel

from app.core.config import settings

SetLogLevel(-1)

SAMPLE_RATE = 16000
MAX_SESSION_BYTES = SAMPLE_RATE * 2 * 600  # 单次最多 10 分钟，避免内存和磁盘无限增长
BACKEND_DIR = Path(__file__).resolve().parents[2]
AUDIO_DIR = BACKEND_DIR / "data" / "audio"

_model: Model | None = None
_model_lock = threading.Lock()
_model_error: str | None = None

# Kaldi / Vosk 的 C++ 层不是线程安全的：并发创建 recognizer 会直接让进程崩溃。
# 所有 Vosk 调用都串行投递到这一个专用线程，既避免竞争，也不会阻塞事件循环。
_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="vosk-cn")


async def run_vosk(fn, *args):
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(_executor, fn, *args)


def resolve_model_dir() -> Path:
    configured = (settings.vosk_cn_model_dir or "").strip()
    if configured:
        return Path(configured)
    return Path("D:/wb-models/vosk-model-small-cn-0.22")


def get_model() -> Model:
    """懒加载中文模型。首次约 300-800ms，之后常驻内存。"""
    global _model, _model_error
    if _model is not None:
        return _model
    with _model_lock:
        if _model is not None:
            return _model
        model_dir = resolve_model_dir()
        if not model_dir.exists():
            _model_error = f"中文识别模型未就位：{model_dir}"
            raise RuntimeError(_model_error)
        try:
            _model = Model(str(model_dir))
        except Exception as exc:  # noqa: BLE001
            _model_error = f"中文模型加载失败（常见原因：路径含中文）：{exc}"
            raise RuntimeError(_model_error) from exc
    return _model


def asr_status() -> dict:
    model_dir = resolve_model_dir()
    return {
        "provider": "vosk",
        "language": "zh",
        "model_dir": str(model_dir),
        "model_present": model_dir.exists(),
        "loaded": _model is not None,
        "error": _model_error,
        "sample_rate": SAMPLE_RATE,
    }


def _words_to_text(words: list[dict]) -> str:
    """中文模型的 word 常为单字，直接拼接（不加空格）。"""
    return "".join(str(item.get("word", "")) for item in words).strip()


def _words_to_text_spaced(words: list[dict]) -> str:
    """带标点的可读文本：这里只做最小处理，标点由前端/模型不提供。"""
    return _words_to_text(words)


@dataclass
class AudioSession:
    """一次训练的识别会话。"""

    session_id: str
    recognizer: KaldiRecognizer
    pcm_chunks: list[bytes] = field(default_factory=list)
    words: list[dict] = field(default_factory=list)
    partial: str = ""
    total_bytes: int = 0
    finished: bool = False

    @property
    def duration_sec(self) -> float:
        return self.total_bytes / 2 / SAMPLE_RATE

    def feed(self, pcm: bytes) -> str:
        if self.finished or not pcm:
            return self.partial
        if self.total_bytes + len(pcm) > MAX_SESSION_BYTES:
            raise ValueError("单次录音不能超过 10 分钟")
        self.pcm_chunks.append(pcm)
        self.total_bytes += len(pcm)
        if self.recognizer.AcceptWaveform(pcm):
            part = json.loads(self.recognizer.Result())
            self.words.extend(part.get("result", []))
            self.partial = ""
        else:
            self.partial = json.loads(self.recognizer.PartialResult()).get("partial", "")
        return self.partial

    def finish(self) -> dict:
        if not self.finished:
            tail = json.loads(self.recognizer.FinalResult())
            self.words.extend(tail.get("result", []))
            self.finished = True
        text = _words_to_text(self.words)
        self._save_wav()
        return {
            "transcript": text,
            "words": self.words,
            "duration_sec": round(self.duration_sec, 2),
            "audio_url": f"{settings.api_prefix}/practice/audio/{self.session_id}.wav",
        }

    def _save_wav(self) -> Path | None:
        if not self.pcm_chunks:
            return None
        AUDIO_DIR.mkdir(parents=True, exist_ok=True)
        path = AUDIO_DIR / f"{self.session_id}.wav"
        with wave.open(str(path), "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(SAMPLE_RATE)
            wf.writeframes(b"".join(self.pcm_chunks))
        return path


_sessions: dict[str, AudioSession] = {}
_sessions_lock = threading.Lock()


def create_session() -> str:
    model = get_model()
    session_id = uuid.uuid4().hex
    session = AudioSession(session_id=session_id, recognizer=KaldiRecognizer(model, SAMPLE_RATE))
    session.recognizer.SetWords(True)
    with _sessions_lock:
        _sessions[session_id] = session
    return session_id


def get_session(session_id: str) -> AudioSession | None:
    with _sessions_lock:
        return _sessions.get(session_id)


def drop_session(session_id: str) -> None:
    with _sessions_lock:
        _sessions.pop(session_id, None)


def cleanup_sessions(keep: int = 30) -> None:
    """防止会话无限堆积（只保留最近若干个）。"""
    with _sessions_lock:
        if len(_sessions) <= keep:
            return
        for key in list(_sessions.keys())[:-keep]:
            _sessions.pop(key, None)


def transcribe_pcm(pcm: bytes) -> dict:
    """整段 PCM（16k/16bit/mono）识别，供小程序或降级路径使用。"""
    model = get_model()
    recognizer = KaldiRecognizer(model, SAMPLE_RATE)
    recognizer.SetWords(True)
    words: list[dict] = []
    step = 4000
    for index in range(0, len(pcm), step):
        if recognizer.AcceptWaveform(pcm[index:index + step]):
            words.extend(json.loads(recognizer.Result()).get("result", []))
    words.extend(json.loads(recognizer.FinalResult()).get("result", []))
    text = _words_to_text(words)
    span = 0.0
    if len(words) > 1:
        span = max(0.0, words[-1]["end"] - words[0]["start"])
    return {
        "transcript": text,
        "words": words,
        "duration_sec": round(len(pcm) / 2 / SAMPLE_RATE, 2),
        "speech_span_sec": round(span, 2),
    }
