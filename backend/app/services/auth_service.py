from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time
import uuid

from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.core.config import is_dev_env, settings
from app.services.http_client import get_client

_bearer = HTTPBearer(auto_error=False)

# 开放模式下匿名请求统一使用的访客身份。不是真实账号，也不落库；
# 仅用于偏好等「带 user_id 的轻量接口」有一个稳定 key 可读写。
WEB_GUEST_ID = "web-guest"


def _b64(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).rstrip(b"=").decode("ascii")


def _unb64(value: str) -> bytes:
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


def issue_token(user_id: str, openid: str) -> str:
    payload = {"sub": user_id, "openid": openid, "exp": int(time.time()) + settings.auth_token_ttl_days * 86400}
    body = _b64(json.dumps(payload, separators=(",", ":")).encode())
    signature = hmac.new(settings.auth_token_secret.encode(), body.encode(), hashlib.sha256).digest()
    return f"{body}.{_b64(signature)}"


def verify_token(token: str) -> dict:
    try:
        body, signature = token.split(".", 1)
        expected = _b64(hmac.new(settings.auth_token_secret.encode(), body.encode(), hashlib.sha256).digest())
        if not hmac.compare_digest(signature, expected):
            raise ValueError("签名无效")
        payload = json.loads(_unb64(body))
        if int(payload.get("exp", 0)) < int(time.time()):
            raise ValueError("登录已过期")
        if not payload.get("sub") or not payload.get("openid"):
            raise ValueError("令牌内容无效")
        return payload
    except (ValueError, KeyError, TypeError, json.JSONDecodeError, base64.binascii.Error) as exc:
        raise ValueError("登录令牌无效") from exc


async def exchange_wechat_code(code: str) -> dict:
    if not settings.wechat_app_id or not settings.wechat_app_secret:
        raise RuntimeError("尚未配置 WECHAT_APP_ID / WECHAT_APP_SECRET")
    response = await get_client().get(
        "https://api.weixin.qq.com/sns/jscode2session",
        params={
            "appid": settings.wechat_app_id,
            "secret": settings.wechat_app_secret,
            "js_code": code,
            "grant_type": "authorization_code",
        },
    )
    response.raise_for_status()
    data = response.json()
    if data.get("errcode") or not data.get("openid"):
        raise ValueError(data.get("errmsg") or "微信登录失败")
    return data


def current_user(credentials: HTTPAuthorizationCredentials | None = Depends(_bearer)) -> dict:
    """统一返回 {"id", "openid"}。

    注意：JWT 载荷里用户 ID 存在 `sub`，而业务代码统一用 `user["id"]` 取值。
    这里必须显式做一次映射，否则真机登录后所有用到 user["id"] 的接口都会 KeyError 500。
    """
    if credentials is None:
        # 网页版验证期（OPEN_MODE）：不要求登录，匿名请求统一按访客身份处理。
        if settings.open_mode:
            return {"id": WEB_GUEST_ID, "openid": WEB_GUEST_ID}
        if is_dev_env():
            return {"id": "dev-local", "openid": "dev-local"}
        raise HTTPException(status_code=401, detail="请先登录")
    try:
        payload = verify_token(credentials.credentials)
    except ValueError as exc:
        # 开放模式下本地可能残留上一种部署的旧令牌（签名密钥不同），
        # 不该因为旧缓存把访客挡在门外：退回访客身份即可。
        if settings.open_mode:
            return {"id": WEB_GUEST_ID, "openid": WEB_GUEST_ID}
        raise HTTPException(status_code=401, detail=str(exc)) from exc
    return {"id": payload["sub"], "openid": payload["openid"]}


def new_user_id() -> str:
    return uuid.uuid4().hex
