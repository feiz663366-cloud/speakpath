"""实时通话 WebSocket 端点。

一条 WebSocket 连接 = 一次"通话"。连接内持续做三件事：
1. 接收前端送来的 PCM 音频，喂给流式识别，回推中间/最终文字
2. 拿到最终文字后立刻向 DeepSeek 发起流式请求，把增量与句子边界实时回推
3. 收到 interrupt（用户打断）时立刻取消上游 LLM 请求，停止继续产生语音

协议（JSON 文本帧）
-------------------
客户端 -> 服务端
    {"type": "start", "level": "beginner", "mode": "scene", "topic": "daily", "enrich": true}
    {"type": "audio", "pcm": "<base64 16k/16bit/单声道>"}
    {"type": "text",  "text": "手动输入或其它识别结果"}
    {"type": "eos"}                # 前端 VAD 判定说完，要求立刻定稿
    {"type": "open"}               # 让 AI 先开口
    {"type": "interrupt"}          # 用户开口打断
    {"type": "end"}                # 挂断

服务端 -> 客户端
    {"type": "ready", "asr": {...}, "sample_rate": 16000}
    {"type": "asr", "partial": "..."} / {"type": "asr", "final": "..."}
    {"type": "reply_start", "turn": 3}
    {"type": "reply_delta", "text": "..."}       # 逐 token，用于实时字幕
    {"type": "reply_sentence", "text": "..."}    # 一句说完，前端立即朗读
    {"type": "reply_done", "text": "...", "interrupted": false}
    {"type": "enrich", "translation": "...", "correction": "...", "phrases": [...]}
    {"type": "error", "message": "..."}
"""

from __future__ import annotations

import asyncio
import base64
import binascii
import json
import logging
import re

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from app.services import activation_service
from app.services.asr_service import SAMPLE_RATE, asr_status, create_session, run_vosk
from app.services.english_service import enrich_english_turn, stream_english_chat
from app.core.config import is_dev_env, settings
from app.services.auth_service import verify_token

logger = logging.getLogger("yanlian.live")
router = APIRouter()

MAX_HISTORY_MESSAGES = 40
MAX_AUDIO_FRAME_BYTES = 100_000
MAX_CALL_AUDIO_BYTES = 16_000 * 2 * 600
MAX_TEXT_LENGTH = 3_000
ALLOWED_LEVELS = {"beginner", "elementary", "intermediate", "advanced"}
ALLOWED_MODES = {"scene", "free"}

# 识别结果防抖：Vosk 小模型在环境噪声/短促杂音上会吐出一两个词（"the"、"yeah"、"uh"），
# 如果直接当作用户说话就会触发 AI 回复，表现为「没人说话它自己在聊」。
# 要求至少 0.35 秒有效音频，且文本至少两个词（或一个非口头禅的实词且够 ~0.5 秒）。
MIN_UTTERANCE_SEC = 0.35
MIN_SINGLE_WORD_BYTES = int(SAMPLE_RATE * 2 * 0.5)
_FILLER_WORDS = {
    "the", "a", "an", "and", "to", "of", "is", "it", "in", "on", "at", "so", "or",
    "uh", "um", "uhm", "hmm", "mm", "mhm", "ah", "oh", "er", "erm", "huh",
}


def is_meaningful_utterance(text: str, audio_bytes: int) -> bool:
    """判断一次识别定稿是否像真正说了一句话（过滤纯噪声/幻听）。"""
    if audio_bytes < int(SAMPLE_RATE * 2 * MIN_UTTERANCE_SEC):
        return False
    tokens = [t.strip("'") for t in re.findall(r"[A-Za-z']+", (text or "").lower())]
    tokens = [t for t in tokens if t]
    if not tokens:
        return False
    if len(tokens) == 1:
        only = tokens[0]
        if only in _FILLER_WORDS or len(only) < 3 or audio_bytes < MIN_SINGLE_WORD_BYTES:
            return False
    return sum(len(t) for t in tokens) >= 3


class LiveCallSession:
    def __init__(self, websocket: WebSocket) -> None:
        self.ws = websocket
        self.level = "beginner"
        self.mode = "scene"
        self.topic = "daily"
        self.enrich_enabled = True
        self.history: list[dict] = []
        self.asr = None
        self.asr_failed = False
        self.reply_task: asyncio.Task | None = None
        self.partial_reply = ""
        self.turn_index = 0
        self.closed = False
        self.background_tasks: set[asyncio.Task] = set()
        self.audio_bytes = 0
        self.utterance_bytes = 0

    # ------------------------------------------------------------------ 基础
    async def send(self, payload: dict) -> None:
        if self.closed:
            return
        try:
            await self.ws.send_json(payload)
        except Exception:  # 连接已断开，后续不再尝试
            self.closed = True

    async def shutdown(self) -> None:
        self.closed = True
        if self.reply_task and not self.reply_task.done():
            self.reply_task.cancel()
            await asyncio.gather(self.reply_task, return_exceptions=True)
        if self.asr is not None:
            try:
                self.asr.close()
            except Exception:  # noqa: BLE001
                pass
            self.asr = None
        tasks = list(self.background_tasks)
        self.background_tasks.clear()
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)

    # ------------------------------------------------------------------ 识别
    async def feed_audio(self, pcm_b64: str) -> None:
        if self.asr_failed or not pcm_b64:
            return
        if self.asr is None:
            try:
                self.asr = await run_vosk(create_session)
            except Exception as exc:  # noqa: BLE001
                self.asr_failed = True
                await self.send({"type": "error", "message": str(exc), "fatal": "asr"})
                return
        try:
            pcm = base64.b64decode(pcm_b64, validate=True)
        except (binascii.Error, ValueError):
            return
        if not pcm or len(pcm) > MAX_AUDIO_FRAME_BYTES:
            await self.send({"type": "error", "message": "音频帧过大或为空"})
            return
        if self.audio_bytes + len(pcm) > MAX_CALL_AUDIO_BYTES:
            await self.send({"type": "error", "message": "单次通话不能超过 10 分钟", "fatal": "audio_limit"})
            self.asr_failed = True
            return
        self.audio_bytes += len(pcm)
        self.utterance_bytes += len(pcm)
        try:
            result = await run_vosk(self.asr.accept, pcm)
        except Exception as exc:  # noqa: BLE001
            logger.warning("识别失败：%s", exc)
            return
        if not result:
            return
        partial = result.get("partial")
        if partial:
            await self.send({"type": "asr", "partial": partial})
        final = result.get("final")
        if final:
            spoken_bytes = self.utterance_bytes
            self.utterance_bytes = 0
            if not is_meaningful_utterance(final, spoken_bytes):
                logger.debug("忽略疑似噪声识别定稿：%r（%d 字节）", final, spoken_bytes)
                return
            await self.send({"type": "asr", "final": final})
            await self.start_reply(final)

    async def finish_speech(self) -> None:
        """用户挂断或长时间无输入时，把识别缓冲强制出结果。"""
        if self.asr is None:
            return
        try:
            result = await run_vosk(self.asr.force_final)
        except Exception:  # noqa: BLE001
            return
        spoken_bytes = self.utterance_bytes
        self.utterance_bytes = 0
        final = (result or {}).get("final")
        if final and is_meaningful_utterance(final, spoken_bytes):
            await self.send({"type": "asr", "final": final})
            await self.start_reply(final)

    # ------------------------------------------------------------------ 对话
    def cancel_reply(self) -> str:
        """取消正在进行的回复，返回已经说出去的部分。"""
        task = self.reply_task
        self.reply_task = None
        if task and not task.done():
            task.cancel()
        return self.partial_reply.strip()

    async def start_reply(self, user_text: str) -> None:
        text = (user_text or "").strip()
        # 上一轮还在说就先掐掉，保证同一时刻只有一条回复在产生
        interrupted_text = self.cancel_reply()
        if interrupted_text:
            self.history.append({"role": "assistant", "content": interrupted_text})

        context = list(self.history)
        if text:
            self.history.append({"role": "user", "content": text})
        self.turn_index += 1
        self.partial_reply = ""
        self.reply_task = asyncio.create_task(self._run_reply(context, text))

    async def _run_reply(self, context: list[dict], user_text: str) -> None:
        reply_parts: list[str] = []
        await self.send({"type": "reply_start", "turn": self.turn_index})
        try:
            async for kind, chunk in stream_english_chat(
                self.level, self.mode, self.topic, context, user_text
            ):
                if kind == "delta":
                    reply_parts.append(chunk)
                    self.partial_reply = "".join(reply_parts)
                    await self.send({"type": "reply_delta", "text": chunk})
                else:
                    await self.send({"type": "reply_sentence", "text": chunk})
        except asyncio.CancelledError:
            raise
        except RuntimeError as exc:
            await self.send({"type": "error", "message": str(exc)})
            await self.send({"type": "reply_done", "text": "".join(reply_parts), "interrupted": False})
            return
        except Exception as exc:  # noqa: BLE001
            logger.exception("流式回复异常")
            await self.send({"type": "error", "message": f"AI 回复失败：{exc}"})
            await self.send({"type": "reply_done", "text": "".join(reply_parts), "interrupted": False})
            return

        final_text = "".join(reply_parts).strip()
        self.partial_reply = ""
        if final_text:
            self.history.append({"role": "assistant", "content": final_text})
            self.history = self.history[-MAX_HISTORY_MESSAGES:]
        await self.send({"type": "reply_done", "text": final_text, "interrupted": False})

        if self.enrich_enabled and final_text and user_text:
            task = asyncio.create_task(self._run_enrich(user_text, final_text))
            self.background_tasks.add(task)
            task.add_done_callback(self.background_tasks.discard)

    async def _run_enrich(self, user_text: str, reply_text: str) -> None:
        """旁路补充信息：晚到也不影响通话，失败就静默丢弃。"""
        try:
            data = await enrich_english_turn(self.level, user_text, reply_text)
            await self.send({"type": "enrich", **data})
        except Exception as exc:  # noqa: BLE001
            logger.debug("补充信息生成失败（不影响通话）：%s", exc)

    async def interrupt(self) -> None:
        partial = self.cancel_reply()
        if partial:
            self.history.append({"role": "assistant", "content": partial})
        await self.send({"type": "reply_done", "text": partial, "interrupted": True})

    # ------------------------------------------------------------------ 配置
    async def apply_start(self, message: dict) -> None:
        level = str(message.get("level") or "").strip()
        mode = str(message.get("mode") or "").strip()
        topic = str(message.get("topic") or "").strip()
        if level in ALLOWED_LEVELS:
            self.level = level
        if mode in ALLOWED_MODES:
            self.mode = mode
        if topic:
            self.topic = topic[:40]
        self.enrich_enabled = bool(message.get("enrich", True))
        await self.send(
            {
                "type": "ready",
                "asr": asr_status(),
                "sample_rate": SAMPLE_RATE,
                "level": self.level,
                "mode": self.mode,
                "topic": self.topic,
            }
        )


@router.websocket("/english/live")
async def english_live(websocket: WebSocket) -> None:
    await websocket.accept()
    token = websocket.query_params.get("token")
    user_id = "web-guest" if settings.open_mode else "dev-local"
    if token:
        try:
            user_id = str(verify_token(token)["sub"])
        except ValueError:
            if settings.open_mode:
                user_id = "web-guest"
            else:
                await websocket.close(code=1008, reason="请先登录")
                return
    elif not is_dev_env() and not settings.open_mode:
        await websocket.close(code=1008, reason="请先登录")
        return

    # WebSocket 不经过 FastAPI 的 HTTP Depends，必须显式执行付费权限校验。
    # 校验异常按拒绝处理，避免数据库故障意外开放 AI 通话。
    try:
        if not activation_service.is_active_user(user_id):
            await websocket.close(code=1008, reason="NEED_ACTIVATION")
            return
    except Exception:  # noqa: BLE001
        logger.exception("实时通话权限校验失败")
        await websocket.close(code=1011, reason="权限校验暂不可用")
        return

    session = LiveCallSession(websocket)
    await session.send(
        {
            "type": "ready",
            "asr": asr_status(),
            "sample_rate": SAMPLE_RATE,
            "level": session.level,
            "mode": session.mode,
            "topic": session.topic,
        }
    )
    try:
        while True:
            raw = await websocket.receive_text()
            if not raw:
                continue
            try:
                message = json.loads(raw)
            except json.JSONDecodeError:
                await session.send({"type": "error", "message": "消息格式错误"})
                continue

            kind = message.get("type")
            if kind == "audio":
                await session.feed_audio(message.get("pcm") or "")
            elif kind == "text":
                text = str(message.get("text") or "").strip()
                if len(text) > MAX_TEXT_LENGTH:
                    await session.send({"type": "error", "message": "文本过长"})
                    continue
                if text:
                    await session.send({"type": "asr", "final": text})
                    await session.start_reply(text)
            elif kind == "interrupt":
                await session.interrupt()
            elif kind == "open":
                # 让 AI 先开口（通话接通时的第一句）
                await session.start_reply("")
            elif kind == "eos":
                # 前端 VAD 判定"说完了"，立刻强制定稿，省掉识别引擎自身的静音等待
                await session.finish_speech()
            elif kind == "start":
                await session.apply_start(message)
            elif kind == "end":
                await session.finish_speech()
                break
            else:
                await session.send({"type": "error", "message": f"未知指令：{kind}"})
    except WebSocketDisconnect:
        pass
    except Exception:  # noqa: BLE001
        logger.exception("实时通话连接异常")
    finally:
        await session.shutdown()


@router.get("/asr/status")
async def asr_status_endpoint() -> dict:
    """诊断用：确认离线识别模型是否就位。"""
    return asr_status()
