"""AI 自由对话（实时通话）的 Vosk 模型目录解析。

线上曾出现「未找到离线识别模型：D:/wb-models/...」：容器里模型下载在
/opt/models，由 VOSK_EN_MODEL_DIR 指定，但旧的 asr_service 只认 VOSK_MODEL_DIR 和本机路径。
"""
from __future__ import annotations

from app.core.config import settings
from app.services import asr_service


def test_resolve_model_dir_uses_vosk_en_model_dir(monkeypatch, tmp_path):
    model_dir = tmp_path / "vosk-model-small-en-us-0.15"
    model_dir.mkdir()
    monkeypatch.setattr(settings, "vosk_model_dir", "")
    monkeypatch.setattr(settings, "vosk_en_model_dir", str(model_dir))
    assert asr_service.resolve_model_dir() == model_dir

    status = asr_service.asr_status()
    assert status["model_ready"] is True


def test_resolve_model_dir_prefers_explicit_vosk_model_dir(monkeypatch, tmp_path):
    legacy = tmp_path / "legacy"
    legacy.mkdir()
    en = tmp_path / "en"
    en.mkdir()
    monkeypatch.setattr(settings, "vosk_model_dir", str(legacy))
    monkeypatch.setattr(settings, "vosk_en_model_dir", str(en))
    assert asr_service.resolve_model_dir() == legacy


def test_asr_status_not_ready_when_model_missing(monkeypatch, tmp_path):
    missing = tmp_path / "nope"
    monkeypatch.setattr(settings, "vosk_model_dir", str(missing))
    monkeypatch.setattr(settings, "vosk_en_model_dir", "")
    status = asr_service.asr_status()
    assert status["model_ready"] is False
