"""全量统计、隔离与旧报告兼容：使用临时库，不修改本地训练记录。"""
import sqlite3
import wave
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.services import ielts_service
from app.services import asr_en_service
from app.services.activation_service import require_active_user


@pytest.fixture
def db(monkeypatch, tmp_path):
    monkeypatch.setattr(ielts_service, "DB_PATH", tmp_path / "ielts.db")
    ielts_service.init_db()
    return ielts_service.DB_PATH


def test_stats_include_more_than_fifty_days_and_only_current_user(db):
    with sqlite3.connect(db) as conn:
        for i in range(75):
            date = (datetime(2026, 1, 1) + timedelta(days=i)).strftime("%Y-%m-%d %H:%M:%S")
            conn.execute(
                "INSERT INTO ielts_records (id, created_at, user_id, mode, band, report) VALUES (?, ?, ?, ?, ?, ?)",
                (str(i), date, "a", "drill_p3", 6.5, "{}"),
            )
        conn.execute(
            "INSERT INTO ielts_records (id, created_at, user_id, mode, band, report) VALUES (?, ?, ?, ?, ?, ?)",
            ("other", "2027-01-01 10:00:00", "b", "mock", 9, "{}"),
        )
        conn.execute(
            "INSERT INTO ielts_records (id, created_at, user_id, mode, band, report) VALUES (?, ?, ?, ?, ?, ?)",
            ("same-day", date, "a", "mock", 7, "{}"),
        )
    assert ielts_service.get_stats("a") == {
        "days_practiced": 75, "total_records": 76, "current_band": 7, "last_mode": "mock",
    }
    assert len(ielts_service.list_records("a", 50)) == 50


def test_empty_stats_do_not_invent_a_band(db):
    assert ielts_service.get_stats("new") == {
        "days_practiced": 0, "total_records": 0, "current_band": None, "last_mode": None,
    }


def test_favorites_are_idempotent_and_isolated_by_user(db):
    ielts_service.set_favorite("a", "drill_p2", "p2-cafe", True)
    ielts_service.set_favorite("a", "drill_p2", "p2-cafe", True)
    ielts_service.set_favorite("b", "drill_p1", "p1-study", True)
    assert ielts_service.list_favorites("a")[0]["script_id"] == "p2-cafe"
    assert len(ielts_service.list_favorites("a")) == 1
    assert len(ielts_service.list_favorites("b")) == 1
    ielts_service.set_favorite("a", "drill_p2", "p2-cafe", False)
    assert ielts_service.list_favorites("a") == []
    assert len(ielts_service.list_favorites("b")) == 1


@pytest.mark.parametrize("stored_mode", [None, "mock"])
def test_detail_restores_authoritative_mode_and_record_metadata(db, stored_mode):
    report = {} if stored_mode is None else {"mode": stored_mode}
    record_id = ielts_service.save_record(
        user_id="a", mode="drill_p1", topic="Home", script_id=None,
        report=report, audio_url=None,
    )
    got = ielts_service.get_record(record_id, "a")
    assert got["mode"] == "drill_p1"
    assert got["id"] == record_id
    assert got["meta"]["synced"] is True
    assert ielts_service.get_record(record_id, "b") is None


def test_stats_route_uses_current_user(db):
    app.dependency_overrides[require_active_user] = lambda: {"id": "new"}
    try:
        response = TestClient(app).get("/api/v1/ielts/stats")
        assert response.status_code == 200
        assert response.json()["total_records"] == 0
    finally:
        app.dependency_overrides.pop(require_active_user, None)


def test_favorite_routes_validate_topics_and_isolate_accounts(db):
    app.dependency_overrides[require_active_user] = lambda: {"id": "a"}
    client = TestClient(app)
    try:
        topics = client.get("/api/v1/ielts/topics")
        assert topics.status_code == 200
        family = topics.json()["families"][0]
        assert family["part1"] and family["part2"] and family["part3"]
        script_id = family["part2"][0]["id"]
        assert client.post(f"/api/v1/ielts/favorites/drill_p2/{script_id}").status_code == 200
        assert client.get("/api/v1/ielts/favorites").json()["items"][0]["script_id"] == script_id
        app.dependency_overrides[require_active_user] = lambda: {"id": "b"}
        assert client.get("/api/v1/ielts/favorites").json()["items"] == []
        app.dependency_overrides[require_active_user] = lambda: {"id": "a"}
        assert client.delete(f"/api/v1/ielts/favorites/drill_p2/{script_id}").status_code == 200
        assert client.get("/api/v1/ielts/favorites").json()["items"] == []
    finally:
        app.dependency_overrides.pop(require_active_user, None)


def test_combined_recording_keeps_part_order_and_pcm(db, monkeypatch, tmp_path):
    monkeypatch.setattr(asr_en_service, "AUDIO_DIR", tmp_path / "audio")
    monkeypatch.setattr(asr_en_service, "_sessions", {
        "part-one": type("Session", (), {"pcm_chunks": [b"\x01\x00", b"\x02\x00"]})(),
        "part-two": type("Session", (), {"pcm_chunks": [b"\x03\x00"]})(),
    })
    audio_id = asr_en_service.save_combined_wav(["part-one", "part-two"])
    assert audio_id
    with wave.open(str(tmp_path / "audio" / f"{audio_id}.wav"), "rb") as wav:
        assert wav.getframerate() == asr_en_service.SAMPLE_RATE
        assert wav.getnchannels() == 1
        assert wav.readframes(3) == b"\x01\x00\x02\x00\x03\x00"
