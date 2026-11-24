"""朗读评分规则自检（不依赖 AI、不依赖模型，纯算法）。

跑法：backend/.venv/Scripts/python.exe -m pytest tests/test_reading_score.py -q
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.services import reading_service as rs


ZH = "早上六点，城市还没醒。街角的早餐铺先亮起了灯，热气从锅里升起来，慢慢散开。"


def _words(text: str, start: float = 0.0, step: float = 0.35, pause: float = 0.0) -> list[dict]:
    words, cursor = [], start
    for ch in text:
        words.append({"word": ch, "start": round(cursor, 2), "end": round(cursor + step, 2)})
        cursor += step + pause
    return words


def test_perfect_read_scores_high():
    words = _words(ZH)
    report = rs.evaluate_reading("zh", ZH, ZH, words, duration_sec=len(words) * 0.35)
    dims = {d["key"]: d for d in report["dimensions"]}
    assert dims["accuracy"]["score"] == 100, dims["accuracy"]
    assert dims["completeness"]["score"] == 100, dims["completeness"]
    assert dims["fluency"]["source"] == "measured"
    assert report["total"] >= 90, report["total"]


def test_half_read_cuts_completeness_only():
    half = ZH[: len(ZH) // 2]
    report = rs.evaluate_reading("zh", ZH, half, _words(half), duration_sec=len(half) * 0.35)
    dims = {d["key"]: d for d in report["dimensions"]}
    # 只读了一半：完整度掉到 50 附近，准确度仍是满分（读出来的都对）
    assert 45 <= dims["completeness"]["score"] <= 55, dims["completeness"]
    assert dims["accuracy"]["score"] >= 95, dims["accuracy"]


def test_small_error_rate_is_absorbed_by_engine_tolerance():
    """7% 以内的识别误差算引擎噪声，不打分。

    这是**有意为之**：Vosk small 模型在安静环境下本身就有约 7% 的字错率，
    如果按原始精确率直接打分，用户每次都会看到 93 分上下，分不出好坏。
    所以 93% 记为满分线，低于它才进入扣分段。
    """
    noisy = ZH.replace("早餐铺", "早餐谱").replace("热气", "热器")
    raw = rs.align_reading("zh", ZH, noisy)["accuracy"]
    assert raw > 0.93, raw
    report = rs.evaluate_reading("zh", ZH, noisy, _words(noisy), duration_sec=len(noisy) * 0.35)
    assert {d["key"]: d for d in report["dimensions"]}["accuracy"]["score"] == 100


def test_heavy_errors_cut_accuracy():
    """错到 12% 以上（超出引擎噪声）就必须掉准确度。"""
    wrong = list(ZH)
    for index in (3, 8, 12, 18, 24, 30):
        wrong[index] = "錯"
    wrong_text = "".join(wrong)
    raw = rs.align_reading("zh", ZH, wrong_text)["accuracy"]
    assert raw < 0.90, raw
    report = rs.evaluate_reading("zh", ZH, wrong_text, _words(wrong_text), duration_sec=len(wrong_text) * 0.35)
    dims = {d["key"]: d for d in report["dimensions"]}
    assert dims["accuracy"]["score"] < 100, dims["accuracy"]
    assert dims["completeness"]["score"] == 100, dims["completeness"]
    kinds = {e["type"] for e in report["alignment"]["errors"]}
    assert "wrong" in kinds, report["alignment"]["errors"]


def test_pronunciation_is_never_scored():
    report = rs.evaluate_reading("zh", ZH, ZH, _words(ZH), duration_sec=10)
    pron = {d["key"]: d for d in report["dimensions"]}["pronunciation"]
    assert pron["score"] is None
    assert pron["source"] == "unavailable"


def test_no_timestamps_degrades_fluency_honestly():
    report = rs.evaluate_reading("zh", ZH, ZH, [], duration_sec=12)
    dims = {d["key"]: d for d in report["dimensions"]}
    assert report["stats"]["available"] is False
    assert dims["fluency"]["source"] == "partial"
    assert "仅有语速" in dims["fluency"]["note"]


def test_pace_scoring_is_interval_not_monotonic():
    # 太快和太慢都要掉分，不能"读得越快越高分"
    fast, _ = rs._pace_score("zh", 420)
    ideal, _ = rs._pace_score("zh", 230)
    slow, _ = rs._pace_score("zh", 60)
    assert ideal > fast and ideal > slow, (fast, ideal, slow)


def test_english_tokenisation_and_pace_band():
    ref = "The city wakes up slowly. A small shop opens its door before sunrise."
    report = rs.evaluate_reading("en", ref, ref, [], duration_sec=8)
    dims = {d["key"]: d for d in report["dimensions"]}
    assert dims["accuracy"]["score"] == 100, dims["accuracy"]
    assert dims["completeness"]["score"] == 100
    ideal, _ = rs._pace_score("en", 150)
    too_fast, _ = rs._pace_score("en", 260)
    assert ideal > too_fast


def test_empty_transcript_does_not_crash():
    report = rs.evaluate_reading("zh", ZH, "", [], duration_sec=0)
    assert report["total"] >= 0
    assert report["alignment"]["spoken_count"] == 0


def test_passage_hash_is_stable_and_body_sensitive():
    from app.services import reading_store as store

    assert store.passage_hash("abc") == store.passage_hash("  abc\n")
    assert store.passage_hash("abc") != store.passage_hash("abd")
