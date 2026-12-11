"""英文语音识别服务（Vosk 本地离线，带词级时间戳）。

与 `asr_service.py` 的区别
--------------------------
`asr_service` 服务于实时通话，`SetWords(False)`，只需要文本流。
本服务用于**朗读评分**，必须 `SetWords(True)` 拿到词级时间戳——
否则算不出停顿分布与语速，流利度维度就没有依据。

与 `asr_cn_service.py` 的区别
----------------------------
模型换成英文（en-us-0.15），文本按词拼空格而不是逐字拼接。

为什么单独一个服务而不是给 asr_service 加参数
--------------------------------------------
实时通话链路已上线且经过真机验证，改它要重新回归一遍通话；
朗读是新增能力，独立服务互不影响，也便于将来单独换成云端 ASR。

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
MAX_SESSION_BYTES = SAMPLE_RATE * 2 * 600  # 单次最多 10 分钟
BACKEND_DIR = Path(__file__).resolve().parents[2]
AUDIO_DIR = BACKEND_DIR / "data" / "audio"

_model: Model | None = None
_model_lock = threading.Lock()
_model_error: str | None = None

# Vosk 的 C++ 层不是线程安全的，并发创建 recognizer 会让进程崩溃。
# 单独一个线程池，避免与中文链路互相阻塞。
_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="vosk-en-reading")


async def run_vosk(fn, *args):
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(_executor, fn, *args)


def resolve_model_dir() -> Path:
    configured = str(getattr(settings, "vosk_en_model_dir", "") or "").strip()
    if configured:
        return Path(configured)
    candidates = [
        Path("D:/wb-models/vosk-model-small-en-us-0.15"),
        BACKEND_DIR / "models" / "vosk-model-small-en-us-0.15",
    ]
    for candidate in candidates:
        if candidate.exists():
            return candidate
    return candidates[0]


def get_model() -> Model:
    """懒加载英文模型。首次约 300-800ms，之后常驻内存（约 68MB）。"""
    global _model, _model_error
    if _model is not None:
        return _model
    with _model_lock:
        if _model is not None:
            return _model
        if _model_error:
            raise RuntimeError(_model_error)
        model_dir = resolve_model_dir()
        if not model_dir.exists():
            _model_error = (
                f"未找到英文识别模型：{model_dir}。"
                "请下载 vosk-model-small-en-us-0.15 并解压到纯英文路径下，"
                "或用 VOSK_EN_MODEL_DIR 指定。"
            )
            raise RuntimeError(_model_error)
        try:
            _model = Model(str(model_dir))
        except Exception as exc:  # noqa: BLE001
            _model_error = f"英文识别模型加载失败：{exc}"
            raise RuntimeError(_model_error) from exc
    return _model


def asr_status() -> dict:
    """字段与 asr_cn_service.asr_status() 完全一致。

    两个语言的状态要能被前端用同一段代码读，否则 /reading/options 返回两份
    不同形状的 JSON，页面就得为每种语言写一个分支——这是最容易漏测的地方。
    """
    model_dir = resolve_model_dir()
    return {
        "provider": "vosk",
        "language": "en",
        "model_dir": str(model_dir),
        "model_present": model_dir.exists(),
        "loaded": _model is not None,
        "error": _model_error,
        "sample_rate": SAMPLE_RATE,
    }


def _words_to_text(words: list[dict]) -> str:
    """英文模型按词输出，必须用空格拼接，否则整段连成一串。"""
    parts = [str(item.get("word", "")).strip() for item in words]
    return " ".join(p for p in parts if p).strip()


@dataclass
class AudioSession:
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
            "audio_url": f"{settings.api_prefix}/reading/audio/{self.session_id}.wav",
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
    session.recognizer.SetWords(True)  # 关键：没有词级时间戳就算不出停顿
    with _sessions_lock:
        _sessions[session_id] = session
    return session_id


def get_session(session_id: str) -> AudioSession | None:
    with _sessions_lock:
        return _sessions.get(session_id)


def save_combined_wav(session_ids: list[str]) -> str | None:
    """按考试顺序把多个 Part 的 PCM 合成单条录音，并返回文件 id。"""
    with _sessions_lock:
        sessions = [_sessions.get(session_id) for session_id in session_ids]
    chunks = [chunk for session in sessions if session for chunk in session.pcm_chunks]
    if not chunks:
        return None
    audio_id = uuid.uuid4().hex
    AUDIO_DIR.mkdir(parents=True, exist_ok=True)
    path = AUDIO_DIR / f"{audio_id}.wav"
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(SAMPLE_RATE)
        wf.writeframes(b"".join(chunks))
    return audio_id


def drop_session(session_id: str) -> None:
    with _sessions_lock:
        _sessions.pop(session_id, None)


def cleanup_sessions(keep: int = 30) -> None:
    with _sessions_lock:
        if len(_sessions) <= keep:
            return
        for key in list(_sessions.keys())[:-keep]:
            _sessions.pop(key, None)


def transcribe_pcm(pcm: bytes) -> dict:
    """整段 PCM 识别（小程序录音文件录完一次性上传时用）。"""
    model = get_model()
    recognizer = KaldiRecognizer(model, SAMPLE_RATE)
    recognizer.SetWords(True)
    words: list[dict] = []
    step = 4000
    for index in range(0, len(pcm), step):
        if recognizer.AcceptWaveform(pcm[index:index + step]):
            words.extend(json.loads(recognizer.Result()).get("result", []))
    words.extend(json.loads(recognizer.FinalResult()).get("result", []))
    return {
        "transcript": _words_to_text(words),
        "words": words,
        "duration_sec": round(len(pcm) / 2 / SAMPLE_RATE, 2),
    }
