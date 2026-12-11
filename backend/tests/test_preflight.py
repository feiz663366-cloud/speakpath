import pytest

from app.core import preflight


@pytest.fixture
def configured(monkeypatch):
    for key, value in {
        "app_env": "production", "wechat_app_id": "wx-test", "wechat_app_secret": "test-secret",
        "auth_token_secret": "a" * 64, "frontend_origins": "https://example.com",
        "deepseek_api_key": "test-key", "tencent_secret_id": "test-id", "tencent_secret_key": "test-key",
    }.items():
        monkeypatch.setattr(preflight.settings, key, value)


def test_production_accepts_complete_configuration(configured):
    assert preflight._collect_production_problems() == []


@pytest.mark.parametrize("key", ["wechat_app_id", "wechat_app_secret", "tencent_secret_id", "tencent_secret_key"])
def test_missing_device_credentials_block_production(configured, monkeypatch, key):
    monkeypatch.setattr(preflight.settings, key, " ")
    with pytest.raises(preflight.ConfigError, match=key.upper()):
        preflight.run_preflight()


def test_development_warns_without_blocking(configured, monkeypatch, capsys):
    monkeypatch.setattr(preflight.settings, "app_env", "development")
    monkeypatch.setattr(preflight.settings, "wechat_app_id", "")
    preflight.run_preflight()
    assert "WECHAT_APP_ID" in capsys.readouterr().out


def test_missing_optional_fallback_does_not_disable_edge_tts(configured, monkeypatch, capsys):
    monkeypatch.setattr(preflight.settings, "tencent_secret_id", "")
    monkeypatch.setattr(preflight.settings, "tencent_secret_key", "")
    preflight.run_preflight()
    assert "Edge TTS" in capsys.readouterr().out
