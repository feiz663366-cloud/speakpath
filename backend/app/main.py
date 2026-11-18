from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from app.core.config import settings
from app.api.routes import router
from app.api.live_routes import router as live_router
from app.api.practice_routes import router as practice_router
from app.services import asr_cn_service


@asynccontextmanager
async def lifespan(app: FastAPI):
    # 启动阶段就把中文识别模型加载好。
    # Vosk 的 C++ 层在请求线程中首次初始化不稳定（会直接崩溃），放在这里最安全，
    # 代价只是启动多等 1-3 秒。
    try:
        await asr_cn_service.run_vosk(asr_cn_service.get_model)
        print("[startup] 中文识别模型已就绪", flush=True)
    except Exception as exc:  # noqa: BLE001
        print(f"[startup] 中文模型预热失败（朗读/自由表达将不可用）：{exc}", flush=True)
    yield


app = FastAPI(title=settings.app_name, version="0.4.0", lifespan=lifespan)
origins = [item.strip() for item in settings.frontend_origins.split(",") if item.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["*"],
)
app.include_router(router, prefix=settings.api_prefix)
app.include_router(live_router, prefix=settings.api_prefix)
app.include_router(practice_router, prefix=settings.api_prefix)

@app.get("/")
async def root():
    return {"message": "言练 AI API 已启动", "docs": "/docs", "version": "0.3.0"}
