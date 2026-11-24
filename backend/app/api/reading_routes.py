"""朗读打分路由：参数枚举 / AI 生成文章 / 流式识别 / 评分 / 记录 / 回放。

与 /practice 的分工
-------------------
`/practice` 是「中文口才训练」：自由表达与素材跟读，评分侧重内容与结构。
`/reading` 是「朗读打分」：有一段确定的原文，评分侧重**读得准不准、读全没读全、
读得顺不顺**。两者共同的底层是同一个 Vosk 流式识别链路，因此会话接口的形状
保持一致（create → chunk → finish），前端录音层可以复用。

为什么要传 passage_id 而不是让前端把原文回传
--------------------------------------------
准确度和完整度都是以**原文**为分母算的。如果原文由前端回传，改短一点就能拿满分，
记录里的分数也就失去比较意义。因此生成的文章在服务端留一份，评分时以服务端
副本为准；只有服务重启导致副本丢失时才退回使用前端带来的原文（此时仍按原文
评分，只是无法防止被改短）。
"""
from __future__ import annotations

import base64
import threading

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from app.core.config import settings
from app.services import (
    activation_service,
    asr_cn_service,
    asr_en_service,
    auth_service,
    reading_service,
    reading_store,
)
from app.services.activation_service import require_active_user

router = APIRouter(prefix="/reading", tags=["reading"])

# 语言 → 识别服务。中文链路早已上线（已带词级时间戳），英文单独一个服务，
# 因为它必须 SetWords(True) 才能算出停顿。
_ASR_BY_LANG = {"zh": asr_cn_service, "en": asr_en_service}


def _resolve_session(session_id: str):
    """会话 id 是 uuid4，两个服务的会话表不可能撞号，逐个查即可。"""
    for lang, service in _ASR_BY_LANG.items():
        session = service.get_session(session_id)
        if session:
            return lang, service, session
    return None, None, None


# ---------------------------------------------------------------- 文章缓存
# 生成的文章要在评分时复用，放内存即可：重启丢失最多让用户重新生成一篇，
# 而落库会让每篇文章都进磁盘（用户可能只生成不读）。
_PASSAGES: dict[str, dict] = {}
_PASSAGE_ORDER: list[str] = []
_PASSAGE_LOCK = threading.Lock()
_PASSAGE_KEEP = 200


def _cache_passage(passage: dict, passage_id: str) -> None:
    with _PASSAGE_LOCK:
        _PASSAGES[passage_id] = passage
        _PASSAGE_ORDER.append(passage_id)
        while len(_PASSAGE_ORDER) > _PASSAGE_KEEP:
            _PASSAGES.pop(_PASSAGE_ORDER.pop(0), None)


def _get_passage(passage_id: str) -> dict | None:
    with _PASSAGE_LOCK:
        return _PASSAGES.get(passage_id)


# ---------------------------------------------------------------- 参数枚举
@router.get("/options")
async def options():
    """朗读参数的可选项。前端据此渲染选择器，不要在客户端硬编码。"""
    return {
        "languages": [
            {"key": key, **value} for key, value in reading_service.LANGUAGES.items()
        ],
        "levels": [
            {"key": key, **value} for key, value in reading_service.LEVELS.items()
        ],
        "topics": [
            {"key": key, "label": value["zh"], "label_en": value["en"]}
            for key, value in reading_service.TOPICS.items()
        ],
        "lengths": [
            {"key": key, **value} for key, value in reading_service.LENGTHS.items()
        ],
        "styles": [
            {"key": key, "label": value["zh"], "label_en": value["en"]}
            for key, value in reading_service.STYLES.items()
        ],
        "asr": {
            lang: service.asr_status() for lang, service in _ASR_BY_LANG.items()
        },
    }


# ---------------------------------------------------------------- 生成文章
class GenerateRequest(BaseModel):
    language: str = Field(default="zh", pattern="^(zh|en)$")
    topic: str = Field(default="daily", max_length=30)
    level: str = Field(default="b1", pattern="^(a2|b1|b2|c1)$")
    length: str = Field(default="medium", pattern="^(short|medium|long)$")
    style: str = Field(default="narrative", pattern="^(narrative|expository|argumentative)$")
    topic_hint: str = Field(default="", max_length=60)


@router.post("/generate")
async def generate(request: GenerateRequest, _: dict = Depends(require_active_user)):
    service = _ASR_BY_LANG[request.language]
    status = service.asr_status()
    # 先检查模型再生成：模型缺失时让用户白等 8 秒拿到一篇文章、录音完才发现评不了分，
    # 是最容易劝退的失败方式。
    if not status["model_present"]:
        raise HTTPException(
            status_code=503,
            detail=f"{reading_service.LANGUAGES[request.language]['label']}识别模型未就绪，暂时无法评分。{status['model_dir']}",
        )
    try:
        passage = await reading_service.generate_reading(
            language=request.language,
            topic=request.topic,
            level=request.level,
            length=request.length,
            style=request.style,
            topic_hint=request.topic_hint,
        )
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc))

    import uuid

    passage_id = uuid.uuid4().hex[:12]
    _cache_passage(passage, passage_id)
    return {"passage_id": passage_id, **passage}


# ---------------------------------------------------------------- 流式识别
class SessionCreateRequest(BaseModel):
    language: str = Field(default="zh", pattern="^(zh|en)$")
    sample_rate: int = Field(default=16000, ge=8000, le=48000)


@router.post("/session")
async def create_session(
    request: SessionCreateRequest | None = None,
    _: dict = Depends(require_active_user),
):
    language = (request.language if request else "zh") or "zh"
    service = _ASR_BY_LANG.get(language)
    if service is None:
        raise HTTPException(status_code=400, detail="不支持的语言")
    try:
        session_id = await service.run_vosk(service.create_session)
        service.cleanup_sessions()
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc))
    return {
        "session_id": session_id,
        "language": language,
        "sample_rate": service.SAMPLE_RATE,
    }


class ChunkRequest(BaseModel):
    pcm_base64: str = Field(min_length=16, max_length=140_000)


@router.post("/session/{session_id}/chunk")
async def feed_chunk(
    session_id: str, request: ChunkRequest, _: dict = Depends(require_active_user)
):
    _, service, session = _resolve_session(session_id)
    if session is None:
        raise HTTPException(status_code=404, detail="识别会话不存在或已过期")
    try:
        pcm = base64.b64decode(request.pcm_base64, validate=True)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=400, detail=f"音频数据无法解码：{exc}")
    try:
        await service.run_vosk(session.feed, pcm)
    except ValueError as exc:
        raise HTTPException(status_code=413, detail=str(exc)) from exc
    # 朗读不需要实时字幕：只回进度，避免前端边读边看字分心。
    return {
        "duration_sec": round(session.duration_sec, 2),
        "words": len(session.words),
    }


@router.post("/session/{session_id}/finish")
async def finish_session(session_id: str, _: dict = Depends(require_active_user)):
    language, service, session = _resolve_session(session_id)
    if session is None:
        raise HTTPException(status_code=404, detail="识别会话不存在或已过期")
    result = await service.run_vosk(session.finish)
    payload = {"language": language, **result}
    if not result["transcript"]:
        payload["hint"] = "没有识别到语音内容，请确认麦克风已授权、且音量正常。"
    return payload


class TranscribeRequest(BaseModel):
    language: str = Field(default="zh", pattern="^(zh|en)$")
    pcm_base64: str = Field(min_length=16, max_length=14_000_000)


@router.post("/transcribe")
async def transcribe(request: TranscribeRequest, _: dict = Depends(require_active_user)):
    """整段识别（小程序录音文件 / 降级路径）。"""
    service = _ASR_BY_LANG[request.language]
    try:
        pcm = base64.b64decode(request.pcm_base64, validate=True)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=400, detail=f"音频数据无法解码：{exc}")
    try:
        result = await service.run_vosk(service.transcribe_pcm, pcm)
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc))
    return {"language": request.language, **result}


# ---------------------------------------------------------------- 评分
class PassageIn(BaseModel):
    title: str = Field(default="", max_length=120)
    body: str = Field(min_length=10, max_length=6000)
    level: str = Field(default="")
    cefr: str = Field(default="")
    unit: str = Field(default="字")
    word_count: int = Field(default=0, ge=0)
    topic: str = Field(default="")


def _audio_url(session) -> str | None:
    """录音回放地址必须由**路由层**拼，不能让识别服务决定。

    `asr_cn_service` 里的 `audio_url` 硬编码成 `/practice/audio/`——它是给
    `/practice` 用的。如果朗读直接沿用，用户点回放会打到另一个路由，
    那个路由按 `practice_records` 校验归属，必然 404。
    """
    if not session.pcm_chunks:
        return None
    return f"{settings.api_prefix}/reading/audio/{session.session_id}.wav"


class EvaluateRequest(BaseModel):
    language: str = Field(default="zh", pattern="^(zh|en)$")
    passage_id: str | None = None
    passage: PassageIn | None = None
    session_id: str | None = None
    transcript: str | None = Field(default=None, max_length=20000)
    save: bool = True


@router.post("/evaluate")
async def evaluate(request: EvaluateRequest, user: dict = Depends(require_active_user)):
    passage = _get_passage(request.passage_id) if request.passage_id else None
    if passage is None and request.passage is not None:
        # 服务重启导致缓存丢失时的兜底：仍能评分，只是无法防止原文被改短。
        passage = request.passage.model_dump()
    if passage is None:
        raise HTTPException(status_code=400, detail="缺少朗读原文，请重新生成文章")

    language = request.language or passage.get("language") or "zh"
    transcript = (request.transcript or "").strip()
    words: list[dict] = []
    duration = 0.0
    audio_url: str | None = None

    if request.session_id:
        session_lang, service, session = _resolve_session(request.session_id)
        if session is None:
            raise HTTPException(status_code=404, detail="识别会话不存在或已过期")
        if session_lang:
            language = session_lang
        if not session.finished:
            finished = await service.run_vosk(session.finish)
            if not transcript:
                transcript = finished["transcript"]
            audio_url = _audio_url(session)
        else:
            # 会话已经 finish 过（例如前端先调了 /finish 再提交评分），
            # 不要再 finish 一次，直接从已累积的词还原文本。
            audio_url = _audio_url(session)
            if not transcript:
                transcript = _transcript_from_session(session, language)
        words = session.words
        duration = session.duration_sec

    if not transcript:
        raise HTTPException(
            status_code=400,
            detail="没有识别到语音内容，请确认麦克风已授权、且音量正常后重读一遍。",
        )

    reference = str(passage.get("body") or "")
    try:
        report = reading_service.evaluate_reading(
            language=language,
            reference=reference,
            transcript=transcript,
            words=words,
            duration_sec=duration,
        )
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc))

    review = await reading_service.review_reading(report, passage)

    record_id = None
    best_before = None
    if request.save:
        best_before = await run_in_threadpool(
            reading_store.best_score, user["id"], reading_store.passage_hash(reference)
        )
        record_id = await run_in_threadpool(
            reading_store.save_reading,
            user_id=user["id"],
            language=language,
            passage=passage,
            transcript=transcript,
            report=report,
            review=review,
            audio_url=audio_url,
        )

    return {
        "record_id": record_id,
        "language": language,
        "passage": {
            "title": passage.get("title", ""),
            "cefr": passage.get("cefr", ""),
            "level": passage.get("level", ""),
            "word_count": passage.get("word_count", 0),
            "unit": passage.get("unit", "字"),
            "keywords": passage.get("keywords", []),
        },
        "audio_url": audio_url,
        "best_before": best_before,
        **report,
        "review": review,
    }


def _transcript_from_session(session, language: str) -> str:
    """会话已 finish 过时，直接把已累积的词拼回文本。"""
    joiner = "" if language == "zh" else " "
    parts = [str(item.get("word", "")).strip() for item in session.words]
    return joiner.join([p for p in parts if p]).strip()


# ---------------------------------------------------------------- 记录与统计
@router.get("/records")
async def records(
    language: str = Query(default="all"),
    limit: int = Query(default=30, ge=1, le=100),
    user: dict = Depends(require_active_user),
):
    return {"items": reading_store.list_readings(user["id"], language, limit)}


@router.get("/records/{record_id}")
async def record_detail(record_id: str, user: dict = Depends(require_active_user)):
    item = reading_store.get_reading(record_id, user["id"])
    if not item:
        raise HTTPException(status_code=404, detail="记录不存在")
    return item


@router.get("/stats")
async def stats(user: dict = Depends(require_active_user)):
    return reading_store.stats(user["id"])


# ---------------------------------------------------------------- 录音回放
@router.get("/audio/{filename}")
async def audio_file(
    filename: str,
    request: Request,
    token: str | None = Query(default=None),
):
    """录音回放。

    `<audio src>` 与 `uni.createInnerAudioContext` 播放时不会带 Authorization 头，
    因此额外支持 `?token=`。文件名是不可枚举的 UUID，且校验归属，不存在越权读取。
    """
    raw = (token or "").strip()
    if not raw:
        auth = request.headers.get("authorization", "")
        if auth.lower().startswith("bearer "):
            raw = auth[7:].strip()

    if not raw:
        if settings.app_env.lower() in {"development", "dev", "test"}:
            user_id = "dev-local"
        else:
            raise HTTPException(status_code=401, detail="请先登录")
    else:
        try:
            user_id = auth_service.verify_token(raw)["sub"]
        except ValueError as exc:
            raise HTTPException(status_code=401, detail=str(exc)) from exc

    if not activation_service.is_active_user(user_id):
        raise HTTPException(status_code=403, detail="NEED_ACTIVATION")

    if "/" in filename or "\\" in filename or not filename.endswith(".wav"):
        raise HTTPException(status_code=400, detail="文件名不合法")
    # 中英两个服务的录音都落在同一个目录（backend/data/audio），文件名是 uuid。
    path = asr_cn_service.AUDIO_DIR / filename
    if not path.exists():
        raise HTTPException(status_code=404, detail="录音不存在")
    if not reading_store.has_audio_for_user(filename, user_id):
        raise HTTPException(status_code=404, detail="录音不存在")
    return FileResponse(path, media_type="audio/wav")


@router.get("/asr/status")
async def asr_status():
    return {lang: service.asr_status() for lang, service in _ASR_BY_LANG.items()}
