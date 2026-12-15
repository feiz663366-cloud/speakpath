"""运营数据看板：匿名访问/完成埋点、概览指标、管理员接口与看板页面。"""
from __future__ import annotations

import sqlite3
import uuid
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from app.core.config import settings
from app.main import app
from app.services import analytics_service
from app.services.chinese_service import DB_PATH

client = TestClient(app)


def _uid() -> str:
    return "qa_" + uuid.uuid4().hex[:12]


def _cleanup(visitor_id: str) -> None:
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute("DELETE FROM analytics_visitors WHERE visitor_id = ?", (visitor_id,))
        conn.execute("DELETE FROM analytics_daily_visits WHERE visitor_id = ?", (visitor_id,))
        conn.commit()


def test_visit_and_complete_update_overview():
    vid = _uid()
    analytics_service.init_db()
    before = analytics_service.overview()
    try:
        analytics_service.record_event(vid, "visit")
        mid = analytics_service.overview()
        assert mid["visitors"]["total"] == before["visitors"]["total"] + 1
        assert mid["visitors"]["completed"] == before["visitors"]["completed"]

        analytics_service.record_event(vid, "complete")
        after = analytics_service.overview()
        assert after["visitors"]["completed"] == before["visitors"]["completed"] + 1
        # 同一个 visitor 多次打开不重复计数
        analytics_service.record_event(vid, "visit")
        again = analytics_service.overview()
        assert again["visitors"]["total"] == after["visitors"]["total"]
    finally:
        _cleanup(vid)


def test_returning_visitor_counts_in_return_rate():
    vid = _uid()
    analytics_service.init_db()
    try:
        analytics_service.record_event(vid, "visit")
        yesterday = (datetime.now() - timedelta(days=1)).strftime("%Y-%m-%d")
        with sqlite3.connect(DB_PATH) as conn:
            conn.execute(
                "INSERT OR IGNORE INTO analytics_daily_visits(day, visitor_id) VALUES (?, ?)",
                (yesterday, vid),
            )
            conn.commit()
        data = analytics_service.overview()
        assert data["visitors"]["returning"] >= 1
        assert 0 <= data["visitors"]["return_rate_7d"] <= 1
        assert len(data["daily"]) == 7
        assert data["daily"][-1]["day"] == datetime.now().strftime("%Y-%m-%d")
    finally:
        _cleanup(vid)


def test_event_endpoint_validates_visitor_id():
    assert client.post("/api/v1/analytics/event", json={"visitor_id": "short", "event": "visit"}).status_code == 422
    vid = _uid()
    try:
        r = client.post("/api/v1/analytics/event", json={"visitor_id": vid, "event": "visit"})
        assert r.status_code == 200
        assert r.json()["ok"] is True
    finally:
        _cleanup(vid)


def test_admin_overview_requires_admin_token(monkeypatch):
    monkeypatch.setattr(settings, "admin_token", "")
    assert client.get("/api/v1/admin/overview").status_code == 503
    monkeypatch.setattr(settings, "admin_token", "test-admin-token")
    assert client.get("/api/v1/admin/overview").status_code == 401
    r = client.get("/api/v1/admin/overview", headers={"X-Admin-Token": "test-admin-token"})
    assert r.status_code == 200
    body = r.json()
    for key in ("visitors", "codes", "users", "records", "daily", "note"):
        assert key in body
    assert body["visitors"]["total"] >= 0
    assert body["codes"]["total"] >= 0


def test_dashboard_page_is_public_html():
    r = client.get("/admin-dashboard")
    assert r.status_code == 200
    assert "text/html" in r.headers["content-type"]
    assert "运营数据看板" in r.text
