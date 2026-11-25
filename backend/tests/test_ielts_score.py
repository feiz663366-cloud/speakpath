"""雅思评分内核自检（不依赖 AI、不依赖模型，纯算法）。

铁律的测试化：客观测量与 band 换算必须是纯函数，任何一次改动都能被这些断言挡住。
跑法：backend/.venv/Scripts/python.exe -m pytest tests/test_ielts_score.py -q
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.services import ielts_service as ielts


EN = (
    "I want to talk about a small coffee shop near my university. "
    "I go there about three times a week, usually in the afternoon."
)


def _words(tokens: list[str], step: float = 0.4, gap_before: dict[int, float] | None = None) -> list[dict]:
    """造词级时间戳。gap_before 指定「第 i 个词前面多停顿多少秒」。"""
    gap_before = gap_before or {}
    out, cursor = [], 0.0
    for index, token in enumerate(tokens):
        cursor += gap_before.get(index, 0.0)
        out.append({"word": token + " ", "start": round(cursor, 2), "end": round(cursor + 0.3, 2)})
        cursor += step
    return out


# ------------------------------------------------------------------ 词数

def test_english_word_count_ignores_chinese():
    assert ielts.count_english_words(EN) == 24
    # 中文不计入英文词数——这是「不能把中文字数当 wpm」的核心
    assert ielts.count_english_words("我今天去了咖啡店") == 0
    assert ielts.has_cjk("我今天去了咖啡店") is True
    assert ielts.has_cjk(EN) is False


def test_english_word_count_handles_hyphen_and_numbers():
    assert ielts.count_english_words("a well-known cafe") == 3
    assert ielts.count_english_words("in 2020 it cost 5 dollars") == 6


# ------------------------------------------------------------------ band 校验

@pytest.mark.parametrize(
    "raw,expected",
    [
        (6.5, 6.5),
        (7, 7.0),
        ("6.5", 6.5),
        (1.0, 1.0),
        (9.0, 9.0),
        (6.7, None),      # 不是 0.5 倍数
        (0.5, None),      # 越界
        (9.5, None),      # 越界
        (True, None),     # bool 要挡住
        (None, None),
        ("abc", None),
        (float("nan"), None),
    ],
)
def test_normalize_band(raw, expected):
    assert ielts.normalize_band(raw) == expected


# ------------------------------------------------------------------ 总分换算

def test_derive_overall_rounds_to_nearest_half():
    """三维均值按最近的 0.5 取整。

    注意：三维时均值永远不可能恰好落在 .25 或 .75（三个 0.5 的倍数之和仍是 0.5 的倍数，
    除以 3 得到的是 1/6 的倍数），所以官方那条「.25 进 .5 / .75 进整分」在三维下不会触发。
    实现仍按该规则写，四维（含发音）接入后才会用到。
    """
    assert ielts.derive_overall({"fc": 6.0, "lr": 6.0, "gra": 6.0})["band"] == 6.0
    assert ielts.derive_overall({"fc": 6.5, "lr": 6.0, "gra": 6.0})["band"] == 6.0  # mean 6.1667
    assert ielts.derive_overall({"fc": 6.5, "lr": 6.5, "gra": 6.0})["band"] == 6.5  # mean 6.3333
    assert ielts.derive_overall({"fc": 7.0, "lr": 6.5, "gra": 6.5})["band"] == 6.5  # mean 6.6667
    assert ielts.derive_overall({"fc": 7.0, "lr": 7.0, "gra": 7.5})["band"] == 7.0  # mean 7.1667


def test_derive_overall_marks_three_dimensions_and_no_pronunciation():
    result = ielts.derive_overall({"fc": 6.0, "lr": 6.0, "gra": 6.0})
    assert result["dimension_count"] == 3
    assert "pronunciation" in result["excludes"]
    assert "估算" in result["rule"]


def test_derive_overall_gap_against_target():
    result = ielts.derive_overall({"fc": 6.0, "lr": 6.0, "gra": 6.0}, target_band=7.5)
    assert result["target_band"] == 7.5
    assert result["gap"] == 1.5


def test_derive_overall_rejects_empty():
    with pytest.raises(ValueError):
        ielts.derive_overall({})


# ------------------------------------------------------------------ 语速与停顿

def test_wpm_uses_voiced_time_not_total_duration():
    tokens = EN.split()
    words = _words(tokens)
    # 实现用的是「有声时长之和」而不是首尾跨度：词与词之间本身有缝，
    # 用跨度算会把缝也算成说话时间。
    voiced = sum(item["end"] - item["start"] for item in words)
    # 总时长刻意给一倍（含大段静音），语速不应被拉低
    stats = ielts.wpm_stats(words, EN, voiced * 2)
    assert stats["wpm_avg"] == round(len(tokens) / voiced * 60)
    assert stats["speech_ratio"] < 0.6


def test_wpm_none_when_no_words():
    stats = ielts.wpm_stats([], "", 10)
    assert stats["words"] == 0
    assert stats["wpm_avg"] is None


def test_wpm_falls_back_to_total_duration_without_timestamps():
    stats = ielts.wpm_stats([], EN, 30)
    assert stats["words"] == 24
    assert stats["wpm_avg"] == round(24 / 30 * 60)
    # 没有时间戳就算不出停顿与有声占比，必须是 None 而不是 0
    assert stats["pause_long_count"] is None
    assert stats["speech_ratio"] is None


def test_sliding_window_gives_min_max_for_long_speech():
    tokens = ["word"] * 80  # 80 词，0.4s 一步 ≈ 32 秒
    words = _words(tokens, step=0.4)
    stats = ielts.wpm_stats(words, " ".join(tokens), words[-1]["end"])
    assert stats["wpm_min_15s"] is not None
    assert stats["wpm_max_15s"] is not None
    assert stats["wpm_min_15s"] <= stats["wpm_max_15s"]


def test_sliding_window_absent_for_short_speech():
    tokens = ["word"] * 3  # 太短，凑不满一个 15s 窗口
    words = _words(tokens)
    stats = ielts.wpm_stats(words, " ".join(tokens), words[-1]["end"])
    assert stats["wpm_min_15s"] is None
    assert stats["wpm_max_15s"] is None


def test_long_pause_counted():
    tokens = EN.split()
    words = _words(tokens, gap_before={10: 2.0})
    stats = ielts.wpm_stats(words, EN, words[-1]["end"])
    assert stats["pause_long_count"] == 1
    assert stats["pause_max_ms"] >= 2000


# ------------------------------------------------------------------ Part 2 分段

def test_part2_gap_markers_only_above_threshold():
    tokens = ["word"] * 20
    words = _words(tokens, gap_before={8: 1.8, 15: 0.6})
    part2 = ielts.part2_stats(words, 40, 120, 45)
    assert part2 is not None
    assert len(part2["gap_markers"]) == 1  # 0.6s 不到 1.5s 门槛
    assert part2["prep_sec_used"] == 45
    assert part2["target_sec"] == 120


def test_part2_returns_none_when_nothing_recorded():
    assert ielts.part2_stats([], 0) is None


# ------------------------------------------------------------------ 证据校验

def test_evidence_must_quote_transcript():
    transcript = "I usually sit by the window and read, or prepare for my exams there."
    assert ielts._evidence_supported("I usually sit by the window", transcript) is True
    # 大小写与空白差异不该误杀真实引文
    assert ielts._evidence_supported("i  USUALLY sit by the window", transcript) is True
    # 编造的引文必须被挡掉
    assert ielts._evidence_supported("the museum was built in 1892", transcript) is False
    # 过短的片段不算证据
    assert ielts._evidence_supported("ok", transcript) is False


def test_validate_dimensions_drops_unsupported_evidence():
    transcript = "I usually sit by the window and read, or prepare for my exams there."
    raw = [
        {
            "key": "fc",
            "band": 6.5,
            "comment": "连贯",
            "evidence": ["I usually sit by the window", "the museum was built in 1892"],
        },
        {"key": "lr", "band": 6.0, "comment": "词汇", "evidence": []},
        {"key": "gra", "band": 7.3, "comment": "语法", "evidence": []},  # 非法 band
    ]
    dimensions, problems = ielts._validate_dimensions(raw, transcript)
    assert len(dimensions) == 2  # gra 被拒
    assert [item["key"] for item in dimensions] == ["fc", "lr"]
    assert dimensions[0]["evidence"] == ["I usually sit by the window"]  # 假引文被删
    assert any("gra" in problem for problem in problems)


def test_validate_dimensions_reports_all_problems():
    _, problems = ielts._validate_dimensions([], "x" * 50)
    assert len(problems) == 3  # 三个维度全缺
