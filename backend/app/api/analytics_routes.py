"""匿名访问/完成事件上报（公开，不要求登录）。"""
from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from app.services import analytics_service

router = APIRouter(prefix="/analytics", tags=["analytics"])


class EventRequest(BaseModel):
    visitor_id: str = Field(min_length=8, max_length=64)
    event: Literal["visit", "complete"] = "visit"


@router.post("/event")
async def track_event(request: EventRequest):
    try:
        return await run_in_threadpool(
            analytics_service.record_event, request.visitor_id, request.event
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
