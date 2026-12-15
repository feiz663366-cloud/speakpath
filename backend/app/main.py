from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from app.core.config import settings
from app.core.preflight import run_preflight
from app.api.routes import router
from app.api.live_routes import router as live_router
from app.api.practice_routes import router as practice_router
from app.api.reading_routes import router as reading_router
from app.api.auth_routes import router as auth_router
from app.api.admin_routes import router as admin_router
from app.api.analytics_routes import router as analytics_router
from app.api.dashboard_page import DASHBOARD_HTML
from app.api.ielts_routes import router as ielts_router
from app.services import activation_service, asr_cn_service, asr_en_service, storage_backup
from app.services.chinese_service import DB_PATH
from app.services.http_client import close_client
from starlette.concurrency import run_in_threadpool


@asynccontextmanager
async def lifespan(app: FastAPI):
    # 配置自检放最前面：生产环境缺关键配置就抛异常，进程起不来。
    # 宁可当场起不来，也不要在「APP_ENV=development」的匿名放行下裸奔上线。
    run_preflight()
    # 2 期持久化：先从云端取回最新数据库快照（若已配置）。配置了但取不到会抛错，
    # 宁可启动失败，也不能用空库启动后再把云端旧数据覆盖掉。
    try:
        restore_state = await run_in_threadpool(storage_backup.restore_on_startup, DB_PATH)
        if restore_state != "skipped":
            print(f"[startup] 云端数据恢复：{restore_state}", flush=True)
    except Exception as exc:  # noqa: BLE001
        print(f"[startup] 云端数据恢复失败：{exc}", flush=True)
        raise
    # 建表（含激活码表与 users.vip_expire_at 补列），幂等操作，放启动阶段一次搞定。
    try:
        activation_service.init_activation_db()
        print("[startup] 数据库就绪（含激活码表）", flush=True)
    except Exception as exc:  # noqa: BLE001
        print(f"[startup] 数据库初始化失败：{exc}", flush=True)
    # 免费容器重启后 SQLite 会重置；固定体验激活码在每次启动时自动补回来，
    # 这样客户打开网址仍能按「输入激活码 + 口令」的流程登录。
    try:
        if settings.bootstrap_code.strip():
            activation_service.ensure_bootstrap_web_code(
                settings.bootstrap_code.strip(), settings.bootstrap_pin
            )
            print("[startup] 引导体验激活码已就绪", flush=True)
    except Exception as exc:  # noqa: BLE001
        print(f"[startup] 引导体验激活码初始化失败：{exc}", flush=True)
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
        from app.services import analytics_service

        analytics_service.init_db()
        print("[startup] 访问统计表已就绪", flush=True)
    except Exception as exc:  # noqa: BLE001
        print(f"[startup] 访问统计表初始化失败：{exc}", flush=True)
    try:
        from app.services import ielts_service

        ielts_service.init_db()
        print("[startup] 雅思记录表已就绪", flush=True)
    except Exception as exc:  # noqa: BLE001
        print(f"[startup] 雅思记录表初始化失败：{exc}", flush=True)
    # 启动阶段的数据变更（建表 / 引导体验码）也立刻同步到云端
    if storage_backup.is_configured():
        await run_in_threadpool(storage_backup.sync_now, DB_PATH)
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


@app.middleware("http")
async def persist_sqlite_after_write(request, call_next):
    """写接口成功后同步 SQLite 快照到云端，客户端收到成功即已持久化。"""
    response = await call_next(request)
    if (
        storage_backup.is_configured()
        and request.method in ("POST", "PUT", "DELETE", "PATCH")
        and request.url.path.startswith(settings.api_prefix)
        and response.status_code < 400
    ):
        await run_in_threadpool(storage_backup.sync_now, DB_PATH)
    return response


app.include_router(router, prefix=settings.api_prefix)
app.include_router(live_router, prefix=settings.api_prefix)
app.include_router(practice_router, prefix=settings.api_prefix)
app.include_router(reading_router, prefix=settings.api_prefix)
app.include_router(auth_router, prefix=settings.api_prefix)
app.include_router(admin_router, prefix=settings.api_prefix)
app.include_router(analytics_router, prefix=settings.api_prefix)
app.include_router(ielts_router, prefix=settings.api_prefix)


@app.get("/healthz")
async def healthz():
    """探活用，不依赖数据库。给隧道 / 容器平台判活。"""
    return {
        "status": "ok",
        "web": (_h5_dir / "index.html").is_file(),
        "open_mode": settings.open_mode,
        "persist": storage_backup.is_configured(),
        "persist_ok": storage_backup.status()["last_error"] is None,
    }


@app.get("/admin-dashboard", response_class=HTMLResponse)
async def admin_dashboard():
    """运营数据看板（单页，输入管理员口令后拉取 /api/v1/admin/overview）。"""
    return HTMLResponse(DASHBOARD_HTML)


# 网页版：把前端构建产物（frontend/dist/build/h5）挂到根路径，一个端口同时给页面和接口。
#
# 为什么这么做：网页版要用 Cloudflare 快速隧道暴露出去，隧道地址每次重启都变。
# 如果页面和接口分居两个域名，每换一次地址就得重新构建前端；同源之后页面跟着
# 访问者自己的地址走，换隧道不用动代码，也彻底没有跨域问题。
#
# 挂载必须在**所有**路由之后（含 /healthz）：Starlette 按注册顺序匹配，`/` 这个
# 挂载点会吞掉后面注册的一切，先注册的先命中才轮不到它抢 /api/v1 和 /healthz。
_h5_dir = Path(__file__).resolve().parents[1] / "h5"
if (_h5_dir / "index.html").is_file():
    app.mount("/", StaticFiles(directory=str(_h5_dir), html=True), name="h5")
else:

    @app.get("/")
    async def root():
        return {"message": "言练 AI API 已启动", "docs": "/docs", "version": "0.4.0"}
