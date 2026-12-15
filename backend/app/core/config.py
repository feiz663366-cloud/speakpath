from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

# backend/ 目录的绝对路径。用绝对路径定位 .env，避免从其它目录启动 uvicorn 时读不到配置。
BACKEND_DIR = Path(__file__).resolve().parents[2]

# 被视为「开发环境」的取值。只在这个集合里才允许匿名放行。
# 刻意采用「白名单判定」：拿一个不在集合里的值（哪怕是拼错的 `prod`）会落到「非开发」分支，
# 也就是门禁照样把关。反过来若写成 `== "production"`，拼错就会把门禁全关掉。
DEV_ENV_NAMES = frozenset({"development", "dev", "test"})


def is_dev_env(value: str | None = None) -> bool:
    """当前是否为开发环境。

    调用方不传参时读全局 settings，便于运行时（测试里改环境变量）也拿到最新值。
    """
    raw = settings.app_env if value is None else value
    return (raw or "").strip().lower() in DEV_ENV_NAMES


class Settings(BaseSettings):
    app_name: str = "Yanlian AI API"
    app_env: str = "development"
    # 网页版验证期（1 期 HF Spaces，方案 1a）：免账号开放全部训练功能。
    # 打开后：匿名请求以访客身份放行、全部 Part 可用、评分不落库也不保存录音。
    # 只在部署容器里通过环境变量 OPEN_MODE=true 开启，本地开发保持 false。
    open_mode: bool = False
    # 免费容器（如 Render）没有持久磁盘，重启后激活码库会被清空。
    # 设一个固定体验激活码，启动时自动写入：客户打开网址输「码 + 口令」即可进入。
    # 格式形如 YL-XXXX-XXXX-XXXX；留空则不做引导。
    bootstrap_code: str = ""
    bootstrap_pin: str = "2468"

    # 2 期数据持久化：把 SQLite 快照同步到 Supabase 免费存储（无需绑卡）。
    # 免费容器重启/休眠会清空本地磁盘，启动时先从云端取回最新快照，
    # 每次写接口成功后把快照传回云端（同对象覆盖，不占多份空间）。
    supabase_url: str = ""
    supabase_service_key: str = ""
    storage_bucket: str = "speakpath-data"
    storage_object: str = "yanlian.db"
    wechat_app_id: str = ""
    wechat_app_secret: str = ""
    auth_token_secret: str = "change-me-in-production"
    auth_token_ttl_days: int = 30
    # 管理接口口令（批量生成激活码用）。留空则 /admin 接口整体禁用。
    admin_token: str = ""
    api_prefix: str = "/api/v1"
    # 5174 为 5173 被占用时 vite 自动顺延的端口，一并放行避免本地联调跨域失败。
    frontend_origins: str = (
        "http://localhost:5173,http://127.0.0.1:5173,"
        "http://localhost:5174,http://127.0.0.1:5174"
    )

    deepseek_api_key: str = ""
    deepseek_base_url: str = "https://api.deepseek.com"
    deepseek_model: str = "deepseek-chat"

    tencent_secret_id: str = ""
    tencent_secret_key: str = ""
    tencent_region: str = "ap-guangzhou"
    tencent_tts_voice_type: int = 402001

    # 实时通话的语音识别引擎：vosk（本地离线，默认）/ browser（前端识别）/ tencent（云端，待接入）
    asr_provider: str = "vosk"
    # 留空则使用 backend/models/vosk-model-small-en-us-0.15
    vosk_model_dir: str = ""
    # 中文识别模型（朗读/自由表达训练用）。Vosk 不支持非 ASCII 路径，必须放纯英文目录
    vosk_cn_model_dir: str = "D:/wb-models/vosk-model-small-cn-0.22"
    # 英文朗读评分模型。留空则依次尝试 D:/wb-models 与 backend/models
    vosk_en_model_dir: str = ""

    model_config = SettingsConfigDict(
        env_file=str(BACKEND_DIR / ".env"), extra="ignore", case_sensitive=False
    )

settings = Settings()
