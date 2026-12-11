"""同义替换词表的契约测试。

数据是从 PDF 解析出来的（2152 对），解析一错就是「教错词」。
这里锁四件事：数据文件完整、只走「基础词 → 更具体说法」一个方向、
功能词永远不出现、报告的字段可序列化。
"""

import json
from pathlib import Path

from app.services import ielts_service, synonyms

DATA = Path(__file__).resolve().parents[1] / "data" / "ielts_synonyms.json"


# ---------------------------------------------------------------- 数据文件


def test_synonym_file_is_complete():
    payload = json.loads(DATA.read_text(encoding="utf-8"))
    pairs = payload["pairs"]
    assert payload["total"] == len(pairs)
    # 低于 1500 说明解析漏了大半（第一版按文本行读只出来 0 对）
    assert len(pairs) >= 1500, len(pairs)
    for pair in pairs[:200]:
        assert pair["a"] and pair["b"] and pair["zh"], pair
        assert not any("\u4e00" <= ch <= "\u9fff" for ch in pair["a"] + pair["b"]), pair


# ---------------------------------------------------------------- 索引


def test_index_only_keeps_basic_to_specific_direction():
    table = synonyms.index()
    assert table, "索引为空，数据文件可能没读到"
    for used, items in table.items():
        assert used in synonyms.BASIC_WORDS, used
        assert items, used
        assert len(items) <= 3, used
        for item in items:
            assert item["alt"].lower() != used, (used, item)


def test_function_words_never_appear():
    """and / but / because / so / like 这类词没有替换价值，出现就是把句子改坏。"""
    for word in ("and", "but", "because", "so", "like", "very", "most", "get", "make"):
        assert word not in synonyms.index(), word


def test_no_inflected_suggestions():
    """建议词不能是 -ed / -ing 变形（make → constructed 那种换进原句不合语法）。"""
    for used, items in synonyms.index().items():
        for item in items:
            alt = item["alt"].lower()
            if alt.endswith(("ed", "ing")):
                assert alt in synonyms.BASIC_WORDS, (used, alt)


def test_blocklisted_alternatives_never_appear():
    """人工判过的错配（use→cultivate、move→travel）不许因为改排序又冒出来。"""
    leaked = []
    for used, items in synonyms.index().items():
        for item in items:
            if item["alt"].lower() in synonyms.ALT_BLOCKLIST:
                leaked.append((used, item["alt"]))
    assert leaked == [], leaked


def test_verb_used_never_suggests_nouns():
    """change → transformation 这种换法要重写整句，不算「换一个词」。"""
    for used, items in synonyms.index().items():
        if used not in synonyms.VERB_USED:
            continue
        for item in items:
            assert not item["alt"].lower().endswith(synonyms.NOUN_SUFFIXES), (used, item["alt"])


# ---------------------------------------------------------------- 提示


def test_hints_find_used_basic_words():
    text = (
        "The biggest problem in my city is traffic. I think the government should "
        "reduce the number of cars, and I want to change my job next year."
    )
    got = {item["used"] for item in synonyms.hints(text, limit=8)}
    assert "problem" in got
    assert "reduce" in got
    assert "change" in got


def test_hints_respect_limit():
    text = " ".join(
        ["The problem is big.", "I want to change it.", "We should reduce noise.",
         "I need help.", "It is hard."]
    )
    assert len(synonyms.hints(text, limit=2)) <= 2


def test_hints_are_ordered_by_first_appearance():
    text = "I want to change my job. The biggest problem is the noise."
    order = [item["used"] for item in synonyms.hints(text)]
    assert order.index("change") < order.index("problem")


def test_hints_ignore_inflected_matches_that_are_different_words():
    # "hardly" 不是 "hard"；"problems" 是 "problem" 的复数，应该命中
    assert not synonyms.hints("I hardly ever cook.")
    assert synonyms.hints("I have two problems with it.")


def test_hints_empty_transcript():
    assert synonyms.hints("") == []
    assert synonyms.hints("   ") == []


def test_speaking_supplement_finds_new_words_without_forging_book_source():
    result = synonyms.hints("I choose a skill to practise and finish the course.")
    by_word = {item["used"]: item for item in result}
    assert {"choose", "skill", "finish"} <= by_word.keys()
    assert "select" in by_word["choose"]["alts"]
    assert all(not item["book"] for item in result if item["src"] == "curated")
    assert not synonyms.hints("The skilful chef is cheerful.")


def test_clean_hints_drops_broken_entries():
    raw = [
        {"used": "reduce", "alts": ["lower"], "zh": "减少"},
        {"used": "城市", "alts": ["urban"], "zh": ""},  # 中文词条
        {"used": "change", "alts": [], "zh": "改变"},  # 没有说法
        {"used": "city", "alts": ["urban"], "zh": "城市"},
    ]
    cleaned = synonyms.clean_hints(raw)
    assert [item["used"] for item in cleaned] == ["reduce", "city"]
    assert all(len(item["alts"]) <= 3 for item in cleaned)


def test_clean_hints_caps_at_four():
    raw = [
        {"used": f"w{i}", "alts": ["alt"], "zh": ""} for i in range(6)
    ]
    assert len(synonyms.clean_hints(raw)) == 4


# ---------------------------------------------------------------- 报告契约


def test_report_carries_vocab_hints():
    transcript = (
        "The biggest problem is traffic in the city centre. I think we should reduce "
        "the number of cars, because it is hard to breathe in the morning."
    )
    assessed = {
        "dimensions": [
            {"key": "fc", "band": 6.0, "comment": "连贯", "evidence": ["The biggest problem is traffic"]},
            {"key": "lr", "band": 6.0, "comment": "词汇", "evidence": ["reduce the number of cars"]},
            {"key": "gra", "band": 6.0, "comment": "语法", "evidence": ["it is hard to breathe"]},
        ],
        "corrections": [],
        "highlights": ["原因清楚"],
        "improvements": ["换更精确的词"],
        "sample_answer": "The main problem is traffic in the city centre. I would reduce the number of cars, because the air is hard to breathe in the morning.",
        "next_task": "再练一次。",
    }
    report = ielts_service.build_report(
        transcript=transcript,
        assessed=assessed,
        measured={"words": 40, "duration_sec": 40},
        mode="drill_p3",
        topic="City life",
        duration_sec=40,
        text_mode=True,
    )
    hints = report["vocab_hints"]
    assert isinstance(hints, list) and hints
    assert {"used", "alts", "zh"} <= set(hints[0])
    json.dumps(report, ensure_ascii=False)  # 必须能落库 / 进 localStorage
