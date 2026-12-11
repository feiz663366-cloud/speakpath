"""激活闸：**不存在任何免费赠送或免费试用**。

产品规则（2026-12-02 拍板）：未激活只能看首页展示内容，所有训练 / 评分 / 记录接口
一律 403 NEED_ACTIVATION。这组断言守三件事：

1. 额度快照对未激活用户恒为 0（前端靠它拦在开始之前）
2. 训练类接口对未激活用户一律 403，且 detail 是前端认得的 NEED_ACTIVATION
3. 三个「判断用」的接口（quota / prefs / status）必须仍然可用——
   否则前端连「你为什么进不去」都问不到
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.main import app
from app.services import ielts_service
from app.services.activation_service import require_active_user
from app.services.auth_service import issue_token
from app.core.config import settings
from starlette.websockets import WebSocketDisconnect

client = TestClient(app)

# 一个不存在于 users 表里的用户 = 从没激活过。令牌签名是真的，只是没有会员记录。
UNACTIVATED = {"Authorization": f"Bearer {issue_token('qa-unactivated', 'qa-openid')}"}

EVALUATE_BODY = {
    "mode": "drill_p1",
    "topic": "Your home",
    "sessions": [],
    "transcript": "This transcript is long enough to pass the length guard.",
    "duration_sec": 40,
    "text_mode": True,
    "save": False,
}


# ------------------------------------------------------------------ 额度

def test_quota_is_zero_without_activation():
    """没有任何免费次数：total 与 left 都是 0，而不是「1 次诊断 + 2 次快练」。"""
    snapshot = ielts_service.quota("qa-unactivated", activated=False)
    assert snapshot["activated"] is False
    assert snapshot["unlimited"] is False
    assert snapshot["mock_total"] == 0
    assert snapshot["mock_left"] == 0
    assert snapshot["drill_total"] == 0
    assert snapshot["drill_left"] == 0


def test_quota_is_unlimited_after_activation():
    snapshot = ielts_service.quota("qa-activated", activated=True)
    assert snapshot["unlimited"] is True


# ------------------------------------------------------------------ 依赖本身

def test_require_active_user_rejects_unactivated():
    with pytest.raises(HTTPException) as exc:
        require_active_user({"id": "qa-unactivated"})
    assert exc.value.status_code == 403
    assert exc.value.detail == "NEED_ACTIVATION"


def test_require_active_user_allows_dev_bypass():
    """本地联调账号（dev-local）不能被自己的闸挡住。"""
    assert require_active_user({"id": "dev-local"})["id"] == "dev-local"


# ------------------------------------------------------------------ 接口层

@pytest.mark.parametrize(
    "method,path,body",
    [
        ("get", "/api/v1/ielts/topics", None),
        ("get", "/api/v1/ielts/topics/places", None),
        ("get", "/api/v1/ielts/vocab", None),
        ("get", "/api/v1/ielts/scripts?mode=drill_p1", None),
        ("post", "/api/v1/ielts/asr/session", {}),
        ("post", "/api/v1/ielts/evaluate", EVALUATE_BODY),
        ("get", "/api/v1/ielts/records", None),
        ("get", "/api/v1/ielts/stats", None),
        ("get", "/api/v1/ielts/records/whatever", None),
    ],
)
def test_ielts_training_endpoints_need_activation(method, path, body):
    kwargs = {"json": body} if body is not None else {}
    response = getattr(client, method)(path, headers=UNACTIVATED, **kwargs)
    assert response.status_code == 403, f"{method} {path} 返回 {response.status_code}"
    assert response.json()["detail"] == "NEED_ACTIVATION"


def test_speech_and_english_endpoints_need_activation():
    assert client.post(
        "/api/v1/speech/synthesize-english",
        json={"text": "hello", "level": "beginner"},
        headers=UNACTIVATED,
    ).status_code == 403
    assert client.post(
        "/api/v1/english/chat",
        json={
            "level": "beginner",
            "mode": "scene",
            "topic": "daily",
            "user_message": "hi",
            "history": [],
            "correction_mode": "after",
        },
        headers=UNACTIVATED,
    ).status_code == 403


def test_decision_endpoints_stay_readable():
    """quota / prefs / status 必须仍可用：前端要靠它们解释「为什么进不去」。"""
    quota = client.get("/api/v1/ielts/quota", headers=UNACTIVATED)
    assert quota.status_code == 200
    assert quota.json()["unlimited"] is False
    assert quota.json()["mock_left"] == 0

    assert client.get("/api/v1/ielts/prefs", headers=UNACTIVATED).status_code == 200
    assert client.get("/api/v1/ielts/status").status_code == 200


def test_dev_local_still_passes_the_gate():
    """开发环境匿名账号（dev-local）能进：否则本地一条接口都调不通。"""
    assert client.get("/api/v1/ielts/topics").status_code == 200


def test_dev_local_activation_status_matches_training_quota():
    """首页身份状态与本地开发训练权限保持一致。"""
    me = client.get("/api/v1/auth/me").json()
    quota = client.get("/api/v1/ielts/quota").json()

    assert me["activated"] is True
    assert me["activation_required"] is False
    assert quota["activated"] is True
    assert quota["unlimited"] is True


def test_live_websocket_rejects_unactivated_authenticated_user(monkeypatch):
    """实时通话 WebSocket 与训练 HTTP 接口执行同一激活权限检查。"""
    monkeypatch.setattr(settings, "app_env", "production")
    monkeypatch.setattr("app.api.live_routes.activation_service.is_active_user", lambda _user_id: False)
    token = issue_token("qa-live-unactivated", "qa-live-openid")

    with pytest.raises(WebSocketDisconnect) as exc:
        with client.websocket_connect(f"/api/v1/english/live?token={token}") as websocket:
            websocket.receive_json()

    assert exc.value.code == 1008
    assert exc.value.reason == "NEED_ACTIVATION"
