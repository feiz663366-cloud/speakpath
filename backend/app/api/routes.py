from fastapi import APIRouter, HTTPException, UploadFile, File, Form
from app.schemas.practice import AnalyzeRequest, AnalyzeResponse
from app.schemas.english import (
    EnglishChatRequest, EnglishChatResponse,
    EnglishReviewRequest, EnglishReviewResponse, EnglishTTSRequest,
)
from app.services.ai_service import analyze_answer
from app.services.english_service import english_chat, english_review
from app.services.speech_service import transcribe_english_audio, synthesize_english_audio
from starlette.concurrency import run_in_threadpool

router = APIRouter()

@router.get("/health")
async def health():
    return {"status": "ok", "service": "yanlian-ai"}

@router.post("/practice/analyze", response_model=AnalyzeResponse)
async def analyze(request: AnalyzeRequest):
    try:
        result = await analyze_answer(request.practice_type, request.prompt, request.transcript)
        return AnalyzeResponse.model_validate(result)
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=502, detail="AI 分析暂时不可用，请稍后重试") from exc

@router.post("/english/chat", response_model=EnglishChatResponse)
async def english_chat_turn(request: EnglishChatRequest):
    try:
        result = await english_chat(request)
        return EnglishChatResponse.model_validate(result)
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=502, detail="AI 对话暂时不可用，请稍后重试") from exc

@router.post("/english/review", response_model=EnglishReviewResponse)
async def english_review_report(request: EnglishReviewRequest):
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
async def synthesize_english(request: EnglishTTSRequest):
    try:
        audio_base64 = await run_in_threadpool(synthesize_english_audio, request.text, request.level)
        return {"audio_base64": audio_base64, "codec": "mp3"}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=502, detail="语音播报暂时不可用，请稍后重试") from exc
