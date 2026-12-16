"""激活码浏览器名额：最多 3 个不同浏览器；列表记录、拦截、清数据认回与管理员解绑。"""
from __future__ import annotations

import sqlite3

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.core.config import settings
from app.main import app
from app.services import activation_service as A
from app.services.chinese_service import DB_PATH

client = TestClient(app)


def _new_code() -> str:
    return A.create_codes(1, plan_days=0, plan_name="浏览器名额测试", scope="p1p2p3")[0]


def _cleanup(code: str) -> None:
    uid, _ = A.derive_web_identity(code)
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute("DELETE FROM activation_code_browsers WHERE code = ?", (code,))
        conn.execute("DELETE FROM activation_codes WHERE code = ?", (code,))
        conn.execute("DELETE FROM users WHERE id = ?", (uid,))
        conn.commit()


def _login(code: str, browser_id: str, hint: str | None = None):
    return A.login_web(code, "1234", browser_id=browser_id, browser_hint=hint, user_agent="TestPhone UA")


def test_max_three_browsers_and_fourth_is_blocked():
    code = _new_code()
    try:
        first = A.activate_web(
            code, "1234", browser_id="browser_00000001", browser_hint="hint-1", user_agent="iPhone Safari"
        )
        assert first["browsers_used"] == 1
        # 同一浏览器反复登录只刷新 last_seen，不占新名额
        _login(code, "browser_00000001", "hint-1")
        _login(code, "browser_00000001", "hint-1")
        assert _login(code, "browser_00000002", "hint-2")["browsers_used"] == 2
        assert _login(code, "browser_00000003", "hint-3")["browsers_used"] == 3

        with pytest.raises(HTTPException) as exc:
            _login(code, "browser_00000004", "hint-4")
        assert exc.value.status_code == 403
        assert "3 个浏览器" in exc.value.detail

        # check 阶段也会提前拦截未绑定的第四浏览器，已绑定浏览器正常
        with pytest.raises(HTTPException) as exc2:
            A.code_state(code, browser_id="browser_00000004", browser_hint="hint-4")
        assert exc2.value.status_code == 403
        ok = A.code_state(code, browser_id="browser_00000002", browser_hint="hint-2")
        assert ok["state"] == "ready"
        assert ok["browser_bound"] is True
        assert ok["browsers_used"] == 3
        assert ok["max_browsers"] == 3

        listing = A.list_code_browsers(code)
        assert listing["count"] == 3
        assert listing["max_browsers"] == 3
        ids = {item["browser_id"] for item in listing["browsers"]}
        assert ids == {"browser_00000001", "browser_00000002", "browser_00000003"}
        assert all("iPhone" not in item["fingerprint"] for item in listing["browsers"])
    finally:
        _cleanup(code)


def test_cleared_storage_can_recover_same_browser_by_fingerprint():
    code = _new_code()
    try:
        A.activate_web(code, "1234", browser_id="browser_old_0001", browser_hint="same-browser-hint")
        # 清了站点数据：本地 ID 变了，但指纹一致 → 认作同一个浏览器，不占新名额
        result = _login(code, "browser_new_0001", "same-browser-hint")
        assert result["browsers_used"] == 1
        listing = A.list_code_browsers(code)
        assert listing["count"] == 1
        assert listing["browsers"][0]["browser_id"] == "browser_new_0001"
        # 再换另一个指纹的新浏览器，才占第二个名额
        assert _login(code, "browser_other_02", "different-hint")["browsers_used"] == 2
    finally:
        _cleanup(code)


def test_admin_can_unbind_one_or_reset_all_browsers():
    code = _new_code()
    try:
        A.activate_web(code, "1234", browser_id="browser_00000011", browser_hint="h1")
        _login(code, "browser_00000012", "h2")
        _login(code, "browser_00000013", "h3")
        with pytest.raises(HTTPException):
            _login(code, "browser_00000014", "h4")

        assert A.unbind_code_browser(code, "browser_00000012") == 1
        assert A.list_code_browsers(code)["count"] == 2
        assert _login(code, "browser_00000014", "h4")["browsers_used"] == 3

        assert A.reset_code_browsers(code) == 3
        assert A.list_code_browsers(code)["count"] == 0
        assert _login(code, "browser_00000015", "h5")["browsers_used"] == 1
    finally:
        _cleanup(code)


def test_http_endpoints_record_and_block_fourth_browser(monkeypatch):
    code = _new_code()
    try:
        r = client.post(
            "/api/v1/auth/code/activate",
            json={"code": code, "pin": "1234", "browser_id": "http_browser_01", "browser_hint": "hh1"},
        )
        assert r.status_code == 200
        for bid, hint in (("http_browser_02", "hh2"), ("http_browser_03", "hh3")):
            r = client.post(
                "/api/v1/auth/code/login",
                json={"code": code, "pin": "1234", "browser_id": bid, "browser_hint": hint},
            )
            assert r.status_code == 200
        r = client.post(
            "/api/v1/auth/code/login",
            json={"code": code, "pin": "1234", "browser_id": "http_browser_04", "browser_hint": "hh4"},
        )
        assert r.status_code == 403
        assert "3 个浏览器" in r.json()["detail"]

        r = client.get(
            "/api/v1/auth/code/check",
            params={"code": code, "browser_id": "http_browser_04", "browser_hint": "hh4"},
        )
        assert r.status_code == 403
        r = client.get(
            "/api/v1/auth/code/check",
            params={"code": code, "browser_id": "http_browser_01", "browser_hint": "hh1"},
        )
        assert r.status_code == 200
        assert r.json()["browser_bound"] is True
        assert r.json()["browsers_used"] == 3
    finally:
        _cleanup(code)


def test_admin_browser_endpoints_require_token(monkeypatch):
    code = _new_code()
    try:
        monkeypatch.setattr(settings, "admin_token", "tok-browsers")
        assert client.get(f"/api/v1/admin/codes/{code}/browsers").status_code == 401
        r = client.get(f"/api/v1/admin/codes/{code}/browsers", headers={"X-Admin-Token": "tok-browsers"})
        assert r.status_code == 200
        assert r.json()["count"] == 0
    finally:
        _cleanup(code)
