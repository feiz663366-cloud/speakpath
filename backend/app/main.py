from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from app.core.config import settings
from app.api.routes import router
from app.api.live_routes import router as live_router
from app.api.practice_routes import router as practice_router
from app.api.auth_routes import router as auth_router
from app.api.admin_routes import router as admin_router
from app.services import activation_service, asr_cn_service
from app.services.http_client import close_client


@asynccontextmanager
async def lifespan(app: FastAPI):
    # 建表（含激活码表与 users.vip_expire_at 补列），幂等操作，放启动阶段一次搞定。
    try:
        activation_service.init_activation_db()
        print("[startup] 数据库就绪（含激活码表）", flush=True)
    except Exception as exc:  # noqa: BLE001
        print(f"[startup] 数据库初始化失败：{exc}", flush=True)
    # 启动阶段就把中文识别模型加载好。
    # Vosk 的 C++ 层在请求线程中首次初始化不稳定（会直接崩溃），放在这里最安全，
    # 代价只是启动多等 1-3 秒。
    try:
        await asr_cn_service.run_vosk(asr_cn_service.get_model)
        print("[startup] 中文识别模型已就绪", flush=True)
    except Exception as exc:  # noqa: BLE001
        print(f"[startup] 中文模型预热失败（朗读/自由表达将不可用）：{exc}", flush=True)
    yield
    await close_client()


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
app.include_router(auth_router, prefix=settings.api_prefix)
app.include_router(admin_router, prefix=settings.api_prefix)

@app.get("/")
async def root():
    return {"message": "言练 AI API 已启动", "docs": "/docs", "version": "0.4.0"}
