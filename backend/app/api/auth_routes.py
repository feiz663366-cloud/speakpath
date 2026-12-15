from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.core.config import settings
from app.services import activation_service, auth_service, chinese_service
from app.services.auth_service import current_user

router = APIRouter(prefix="/auth", tags=["auth"])


class WechatLoginRequest(BaseModel):
    code: str = Field(min_length=1, max_length=512)


class ActivateRequest(BaseModel):
    code: str = Field(min_length=1, max_length=64)


class CodeLoginRequest(BaseModel):
    """网页版登录：码 + 口令。口令单独传，不拼进 code 里，避免日志里连带记录。"""

    code: str = Field(min_length=1, max_length=64)
    pin: str = Field(min_length=1, max_length=16)


@router.post("/wechat/login")
async def wechat_login(request: WechatLoginRequest):
    try:
        session = await auth_service.exchange_wechat_code(request.code.strip())
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=401, detail="微信登录失败，请重试") from exc

    user = chinese_service.upsert_user(session["openid"], session.get("unionid"))
    status = activation_service.get_status(user["id"])
    return {
        "access_token": auth_service.issue_token(user["id"], user["openid"]),
        "token_type": "bearer",
        "expires_in": settings.auth_token_ttl_days * 86400,
        "user": {"id": user["id"], "created_at": user["created_at"], **status},
    }


@router.get("/me")
async def me(user: dict = Depends(current_user)):
    """当前用户信息 + 激活状态。前端进首页调一次，决定显示训练入口还是激活引导。"""
    if settings.open_mode:
        # 开放模式：没有账号体系，不往 users 表写访客行；直接返回全量可用状态。
        return {
            "id": user["id"],
            **activation_service.open_mode_status(),
            "activation_required": False,
            "open_mode": True,
        }
    activation_service.ensure_user_row(user["id"], user.get("openid", ""))
    status = activation_service.get_status(user["id"])
    # 本地开发匿名身份通过训练权限闸供 H5 联调；向首页状态接口返回相同
    # 的有效激活态，避免首页显示激活拦截而训练接口实际放行。
    status["activated"] = activation_service.is_active_user(user["id"])
    return {
        "id": user["id"],
        **status,
        # 前端据此决定文案；不做任何购买引导，只提示输入激活码
        "activation_required": not status["activated"],
        "open_mode": False,
    }


@router.post("/activate")
async def activate(request: ActivateRequest, user: dict = Depends(current_user)):
    """兑换激活码。失败原因用 4xx + detail 返回，前端直接展示 detail。"""
    return activation_service.redeem(request.code, user["id"], user.get("openid", ""))


# ----------------------------------------------------------------------------
# 网页版（H5）：激活码即账号
#
# 为什么不复用 /wechat/login：网页版没有 openid，wx.login 拿不到 code，
# 而网页版用户又必须能「换手机后回到同一个账号」。所以身份锚点从「微信」
# 换成「他手里那张码」，口令作第二因素。
# ----------------------------------------------------------------------------
@router.get("/code/check")
async def code_check(code: str):
    """输入码之后先问一句：这张码是「首次」还是「已设过口令」。

    前端据此决定下一步显示「设置口令」还是「输入口令」，少一次试错。
    """
    return activation_service.code_state(code)


@router.post("/code/activate")
async def code_activate(request: CodeLoginRequest):
    """首次激活：设置口令并绑定账号。返回的 token 与小程序登录完全同构。"""
    result = activation_service.activate_web(request.code, request.pin)
    return {
        "access_token": auth_service.issue_token(result["user_id"], result["openid"]),
        "token_type": "bearer",
        "expires_in": settings.auth_token_ttl_days * 86400,
        "user": {
            "id": result["user_id"],
            "plan_name": result.get("plan_name"),
            "activated": result["activated"],
            "vip_expire_at": result["vip_expire_at"],
            "is_permanent": result["is_permanent"],
            "days_left": result["days_left"],
        },
    }


@router.post("/code/login")
async def code_login(request: CodeLoginRequest):
    result = activation_service.login_web(request.code, request.pin)
    return {
        "access_token": auth_service.issue_token(result["user_id"], result["openid"]),
        "token_type": "bearer",
        "expires_in": settings.auth_token_ttl_days * 86400,
        "user": {
            "id": result["user_id"],
            "activated": result["activated"],
            "vip_expire_at": result["vip_expire_at"],
            "is_permanent": result["is_permanent"],
            "days_left": result["days_left"],
        },
    }
