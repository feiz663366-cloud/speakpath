from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from app.core.config import settings
from app.core.preflight import run_preflight
from app.api.routes import router
from app.api.live_routes import router as live_router
from app.api.practice_routes import router as practice_router
from app.api.reading_routes import router as reading_router
from app.api.auth_routes import router as auth_router
from app.api.admin_routes import router as admin_router
from app.api.ielts_routes import router as ielts_router
from app.services import activation_service, asr_cn_service, asr_en_service
from app.services.http_client import close_client


@asynccontextmanager
async def lifespan(app: FastAPI):
    # 配置自检放最前面：生产环境缺关键配置就抛异常，进程起不来。
    # 宁可当场起不来，也不要在「APP_ENV=development」的匿名放行下裸奔上线。
    run_preflight()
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
    # 英文朗读模型同理。只有模型目录存在才预热，避免没下载模型时每次启动都报错。
    try:
        if asr_en_service.resolve_model_dir().exists():
            await asr_en_service.run_vosk(asr_en_service.get_model)
            print("[startup] 英文朗读模型已就绪", flush=True)
        else:
            print("[startup] 未找到英文朗读模型，英文朗读评分不可用", flush=True)
    except Exception as exc:  # noqa: BLE001
        print(f"[startup] 英文模型预热失败（英文朗读将不可用）：{exc}", flush=True)
    try:
        from app.services import reading_store

        reading_store.init_db()
        print("[startup] 朗读记录表已就绪", flush=True)
    except Exception as exc:  # noqa: BLE001
        print(f"[startup] 朗读记录表初始化失败：{exc}", flush=True)
    try:
        from app.services import ielts_service

        ielts_service.init_db()
        print("[startup] 雅思记录表已就绪", flush=True)
    except Exception as exc:  # noqa: BLE001
        print(f"[startup] 雅思记录表初始化失败：{exc}", flush=True)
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
app.include_router(reading_router, prefix=settings.api_prefix)
app.include_router(auth_router, prefix=settings.api_prefix)
app.include_router(admin_router, prefix=settings.api_prefix)
app.include_router(ielts_router, prefix=settings.api_prefix)

@app.get("/")
async def root():
    return {"message": "言练 AI API 已启动", "docs": "/docs", "version": "0.4.0"}
