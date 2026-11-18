"""中文口才训练路由：素材库 / 题目生成 / 流式识别 / 评分 / 记录 / 成长统计。"""
from __future__ import annotations

import base64

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from app.services import asr_cn_service, chinese_service

router = APIRouter(prefix="/practice", tags=["practice-chinese"])


# ---------------------------------------------------------------- 素材与板块
@router.get("/boards")
async def boards():
    return chinese_service.list_boards()


@router.get("/materials")
async def materials(board: str | None = Query(default=None)):
    return {"items": chinese_service.list_materials(board)}


@router.get("/materials/{material_id}")
async def material_detail(material_id: str):
    item = chinese_service.get_material(material_id)
    if not item:
        raise HTTPException(status_code=404, detail="素材不存在")
    material = dict(item)
    material["word_count"] = len(item["text"])
    return material


# ---------------------------------------------------------------- 自由表达生成题目
class GenerateRequest(BaseModel):
    topic_hint: str = Field(min_length=1, max_length=60)
    board: str = Field(default="improv", max_length=30)
    duration_sec: int = Field(default=60, ge=30, le=600)


@router.post("/generate")
async def generate(request: GenerateRequest):
    try:
        return await chinese_service.generate_topic(
            request.topic_hint.strip(), request.board, request.duration_sec
        )
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc))


# ---------------------------------------------------------------- 流式识别
class SessionCreateRequest(BaseModel):
    sample_rate: int = Field(default=16000, ge=8000, le=48000)


@router.post("/asr/session")
async def create_asr_session(_: SessionCreateRequest | None = None):
    try:
        session_id = await asr_cn_service.run_vosk(asr_cn_service.create_session)
        asr_cn_service.cleanup_sessions()
        return {"session_id": session_id, "sample_rate": asr_cn_service.SAMPLE_RATE}
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc))


class ChunkRequest(BaseModel):
    pcm_base64: str


@router.post("/asr/session/{session_id}/chunk")
async def feed_chunk(session_id: str, request: ChunkRequest):
    session = asr_cn_service.get_session(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="识别会话不存在或已过期")
    try:
        pcm = base64.b64decode(request.pcm_base64)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=400, detail=f"音频数据无法解码：{exc}")
    partial = await asr_cn_service.run_vosk(session.feed, pcm)
    return {
        "partial": partial,
        "duration_sec": round(session.duration_sec, 2),
        "words": len(session.words),
    }


@router.post("/asr/session/{session_id}/finish")
async def finish_session(session_id: str):
    session = asr_cn_service.get_session(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="识别会话不存在或已过期")
    result = await asr_cn_service.run_vosk(session.finish)
    if not result["transcript"]:
        result["hint"] = "没有识别到语音内容，请确认麦克风已授权、且音量正常。"
    return result


class TranscribeRequest(BaseModel):
    pcm_base64: str = Field(min_length=16)


@router.post("/transcribe")
async def transcribe(request: TranscribeRequest):
    """整段识别（小程序录音文件 / 降级路径）。"""
    try:
        pcm = base64.b64decode(request.pcm_base64)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=400, detail=f"音频数据无法解码：{exc}")
    try:
        return await asr_cn_service.run_vosk(asr_cn_service.transcribe_pcm, pcm)
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc))


# ---------------------------------------------------------------- 评分
class PunctuateRequest(BaseModel):
    text: str = Field(min_length=1, max_length=20000)


@router.post("/punctuate")
async def punctuate(request: PunctuateRequest):
    """给识别文本补标点。失败时原样返回，不影响主流程。"""
    try:
        return {"text": await chinese_service.punctuate(request.text)}
    except Exception:  # noqa: BLE001
        return {"text": request.text}


class EvaluateRequest(BaseModel):
    session_id: str | None = None
    transcript: str | None = Field(default=None, max_length=20000)
    practice_type: str = Field(default="free", pattern="^(reading|free)$")
    prompt: str = Field(min_length=1, max_length=2000)
    material_id: str | None = None
    board: str | None = None
    duration_target_sec: int = Field(default=60, ge=30, le=600)
    save: bool = True


@router.post("/evaluate")
async def evaluate(request: EvaluateRequest):
    transcript = (request.transcript or "").strip()
    words: list[dict] = []
    duration = 0.0
    audio_url: str | None = None

    if request.session_id:
        session = asr_cn_service.get_session(request.session_id)
        if not session:
            raise HTTPException(status_code=404, detail="识别会话不存在或已过期")
        if not transcript:
            finished = await asr_cn_service.run_vosk(session.finish)
            transcript = finished["transcript"]
            audio_url = finished["audio_url"]
        else:
            if not session.finished:
                await asr_cn_service.run_vosk(session.finish)
            audio_url = f"/api/v1/practice/audio/{session.session_id}.wav" if session.pcm_chunks else None
        words = session.words
        duration = session.duration_sec

    if len(transcript) < 10:
        raise HTTPException(status_code=400, detail="内容太短（不足 10 个字），无法评估。请再说一段。")

    reference = None
    if request.material_id:
        material = chinese_service.get_material(request.material_id)
        if material:
            reference = material["text"]
            if not request.board:
                request.board = material["board"]

    try:
        report = await chinese_service.evaluate_practice(
            practice_type=request.practice_type,
            prompt=request.prompt,
            transcript=transcript,
            reference=reference,
            words=words,
            duration_sec=duration or max(1.0, len(transcript) / 4.0),
            duration_target_sec=request.duration_target_sec,
        )
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc))

    record_id = None
    if request.save:
        record_id = await run_in_threadpool(
            chinese_service.save_record,
            request.practice_type,
            request.prompt.split("\n")[0][:60],
            request.prompt,
            transcript,
            report,
            request.board,
            request.material_id,
            reference,
            audio_url,
        )

    return {
        "record_id": record_id,
        "transcript": transcript,
        "audio_url": audio_url,
        **report,
    }


# ---------------------------------------------------------------- 记录与统计
@router.get("/records")
async def records(
    practice_type: str = Query(default="all"),
    limit: int = Query(default=30, ge=1, le=100),
):
    return {"items": chinese_service.list_records(practice_type, limit)}


@router.get("/records/{record_id}")
async def record_detail(record_id: str):
    item = chinese_service.get_record(record_id)
    if not item:
        raise HTTPException(status_code=404, detail="记录不存在")
    return item


@router.get("/stats")
async def growth_stats(practice_type: str = Query(default="all")):
    return chinese_service.stats(practice_type)


@router.get("/audio/{filename}")
async def audio_file(filename: str):
    if "/" in filename or "\\" in filename or not filename.endswith(".wav"):
        raise HTTPException(status_code=400, detail="文件名不合法")
    path = asr_cn_service.AUDIO_DIR / filename
    if not path.exists():
        raise HTTPException(status_code=404, detail="录音不存在")
    return FileResponse(path, media_type="audio/wav")


@router.get("/asr/status")
async def asr_status():
    return asr_cn_service.asr_status()
