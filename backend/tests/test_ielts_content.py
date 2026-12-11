"""报告契约与题库内容自检（纯函数 + 数据文件，不依赖 AI、不依赖网络）。

这一组断言守的是「报告里给出去的东西能不能学」：
下次练习必须可执行（mode + script_id）、示范答案必须过语言与长度两道闸、
题库里考官说的英文本身不能有语法错。

跑法：backend/.venv/Scripts/python.exe -m pytest tests/test_ielts_content.py -q
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.services import ielts_service as ielts
from app.prompts.ielts_assessment import MODE_GUIDANCE, PROMPT_VERSION

TOPICS_PATH = Path(__file__).resolve().parents[1] / "data" / "ielts_topics.json"


def _words(count: int) -> str:
    """造一段指定英文词数的文本（每个词都算一个英文词）。"""
    return " ".join(["well"] * count)


# ------------------------------------------------------------------ next_task 契约

def test_next_task_keeps_mode_and_script_id():
    """「就练这个」要能直接执行：只有文案没有 mode/script_id 时前端只能猜。"""
    payload = ielts.next_task_payload("再录一次同一张卡", "drill_p1", "p1-places-home")
    assert payload == {
        "text": "再录一次同一张卡",
        "mode": "drill_p1",
        "script_id": "p1-places-home",
    }


def test_next_task_mock_falls_back_to_part2_drill():
    """模考是诊断，诊断完必须落回具体一道题，所以推荐 Part 2 快练。"""
    payload = ielts.next_task_payload("把 Part 2 说满", "mock", "p2-places-cafe")
    assert payload["mode"] == "drill_p2"
    assert payload["script_id"] == "p2-places-cafe"


def test_next_task_absent_when_model_gives_nothing():
    assert ielts.next_task_payload("", "drill_p2", "p2-places-cafe") is None
    assert ielts.next_task_payload(None, "drill_p2", None) is None


# ------------------------------------------------------------------ 示范答案两道闸

def test_sample_answer_rejects_chinese():
    """模型写成中文的「示范答案」不是示范，考生没法跟读。"""
    assert ielts._clean_sample_answer("我最喜欢的咖啡馆在学校旁边，我每周去三次。", "drill_p2") is None


def test_sample_answer_rejects_off_length_and_keeps_in_range():
    """同一段 40 词文本：Part 1 合规，Part 2 太短 —— 长度闸必须按 mode 判。"""
    short = _words(40)
    assert ielts._clean_sample_answer(short, "drill_p1") == short
    assert ielts._clean_sample_answer(short, "drill_p2") is None

    long_part2 = _words(150)
    assert ielts._clean_sample_answer(long_part2, "drill_p2") == long_part2
    # 一段 150 词的 Part 1「示范」会教人以为 Part 1 要讲两分钟
    assert ielts._clean_sample_answer(long_part2, "drill_p1") is None


def test_sample_answer_missing_is_none():
    assert ielts._clean_sample_answer(None, "drill_p2") is None
    assert ielts._clean_sample_answer("   ", "drill_p2") is None


# ------------------------------------------------------------------ build_report 串联

def test_assessment_prompt_has_mode_specific_guidance_and_version():
    assert set(MODE_GUIDANCE) >= {"drill_p1", "drill_p2", "drill_p3", "mock"}
    assert "Part 2" in MODE_GUIDANCE["drill_p2"]
    assert "Part 3" in MODE_GUIDANCE["drill_p3"]
    assert PROMPT_VERSION.startswith("ielts-speaking-")

def _assessed(**overrides) -> dict:
    base = {
        "dimensions": [
            {"key": "fc", "band": 6.0, "comment": "连贯", "evidence": []},
            {"key": "lr", "band": 6.0, "comment": "词汇", "evidence": []},
            {"key": "gra", "band": 6.0, "comment": "语法", "evidence": []},
        ],
        "corrections": [],
        "highlights": ["连接词用得自然"],
        "improvements": ["少用 good"],
        "sample_answer": _words(150),
        "next_task": "重录同一题，先说满 100 秒",
    }
    base.update(overrides)
    return base


def test_build_report_exposes_learnable_fields():
    report = ielts.build_report(
        transcript="I go there three times a week.",
        assessed=_assessed(),
        measured={"words": 6},
        mode="drill_p2",
        topic="Describe a place you like to spend time in",
        script_id="p2-places-cafe",
    )
    assert report["highlights"] == ["连接词用得自然"]
    assert report["improvements"] == ["少用 good"]
    assert report["sample_answer"] == _words(150)
    assert report["next_task"]["mode"] == "drill_p2"
    assert report["next_task"]["script_id"] == "p2-places-cafe"
    assert report["topic"] == "Describe a place you like to spend time in"
    assert report["meta"]["prompt_version"] == PROMPT_VERSION


def test_build_report_drops_bad_sample_answer_but_keeps_rest():
    """示范答案不合规只丢这一块，不能连累 highlights / next_task。"""
    report = ielts.build_report(
        transcript="x" * 40,
        assessed=_assessed(sample_answer="这段示范被翻成了中文。"),
        measured={},
        mode="drill_p2",
        topic="t",
        script_id=None,
    )
    assert report["sample_answer"] is None
    assert report["highlights"] == ["连接词用得自然"]
    assert report["next_task"]["text"]


# ------------------------------------------------------------------ 题库内容

def test_topics_cue_cards_are_well_formed():
    """24 张 cue card 的结构契约：Describe 开头、四行提示、最后一行 and explain。"""
    data = json.loads(TOPICS_PATH.read_text(encoding="utf-8"))
    cards = [card for family in data["families"] for card in family["part2"]]
    assert len(cards) == 24
    for card in cards:
        assert card["title"].startswith("Describe "), card["id"]
        assert len(card["cue_card"]) == 4, card["id"]
        assert card["cue_card"][-1].startswith("and explain"), card["id"]


def test_topics_questions_are_well_formed():
    data = json.loads(TOPICS_PATH.read_text(encoding="utf-8"))
    for family in data["families"]:
        for part in ("part1", "part3"):
            for item in family[part]:
                key = "questions" if part == "part1" else "asks"
                assert item[key], item["id"]
                for question in item[key]:
                    assert question.endswith("?"), (item["id"], question)
                    assert "  " not in question, (item["id"], question)


def test_topics_agreement_regression():
    """考官英文必须比考生好。

    历史缺陷：p3-media-news 的第三条是 "Is traditional newspapers likely to disappear?"
    —— 复数主语配单数助动词，而考生会把它当范文语料背。
    """
    raw = TOPICS_PATH.read_text(encoding="utf-8")
    assert "Is traditional newspapers" not in raw
    data = json.loads(raw)
    asks = [q for family in data["families"] for item in family["part3"] for q in item["asks"]]
    assert "Are traditional newspapers likely to disappear?" in asks


# ------------------------------------------------------------------ 题号按 Part 段位解析

def test_find_script_resolves_each_part_and_rejects_cross_part():
    """next_task.script_id 必须是可回放的：Part 1/3 的 id 也要能取到题面。

    历史缺陷：只查 part2，于是 Part 1 报告点「就练这个」必定 404。
    """
    from app.api.ielts_routes import _find_script, load_topics

    topics = load_topics()
    assert _find_script(topics, "p1-places-home", "drill_p1")["questions"]
    assert _find_script(topics, "p2-places-cafe", "drill_p2")["cue_card"]
    assert _find_script(topics, "p2-places-cafe", "mock")["cue_card"]
    assert _find_script(topics, "p3-places-urban", "drill_p3")["asks"]
    # 模式与段位不匹配时必须拒绝，否则会拼出一份空题面
    assert _find_script(topics, "p2-places-cafe", "drill_p1") is None
    assert _find_script(topics, "p1-places-home", "drill_p3") is None
    assert _find_script(topics, "no-such-id", "drill_p2") is None


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(pytest.main([__file__, "-q"]))
