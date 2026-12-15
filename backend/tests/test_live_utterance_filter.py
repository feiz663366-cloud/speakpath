"""实时通话 ASR 定稿过滤：噪声/幻听不能触发 AI 自动回复。"""
from __future__ import annotations

from app.api.live_routes import is_meaningful_utterance


def test_rejects_short_or_filler_noise():
    # 0.2 秒音频即便识别出词也不像完整一句
    assert not is_meaningful_utterance("hello there", 6400)
    assert not is_meaningful_utterance("", 32000)
    assert not is_meaningful_utterance("   ...  ", 32000)
    assert not is_meaningful_utterance("the", 32000)
    assert not is_meaningful_utterance("uh", 32000)
    # 单个词但音频时长不够 0.5 秒
    assert not is_meaningful_utterance("yes", 12000)


def test_accepts_real_speech():
    assert is_meaningful_utterance("I like reading books", 32000)
    assert is_meaningful_utterance("yes", 20000)
    assert is_meaningful_utterance("Actually, I prefer coffee.", 40000)
