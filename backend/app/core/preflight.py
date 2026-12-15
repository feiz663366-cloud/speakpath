"""启动自检。

存在的唯一理由：有几类配置错误**在本地永远测不出来**，只会在上线后静默生效。

最典型的是 `APP_ENV`。它是 development 时，后端有 4 处会匿名放行未登录请求
（practice / reading / auth / live 各一处），本地调试很方便；但这个值一旦被带到线上，
任何人不用激活码就能白用全部训练功能，而界面上**完全看不出异常**——不报错、不报警、照常出分。

所以这里做两件事：
  1. 判定为非开发环境 → 关键配置缺失就抛异常，让进程起不来。
     宁可起不来当场发现，也不要上线后默默裸奔。
  2. 判定为开发环境 → 打印醒目警告，把「当前哪些放行是开着的」明写出来。

注意判定用的是 `is_dev_env()` 的白名单逻辑（见 core/config.py），不是 `== "production"`。
"""
from __future__ import annotations

from app.core.config import is_dev_env, settings

# auth_token_secret 的出厂默认值。任何情况下都不允许带进生产。
_DEFAULT_TOKEN_SECRET = "change-me-in-production"


class ConfigError(RuntimeError):
    """配置不满足上线条件。抛出后 uvicorn 启动失败。"""


def _is_local_origin(origin: str) -> bool:
    lowered = origin.lower()
    return any(
        hinted in lowered
        for hinted in ("localhost", "127.0.0.1", "0.0.0.0", "::1", "192.168.", "10.", "172.16.")
    )


def _fail(problems: list[str]) -> None:
    lines = ["", "!" * 68, "[preflight] 生产环境自检未通过，拒绝启动："]
    for index, item in enumerate(problems, start=1):
        lines.append(f"  {index}. {item}")
    lines.append("")
    lines.append("修好 backend/.env 里对应项后重启。若只是想本地调试，把 APP_ENV 改回 development。")
    lines.append("!" * 68)
    message = "\n".join(lines)
    print(message, flush=True)
    raise ConfigError(message)


def _collect_production_problems() -> list[str]:
    """返回生产环境下的阻断级问题列表。空列表代表可以启动。"""
    problems: list[str] = []

    # 开放模式（网页版验证期，免账号）：没有登录/激活链路，也没有跨域请求
    # （页面与接口同源）。所以微信凭证、令牌密钥、FRONTEND_ORIGINS 都不再是上线条件，
    # 只剩「大模型必须可用」和「腾讯云凭证不能半配」这两条硬条件。
    if settings.open_mode:
        if not settings.deepseek_api_key.strip():
            problems.append("DEEPSEEK_API_KEY 为空 → 评分、批改、对话全部不可用")
        tts_id = bool(settings.tencent_secret_id.strip())
        tts_key = bool(settings.tencent_secret_key.strip())
        if tts_id != tts_key:
            problems.append("TENCENT_SECRET_ID / TENCENT_SECRET_KEY 必须同时填写 → 腾讯云 TTS 备用源配置不完整")
        return problems

    if not settings.wechat_app_id.strip():
        problems.append(
            "WECHAT_APP_ID 为空 → 后端无法用 wx.login 的 code 换 openid，登录必然失败"
        )
    if not settings.wechat_app_secret.strip():
        problems.append("WECHAT_APP_SECRET 为空 → 后端无法用 code 换 openid，登录必然失败")

    secret = settings.auth_token_secret.strip()
    if not secret or secret == _DEFAULT_TOKEN_SECRET:
        problems.append(
            "AUTH_TOKEN_SECRET 仍是出厂默认值 → 任何人都能自己签发登录令牌，等于没有鉴权"
        )
    elif len(secret) < 32:
        problems.append(f"AUTH_TOKEN_SECRET 只有 {len(secret)} 字符，太短（建议 64 位十六进制）")

    origins = [item.strip() for item in settings.frontend_origins.split(",") if item.strip()]
    if not origins:
        problems.append("FRONTEND_ORIGINS 为空 → 浏览器端（H5）所有跨域请求会被 CORS 拦掉")
    elif all(_is_local_origin(item) for item in origins):
        problems.append(
            "FRONTEND_ORIGINS 只含本地地址 → 上线后 H5 跨域失败。"
            "小程序端不受 CORS 影响，所以这个问题只有网页版会暴露"
        )

    if not settings.deepseek_api_key.strip():
        problems.append("DEEPSEEK_API_KEY 为空 → 出题、评分点评、对话全部不可用")

    tts_id = bool(settings.tencent_secret_id.strip())
    tts_key = bool(settings.tencent_secret_key.strip())
    if tts_id != tts_key:
        problems.append("TENCENT_SECRET_ID / TENCENT_SECRET_KEY 必须同时填写 → 腾讯云 TTS 备用源配置不完整")
    elif not tts_id:
        print("[preflight] 提醒：腾讯云 TTS 备用源未配置，当前依赖 Edge TTS；部署后必须验证语音可用性", flush=True)

    if not settings.admin_token.strip():
        # 不阻断：管理接口整体禁用，不影响普通用户
        print("[preflight] 提醒：ADMIN_TOKEN 为空，/admin 接口已整体禁用（不影响小程序功能）", flush=True)

    return problems


def _print_development_warnings() -> None:
    for name in ("wechat_app_id", "wechat_app_secret"):
        if not getattr(settings, name).strip():
            print(f"[preflight] 提醒：{name.upper()} 未配置，真机登录无法验证", flush=True)
    if not settings.tencent_secret_id.strip() or not settings.tencent_secret_key.strip():
        print("[preflight] 提醒：腾讯云 TTS 备用源未完整配置，当前依赖 Edge TTS", flush=True)
    print("", flush=True)
    print("=" * 68, flush=True)
    print(
        f"[preflight] 当前 APP_ENV={settings.app_env!r}，按【开发环境】运行。", flush=True
    )
    print("[preflight] 以下放行规则是开着的，上线前必须把 APP_ENV 改成 production：", flush=True)
    print("  1. 未带 Authorization 的请求 → 自动用虚拟身份 dev-local", flush=True)
    print("  2. 未登录也能读写训练记录与朗读记录", flush=True)
    print("  3. 未激活用户不会被 403 NEED_ACTIVATION 拦截", flush=True)
    print("  4. 实时通话 WebSocket 不校验 token", flush=True)
    print(
        "[preflight] 也就是说，现在这套后端如果直接对外，任何人都能免激活使用全部功能。",
        flush=True,
    )
    print("=" * 68, flush=True)
    print("", flush=True)


def run_preflight() -> None:
    """在 lifespan 最开始调用。生产环境配置不全时抛 ConfigError，进程直接起不来。"""
    if is_dev_env():
        _print_development_warnings()
        return

    problems = _collect_production_problems()
    if problems:
        _fail(problems)
    if settings.open_mode:
        print(
            f"[preflight] 开放模式已开启（APP_ENV={settings.app_env!r}, OPEN_MODE=true）："
            "免账号使用全部训练，评分不落库、不保存录音（网页版验证期）",
            flush=True,
        )
        return
    print(f"[preflight] 生产环境自检通过（APP_ENV={settings.app_env!r}）", flush=True)
