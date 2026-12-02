import base64

from fastapi import APIRouter, Depends, HTTPException, Query, UploadFile, File, Form
from fastapi.responses import Response
from app.schemas.practice import AnalyzeRequest, AnalyzeResponse
from app.schemas.english import (
    EnglishChatRequest, EnglishChatResponse,
    EnglishReviewRequest, EnglishReviewResponse, EnglishTTSRequest,
)
from app.services import activation_service, auth_service
from app.services.ai_service import analyze_answer
from app.services.english_service import english_chat, english_review
from app.services.speech_service import transcribe_english_audio, synthesize_english_audio
from app.services.activation_service import require_active_user
from starlette.concurrency import run_in_threadpool

router = APIRouter()

@router.get("/health")
async def health():
    return {"status": "ok", "service": "yanlian-ai"}

@router.post("/practice/analyze", response_model=AnalyzeResponse)
async def analyze(request: AnalyzeRequest, _: dict = Depends(require_active_user)):
    try:
        result = await analyze_answer(request.practice_type, request.prompt, request.transcript)
        return AnalyzeResponse.model_validate(result)
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=502, detail="AI 分析暂时不可用，请稍后重试") from exc

@router.post("/english/chat", response_model=EnglishChatResponse)
async def english_chat_turn(request: EnglishChatRequest, _: dict = Depends(require_active_user)):
    try:
        result = await english_chat(request)
        return EnglishChatResponse.model_validate(result)
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=502, detail="AI 对话暂时不可用，请稍后重试") from exc

@router.post("/english/review", response_model=EnglishReviewResponse)
async def english_review_report(request: EnglishReviewRequest, _: dict = Depends(require_active_user)):
    try:
        result = await english_review(request)
        return EnglishReviewResponse.model_validate(result)
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=502, detail="口语复盘暂时不可用，请稍后重试") from exc

@router.post("/speech/transcribe-english")
async def transcribe_english(
    file: UploadFile = File(...),
    audio_format: str = Form(default="mp3"),
    _: dict = Depends(require_active_user),
):
    allowed_formats = {"mp3", "wav", "m4a", "aac", "ogg", "silk", "pcm"}
    fmt = audio_format.lower().strip().lstrip(".")
    if fmt not in allowed_formats:
        raise HTTPException(status_code=415, detail="暂不支持该录音格式。")
    content = await file.read()
    if not content:
        raise HTTPException(status_code=400, detail="录音文件为空。")
    if len(content) > 2_200_000:
        raise HTTPException(status_code=413, detail="录音文件过大，请缩短录音后重试。")
    try:
        text = await run_in_threadpool(transcribe_english_audio, content, fmt)
        return {"text": text, "language": "en"}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=502, detail="语音识别失败，请重试或改用文字输入。") from exc


@router.post("/speech/synthesize-english")
async def synthesize_english(request: EnglishTTSRequest, _: dict = Depends(require_active_user)):
    try:
        audio_base64 = await run_in_threadpool(synthesize_english_audio, request.text, request.level)
        return {"audio_base64": audio_base64, "codec": "mp3"}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=502, detail="语音播报暂时不可用，请稍后重试") from exc


@router.get("/speech/tts")
async def synthesize_english_direct(text: str, level: str = "beginner", token: str | None = Query(default=None)):
    """直接返回 MP3 音频流，供小程序 InnerAudioContext 播放。

    为什么需要这个 GET：小程序的音频播放器只能吃 URL，**不能设置请求头**，
    也没法把 POST 的 base64 直接喂进去。所以额外提供一个"把合成结果当文件返回"
    的入口，前端把 `src` 指向它即可，不需要落盘再读。

    权限：和其余语音接口同一口径（必须已激活）。URL 带不了 Authorization 头，
    所以令牌走 `?token=`——没有令牌直接 401，不要留一个匿名可用的 TTS 代理。
    """
    if not token:
        raise HTTPException(status_code=401, detail="请先登录")
    try:
        user_id = auth_service.verify_token(token)["sub"]
    except ValueError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc
    if not activation_service.is_active_user(user_id):
        raise HTTPException(status_code=403, detail="NEED_ACTIVATION")
    if not text:
        raise HTTPException(status_code=400, detail="缺少要朗读的文本")
    try:
        audio_base64 = await run_in_threadpool(synthesize_english_audio, text, level)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=502, detail="语音播报暂时不可用，请稍后重试") from exc
    try:
        audio = base64.b64decode(audio_base64)
    except Exception as exc:
        raise HTTPException(status_code=502, detail="语音数据异常，请稍后重试") from exc
    if not audio:
        raise HTTPException(status_code=502, detail="语音合成没有返回音频")
    return Response(
        content=audio,
        media_type="audio/mpeg",
        headers={"Cache-Control": "public, max-age=3600"},
    )
