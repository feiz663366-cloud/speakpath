"""网页版 1 期验证模式（OPEN_MODE，免账号，方案 1a）。

这组断言守三件事：
1. 开放模式下匿名请求 = 访客身份，训练/题库/评分全部可用且范围是全量；
   同时不往 users 表写访客行。
2. 开放模式下评分照常出报告，但 `save=true` 也不写训练记录、不保存录音。
3. 开放模式的启动自检不要求微信凭证和 FRONTEND_ORIGINS，但没有 DeepSeek Key 仍然拒绝启动。
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest
from fastapi.security import HTTPAuthorizationCredentials
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core import preflight
from app.core.config import settings
from app.main import app
from app.services import activation_service, auth_service, ielts_service
from app.services.activation_service import require_active_user
from app.services.auth_service import WEB_GUEST_ID, current_user

client = TestClient(app)

EVALUATE_BODY = {
    "mode": "drill_p1",
    "topic": "Your home",
    "sessions": [],
    "transcript": "This transcript is long enough to pass the length guard.",
    "duration_sec": 40,
    "text_mode": True,
    "save": True,
}


@pytest.fixture
def open_mode(monkeypatch):
    monkeypatch.setattr(settings, "open_mode", True)
    return settings


# ------------------------------------------------------------------ 身份与权限


def test_anonymous_request_becomes_guest_in_open_mode(open_mode):
    user = current_user(None)
    assert user == {"id": WEB_GUEST_ID, "openid": WEB_GUEST_ID}


def test_stale_token_falls_back_to_guest_in_open_mode(open_mode):
    stale = HTTPAuthorizationCredentials(scheme="Bearer", credentials="not.a-valid-token")
    assert current_user(stale)["id"] == WEB_GUEST_ID


def test_require_active_user_grants_full_scope_in_open_mode(open_mode):
    result = require_active_user({"id": WEB_GUEST_ID})
    assert result["activated"] is True
    assert result["scope"] == ["p1", "p2", "p3"]
    assert activation_service.is_active_user(WEB_GUEST_ID) is True


def test_open_mode_status_endpoint_reports_flag(open_mode):
    body = client.get("/api/v1/ielts/status").json()
    assert body["open_mode"] is True


def test_open_mode_public_endpoints_work_without_token(open_mode):
    me = client.get("/api/v1/auth/me")
    assert me.status_code == 200
    body = me.json()
    assert body["activated"] is True
    assert body["activation_required"] is False
    assert body["scope"] == ["p1", "p2", "p3"]
    assert body["open_mode"] is True

    quota = client.get("/api/v1/ielts/quota")
    assert quota.status_code == 200
    assert quota.json()["activated"] is True
    assert quota.json()["unlimited"] is True
    assert quota.json()["scope"] == ["p1", "p2", "p3"]

    # 训练接口不需要任何 Authorization 头
    assert client.get("/api/v1/ielts/topics").status_code == 200
    assert client.get("/api/v1/ielts/scripts?mode=drill_p1").status_code == 200
    # 音频接口也不再 401/403（文件不存在是 404，说明已过门禁）
    assert client.get("/api/v1/ielts/audio/no-such-file.wav").status_code == 404


def test_open_mode_evaluate_returns_report_without_persisting(open_mode, monkeypatch):
    async def fake_assess(**kwargs):
        return {
            "dimensions": [
                {"key": "fc", "band": 6.5, "source": "assessed", "comment": "ok"},
                {"key": "lr", "band": 6.5, "source": "assessed", "comment": "ok"},
                {"key": "gra", "band": 6.5, "source": "assessed", "comment": "ok"},
            ],
            "corrections": [],
            "highlights": [],
            "improvements": [],
            "sample_answer": None,
        }

    called = {"save": False, "audio": False}

    def fake_save(**kwargs):
        called["save"] = True
        return "should-not-happen"

    def fake_audio(*args, **kwargs):
        called["audio"] = True
        return "should-not-happen"

    monkeypatch.setattr(ielts_service, "assess_dimensions", fake_assess)
    monkeypatch.setattr(ielts_service, "save_record", fake_save)
    monkeypatch.setattr(ielts_service, "init_db", lambda: None)
    from app.services import asr_en_service

    monkeypatch.setattr(asr_en_service, "save_combined_wav", fake_audio)

    response = client.post("/api/v1/ielts/evaluate", json=EVALUATE_BODY)
    assert response.status_code == 200
    body = response.json()
    assert body["report"]["overall"]["band"] == 6.5
    assert body["report"]["meta"]["band_estimated"] is True
    assert body["report"]["pronunciation"]["status"] == "unavailable"
    assert body["record_id"] is None
    assert called == {"save": False, "audio": False}


def test_open_mode_live_websocket_no_longer_requires_login(open_mode):
    with TestClient(app).websocket_connect("/api/v1/english/live?mode=scene&topic=daily&level=beginner") as ws:
        ready = ws.receive_json()
        assert ready["type"] == "ready"


# ------------------------------------------------------------------ 启动自检


def test_open_mode_preflight_does_not_require_wechat_or_origins(monkeypatch):
    for key, value in {
        "app_env": "production",
        "open_mode": True,
        "wechat_app_id": "",
        "wechat_app_secret": "",
        "auth_token_secret": "change-me-in-production",
        "frontend_origins": "http://localhost:5173",
        "deepseek_api_key": "test-key",
        "tencent_secret_id": "",
        "tencent_secret_key": "",
    }.items():
        monkeypatch.setattr(preflight.settings, key, value)
    assert preflight._collect_production_problems() == []


def test_open_mode_preflight_still_requires_deepseek_key(monkeypatch):
    for key, value in {
        "app_env": "production",
        "open_mode": True,
        "deepseek_api_key": "",
        "tencent_secret_id": "only-id",
        "tencent_secret_key": "",
    }.items():
        monkeypatch.setattr(preflight.settings, key, value)
    with pytest.raises(preflight.ConfigError, match="DEEPSEEK_API_KEY"):
        preflight.run_preflight()
