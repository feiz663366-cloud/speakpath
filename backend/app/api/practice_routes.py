"""中文口才训练路由：素材库 / 题目生成 / 流式识别 / 评分 / 记录 / 成长统计。"""
from __future__ import annotations

import base64

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from app.core.config import settings
from app.services import activation_service, asr_cn_service, auth_service, chinese_service
from app.services.activation_service import require_active_user

router = APIRouter(prefix="/practice", tags=["practice-chinese"])

# 额度策略：训练类接口（出题/识别/评分/记录/回放）全部要求已激活。
# 素材浏览（boards / materials / materials/{id}）保持公开——未激活用户与审核员
# 需要能看到产品里有什么，否则会被判定「功能无法体验」。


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
async def generate(request: GenerateRequest, _: dict = Depends(require_active_user)):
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
async def create_asr_session(
    _: SessionCreateRequest | None = None,
    user: dict = Depends(require_active_user),
):
    try:
        session_id = await asr_cn_service.run_vosk(asr_cn_service.create_session)
        asr_cn_service.cleanup_sessions()
        return {"session_id": session_id, "sample_rate": asr_cn_service.SAMPLE_RATE}
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc))


class ChunkRequest(BaseModel):
    pcm_base64: str = Field(min_length=16, max_length=140_000)


@router.post("/asr/session/{session_id}/chunk")
async def feed_chunk(session_id: str, request: ChunkRequest, _: dict = Depends(require_active_user)):
    session = asr_cn_service.get_session(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="识别会话不存在或已过期")
    try:
        pcm = base64.b64decode(request.pcm_base64, validate=True)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=400, detail=f"音频数据无法解码：{exc}")
    try:
        partial = await asr_cn_service.run_vosk(session.feed, pcm)
    except ValueError as exc:
        raise HTTPException(status_code=413, detail=str(exc)) from exc
    return {
        "partial": partial,
        "duration_sec": round(session.duration_sec, 2),
        "words": len(session.words),
    }


@router.post("/asr/session/{session_id}/finish")
async def finish_session(session_id: str, _: dict = Depends(require_active_user)):
    session = asr_cn_service.get_session(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="识别会话不存在或已过期")
    result = await asr_cn_service.run_vosk(session.finish)
    if not result["transcript"]:
        result["hint"] = "没有识别到语音内容，请确认麦克风已授权、且音量正常。"
    return result


class TranscribeRequest(BaseModel):
    pcm_base64: str = Field(min_length=16, max_length=14_000_000)


@router.post("/transcribe")
async def transcribe(request: TranscribeRequest, _: dict = Depends(require_active_user)):
    """整段识别（小程序录音文件 / 降级路径）。"""
    try:
        pcm = base64.b64decode(request.pcm_base64, validate=True)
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
async def punctuate(request: PunctuateRequest, _: dict = Depends(require_active_user)):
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
async def evaluate(request: EvaluateRequest, user: dict = Depends(require_active_user)):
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
            user["id"],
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
    user: dict = Depends(require_active_user),
):
    return {"items": chinese_service.list_records(practice_type, limit, user["id"])}


@router.get("/records/{record_id}")
async def record_detail(record_id: str, user: dict = Depends(require_active_user)):
    item = chinese_service.get_record(record_id, user["id"])
    if not item:
        raise HTTPException(status_code=404, detail="记录不存在")
    return item


@router.get("/stats")
async def growth_stats(practice_type: str = Query(default="all"), user: dict = Depends(require_active_user)):
    return chinese_service.stats(practice_type, user["id"])


@router.get("/audio/{filename}")
async def audio_file(
    filename: str,
    request: Request,
    token: str | None = Query(default=None),
):
    """录音回放。

    <audio src> / uni.createInnerAudioContext 播放时不会带 Authorization 头，
    因此这里额外支持 ?token= 查询参数。令牌与登录令牌一致，30 天有效；
    文件名是不可枚举的 UUID，且会校验归属，不存在越权读取。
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

    if not activation_service.get_status(user_id)["activated"]:
        raise HTTPException(status_code=403, detail="NEED_ACTIVATION")

    if "/" in filename or "\\" in filename or not filename.endswith(".wav"):
        raise HTTPException(status_code=400, detail="文件名不合法")
    path = asr_cn_service.AUDIO_DIR / filename
    if not path.exists():
        raise HTTPException(status_code=404, detail="录音不存在")
    # 音频 URL 由本服务生成，文件名必须属于当前用户的记录。
    if not chinese_service.has_audio_for_user(filename, user_id):
        raise HTTPException(status_code=404, detail="录音不存在")
    return FileResponse(path, media_type="audio/wav")


@router.get("/asr/status")
async def asr_status():
    return asr_cn_service.asr_status()
