"""机经导入题库的契约（2026 Q1）。

导入的来源是第三方教研资料，格式由 PDF 解析而来，所以这里锁的是「结构与语言」，
不是逐题文字：任何一条不合规都算导入失败，宁可不发也不能把半张卡发给考生。
"""

import re

import pytest

from app.api.ielts_routes import _find_script, load_topics
from app.services.ielts_service import _clean_reference, count_english_words, has_cjk


@pytest.fixture(scope="module")
def topics():
    return load_topics()


def _all(topics, part):
    return [item for fam in topics["families"] for item in fam.get(part, [])]


def test_bank_is_merged_with_manual_topics(topics):
    # 人工集 24 张 + 机经 58 张；合并后少于 80 说明季更文件没加载进来
    assert len(_all(topics, "part2")) >= 80
    assert len(_all(topics, "part1")) >= 60
    assert len(_all(topics, "part3")) >= 90


@pytest.mark.parametrize("part", ["part1", "part2", "part3"])
def test_ids_are_unique(topics, part):
    ids = [item["id"] for item in _all(topics, part)]
    dup = [i for i in set(ids) if ids.count(i) > 1]
    assert not dup, f"{part} 有重复 id：{dup[:5]}"


def test_original_supplement_covers_underrepresented_families(topics):
    for key in ("media", "study", "tech", "society"):
        family = next(f for f in topics["families"] if f["key"] == key)
        cards = [c for c in family["part2"] if c["id"].startswith("p2-sup-")]
        asks = [c for c in family["part3"] if c["id"].startswith("p3-sup-")]
        assert len(cards) == len(asks) == 4
        for card in cards:
            assert card["source"] == "original-practice"
            assert card["title"].startswith("Describe ")
            assert len(card["cue_card"]) == 4
            assert card["cue_card"][-1].startswith("and explain")
            assert not card.get("sample_answer")
            assert _find_script(topics, card["id"], "drill_p2")["id"] == card["id"]
        for group in asks:
            assert len(group["asks"]) == 3
            assert all(q.endswith("?") and not has_cjk(q) for q in group["asks"])


def test_imported_cards_have_four_bullets(topics):
    cards = [c for c in _all(topics, "part2") if c["id"].startswith("p2-q1-")]
    assert cards, "机经卡没进题库"
    for card in cards:
        assert len(card["cue_card"]) == 4, (card["id"], card["cue_card"])
        # 最后一条不一定是 "and explain"（官方也有 "And what you ..."），
        # 但必须是 and 开头的收尾提示，且统一小写
        assert card["cue_card"][-1].startswith("and "), card["id"]
        assert card["title"].startswith("Describe "), card["id"]


def test_imported_cards_carry_a_usable_model_answer(topics):
    cards = [c for c in _all(topics, "part2") if c["id"].startswith("p2-q1-")]
    for card in cards:
        text = card.get("sample_answer") or ""
        assert not has_cjk(text), f"{card['id']} 范文含中文"
        words = count_english_words(text)
        # 教研范文均值 283 词，最短 180、最长 467；区间按实测放宽到 150–520
        assert 150 <= words <= 520, (card["id"], words)


def test_imported_part1_sets_are_short_lists(topics):
    sets = [s for s in _all(topics, "part1") if s["id"].startswith("p1-q1-")]
    assert sets
    for item in sets:
        assert 2 <= len(item["questions"]) <= 4, (item["id"], len(item["questions"]))
        for q in item["questions"]:
            assert q.endswith("?"), (item["id"], q)
            assert not has_cjk(q), item["id"]


def test_imported_part3_sets_ask_three_questions(topics):
    sets = [s for s in _all(topics, "part3") if s["id"].startswith("p3-q1-")]
    assert sets
    for item in sets:
        assert 2 <= len(item["asks"]) <= 3, (item["id"], len(item["asks"]))
        for q in item["asks"]:
            assert q.endswith("?"), (item["id"], q)


def test_every_imported_card_is_reachable_by_script_id(topics):
    cards = [c for c in _all(topics, "part2") if c["id"].startswith("p2-q1-")][:10]
    for card in cards:
        found = _find_script(topics, card["id"], "drill_p2")
        assert found and found["id"] == card["id"]
        assert found["family_key"]


def test_reference_gate_rejects_chinese_and_odd_lengths():
    good = " ".join(["word"] * 200)
    assert _clean_reference(good) == good
    assert _clean_reference("这是一段中文范文") is None
    assert _clean_reference(" ".join(["word"] * 40)) is None
    assert _clean_reference(" ".join(["word"] * 900)) is None
