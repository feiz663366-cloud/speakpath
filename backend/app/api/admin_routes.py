"""运营管理接口：批量生成 / 查询 / 停用激活码。

保护方式：请求头 `X-Admin-Token` 必须等于 .env 里的 `ADMIN_TOKEN`。
未配置 ADMIN_TOKEN 时整个 /admin 前缀禁用（默认禁用，避免线上裸奔）。
"""
from __future__ import annotations

import secrets

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, Field

from app.core.config import settings
from app.services import activation_service, analytics_service

router = APIRouter(prefix="/admin", tags=["admin"])


def _guard(x_admin_token: str = Header(default="", alias="X-Admin-Token")) -> None:
    if not settings.admin_token:
        raise HTTPException(status_code=503, detail="未配置 ADMIN_TOKEN，管理接口已禁用")
    if not secrets.compare_digest(x_admin_token, settings.admin_token):
        raise HTTPException(status_code=401, detail="管理令牌无效")


class GenerateRequest(BaseModel):
    count: int = Field(default=1, ge=1, le=500)
    # 0 = 永久卡
    plan_days: int = Field(default=0, ge=0, le=3650)
    plan_name: str | None = Field(default=None, max_length=32)
    batch: str | None = Field(default=None, max_length=64)
    note: str | None = Field(default=None, max_length=200)
    # 可用范围：p1 / p2 / p3 / p1p2 / p2p3 / p1p3 / p1p2p3；不给＝全量
    scope: str | None = Field(default=None, max_length=16)
    # 统一到期日（季卡），如 2027-04-30 23:59:59；给了就忽略 plan_days
    fixed_expire_at: str | None = Field(default=None, max_length=19)


class RevokeRequest(BaseModel):
    codes: list[str] = Field(min_length=1, max_length=500)


@router.post("/codes/generate")
def generate_codes(request: GenerateRequest, _: None = Depends(_guard)):
    try:
        codes = activation_service.create_codes(
            count=request.count,
            plan_days=request.plan_days,
            plan_name=request.plan_name,
            batch=request.batch,
            note=request.note,
            scope=request.scope,
            fixed_expire_at=request.fixed_expire_at,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {
        "count": len(codes),
        "plan_days": request.plan_days,
        "plan_name": request.plan_name or ("永久卡" if request.plan_days == 0 else f"{request.plan_days} 天卡"),
        "scope": activation_service.normalize_scope(request.scope) or activation_service.SCOPE_ALL,
        "fixed_expire_at": request.fixed_expire_at,
        "codes": codes,
    }


@router.get("/codes")
def list_codes(
    batch: str | None = None,
    status: str | None = None,
    limit: int = 200,
    _: None = Depends(_guard),
):
    return {"items": activation_service.list_codes(batch=batch, status=status, limit=limit)}


@router.get("/codes/stats")
def stats(_: None = Depends(_guard)):
    return activation_service.code_stats()


@router.get("/overview")
def overview(_: None = Depends(_guard)):
    """运营数据看板汇总：打开设备/完成率/7 天复用/激活码/练习记录。"""
    return analytics_service.overview()


@router.post("/codes/revoke")
def revoke(request: RevokeRequest, _: None = Depends(_guard)):
    changed = activation_service.revoke_codes(request.codes)
    return {"revoked": changed}


# ----------------------------------------------------------------------------
# 浏览器名额管理：每个激活码最多绑定 3 个浏览器，客服可查看/解绑
# ----------------------------------------------------------------------------
@router.get("/codes/{code}/browsers")
def code_browsers(code: str, _: None = Depends(_guard)):
    return activation_service.list_code_browsers(code)


@router.post("/codes/{code}/browsers/{browser_id}/unbind")
def unbind_browser(code: str, browser_id: str, _: None = Depends(_guard)):
    removed = activation_service.unbind_code_browser(code, browser_id)
    return {"removed": removed}


@router.post("/codes/{code}/browsers/reset")
def reset_browsers(code: str, _: None = Depends(_guard)):
    removed = activation_service.reset_code_browsers(code)
    return {"removed": removed}
