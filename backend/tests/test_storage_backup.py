"""2 期数据持久化：SQLite 快照备份/恢复。

不依赖真实 Supabase，用临时数据库 + 假 HTTP 响应验证：
1. 首次部署云端 404 → fresh，并尝试创建 bucket；
2. 有快照 → 下载覆盖本地库，旧数据能读出来；
3. sync_now 用 sqlite3 backup 生成的一致性快照上传，不锁业务库；
4. 未配置时全部空操作；
5. 启动时网络失败会抛 RuntimeError（拒绝用空库启动覆盖云端数据）。
"""
from __future__ import annotations

import sqlite3
from pathlib import Path

import httpx
import pytest

from app.core.config import settings
from app.services import storage_backup


def _make_db(path: Path, value: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(path) as conn:
        conn.execute("CREATE TABLE IF NOT EXISTS t (v TEXT)")
        conn.execute("DELETE FROM t")
        conn.execute("INSERT INTO t (v) VALUES (?)", (value,))
        conn.commit()


def _read_db(path: Path) -> str:
    with sqlite3.connect(path) as conn:
        return conn.execute("SELECT v FROM t").fetchone()[0]


@pytest.fixture
def configured(monkeypatch):
    monkeypatch.setattr(settings, "supabase_url", "https://demo.supabase.co")
    monkeypatch.setattr(settings, "supabase_service_key", "service-key")
    monkeypatch.setattr(settings, "storage_bucket", "speakpath-data")
    monkeypatch.setattr(settings, "storage_object", "yanlian.db")


def test_not_configured_is_noop(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "supabase_url", "")
    monkeypatch.setattr(settings, "supabase_service_key", "")
    assert storage_backup.is_configured() is False
    assert storage_backup.restore_on_startup(tmp_path / "x.db") == "skipped"
    assert storage_backup.sync_now(tmp_path / "x.db") is True


def test_restore_fresh_when_cloud_404(configured, tmp_path, monkeypatch):
    calls = []
    def fake_request(method, url, **kwargs):
        calls.append((method, url))
        if method == "GET":
            return httpx.Response(404, text="not found")
        return httpx.Response(200, json={})
    monkeypatch.setattr(storage_backup, "_request", fake_request)
    assert storage_backup.restore_on_startup(tmp_path / "yanlian.db") == "fresh"
    assert any(m == "POST" and url.endswith("/storage/v1/bucket") for m, url in calls)


def test_restore_downloads_snapshot(configured, tmp_path, monkeypatch):
    snap_db = tmp_path / "snap.db"
    _make_db(snap_db, "from-cloud")
    payload = snap_db.read_bytes()
    monkeypatch.setattr(
        storage_backup, "_request",
        lambda method, url, **kw: httpx.Response(200, content=payload),
    )
    dest = tmp_path / "yanlian.db"
    assert storage_backup.restore_on_startup(dest) == "restored"
    assert _read_db(dest) == "from-cloud"


def test_restore_fresh_when_supabase_returns_400_nosuchkey(configured, tmp_path, monkeypatch):
    """Supabase Storage 对缺失对象实际返回 HTTP 400 + statusCode 404，应识别为首次部署。"""
    def fake_request(method, url, **kwargs):
        if method == "GET":
            return httpx.Response(
                400,
                json={"statusCode": "404", "error": "not_found", "message": "Object not found", "code": "NoSuchKey"},
            )
        return httpx.Response(200, json={})
    monkeypatch.setattr(storage_backup, "_request", fake_request)
    assert storage_backup.restore_on_startup(tmp_path / "yanlian.db") == "fresh"


def test_sync_uploads_consistent_snapshot(configured, tmp_path, monkeypatch):
    db = tmp_path / "yanlian.db"
    _make_db(db, "hello")
    captured = {}
    def fake_request(method, url, **kwargs):
        assert method == "PUT"
        assert kw_contains(kwargs, "x-upsert", "true")
        captured["body"] = kwargs["content"]
        return httpx.Response(200, json={"Key": "speakpath-data/yanlian.db"})
    def kw_contains(kwargs, k, v):
        return kwargs.get("headers", {}).get(k) == v
    monkeypatch.setattr(storage_backup, "_request", fake_request)
    assert storage_backup.sync_now(db) is True
    out = tmp_path / "uploaded.db"
    out.write_bytes(captured["body"])
    assert _read_db(out) == "hello"


def test_restore_failure_refuses_to_start(configured, tmp_path, monkeypatch):
    def fake_request(method, url, **kwargs):
        return httpx.Response(503, text="unavailable")
    monkeypatch.setattr(storage_backup, "_request", fake_request)
    monkeypatch.setattr(storage_backup.time, "sleep", lambda _: None)
    with pytest.raises(RuntimeError, match="下载快照返回 503|无法从云端恢复"):
        storage_backup.restore_on_startup(tmp_path / "yanlian.db")
