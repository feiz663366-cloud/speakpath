"""答题骨架的契约测试。

骨架是教学内容，错一处就是教错一批人。这里锁三件事：
1. 分类：题库里真实出现的问句必须落到对的类；
2. 闸门：含中文 / 步数不对 / 范例过长一律丢弃（前端拿 None 就不渲染）；
3. 只给快练：模考报告不许出现骨架。
"""

import json

import pytest

from app.services import answer_frames, ielts_service


# ---------------------------------------------------------------- 分类

P1_CASES = [
    ("How often do you exercise?", "habit"),
    ("Do you usually cook at home?", "habit"),
    ("Have you ever been to a live concert?", "experience"),
    ("When did you last take a long trip?", "experience"),
    ("Has your hometown changed much in recent years?", "change"),
    ("Do you think it's important to learn a second language?", "opinion"),
    ("Why do you like living in your city?", "opinion"),
    ("Do you like reading?", "preference"),
    ("What kind of music do you listen to?", "preference"),
    ("Where do you live?", "description"),
    ("What do you do for work?", "description"),
]

P3_CASES = [
    ("How has technology changed the way we work?", "change"),
    ("How have schools changed compared with the past?", "change"),
    ("What changes have there been in education over the past decade?", "change"),
    ("Some people think online learning will replace schools. Do you agree?", "evaluate_view"),
    ("To what extent do you agree that children should learn music?", "evaluate_view"),
    ("What do you think about this view?", "evaluate_view"),
    ("What are the differences between jobs now and in the past?", "compare"),
    ("How do young people's hobbies differ from their parents'?", "compare"),
    ("Do you think people will read fewer books in the future?", "predict"),
    ("Is traditional newspapers likely to disappear?", "predict"),
    ("How important is it for schools to teach art?", "evaluate"),
    ("What should governments do about traffic in big cities?", "evaluate"),
    ("Which is better, electric bicycles or ordinary bicycles?", "compare"),
    ("What are the advantages and disadvantages of working from home?", "evaluate"),
    ("Why do some people prefer to live alone?", "opinion_reason"),
    ("Do you think children should be allowed to choose their own subjects?", "opinion_reason"),
]


@pytest.mark.parametrize("question,expected", P1_CASES)
def test_p1_classification(question, expected):
    assert answer_frames.classify("drill_p1", question) == expected, question


@pytest.mark.parametrize("question,expected", P3_CASES)
def test_p3_classification(question, expected):
    assert answer_frames.classify("drill_p3", question) == expected, question


def test_unknown_question_falls_back_to_part_default():
    assert answer_frames.classify("drill_p1", "") == "description"
    assert answer_frames.classify("drill_p3", "") == "opinion_reason"
    # 题库里确实有这种不像问句的短题面（Part 3 的追问有时是一个短语）
    assert answer_frames.classify("drill_p3", "Technology and children") == "opinion_reason"


# ---------------------------------------------------------------- 骨架内容


@pytest.mark.parametrize("mode", ["drill_p1", "drill_p3"])
def test_every_frame_passes_its_own_gate(mode):
    """每一类都必须能过闸——否则会出现「用户抽到某一类就没有骨架」。"""
    for frame in answer_frames.FRAMES[mode]:
        cleaned = answer_frames.clean_frame({**frame, "question": "q"}, mode)
        assert cleaned is not None, frame["key"]
        assert len(cleaned["steps"]) == 3, frame["key"]
        assert cleaned["trap"], f"{frame['key']} 缺常见错误提示"


@pytest.mark.parametrize("mode", ["drill_p1", "drill_p3"])
def test_frame_examples_are_english_and_right_length(mode):
    low, high = answer_frames.EXAMPLE_WORDS[mode]
    for frame in answer_frames.FRAMES[mode]:
        words = answer_frames._count_words(frame["example"])
        assert low <= words <= high, (frame["key"], words)
        assert not answer_frames._has_cjk(frame["example"]), frame["key"]


def test_english_templates_have_no_space_before_punctuation():
    """模板是给人照着说的，`It's ___ , just ___` 里的空格会被读成一处停顿。"""
    for mode in ("drill_p1", "drill_p3"):
        for frame in answer_frames.FRAMES[mode]:
            cleaned = answer_frames.clean_frame({**frame, "question": "q"}, mode)
            for step in cleaned["steps"]:
                assert " ," not in step["en"], (frame["key"], step["en"])
            assert " ." not in cleaned["example"], frame["key"]


def test_build_frame_echoes_the_question_that_was_asked():
    frame = answer_frames.build_frame("drill_p1", ["Where do you live?", "Do you like it?"])
    assert frame["key"] == "description"
    assert frame["question"] == "Where do you live?"
    # 用第一题定「答题姿态」，不是第二题
    frame2 = answer_frames.build_frame("drill_p1", ["How often do you cook?", "Where do you cook?"])
    assert frame2["key"] == "habit"


def test_build_frame_is_off_for_mock_and_p2():
    assert answer_frames.build_frame("mock", ["Where do you live?"]) is None
    assert answer_frames.build_frame("drill_p2", ["Describe a park"]) is None
    assert answer_frames.build_frame("drill_p1", []) is None


# ---------------------------------------------------------------- 闸门


def _base_frame():
    return {
        "key": "description",
        "name_cn": "描述类",
        "name_en": "Description",
        "question": "Where do you live?",
        "steps": [
            {"cn": "直接给答案", "en": "It's ___ , just ___."},
            {"cn": "补一个细节", "en": "It's about ___ , and it takes ___ to get there."},
            {"cn": "一句评价", "en": "I go there ___ , mainly because ___."},
        ],
        "example": "It's a small flat on the fifth floor, just outside the city centre, and it takes me twenty minutes to get to work.",
        "trap": "别只说 It's nice。",
    }


def test_gate_rejects_chinese_example():
    frame = _base_frame()
    frame["example"] = "It's a small flat，就在市中心外面，走路二十分钟。"
    assert answer_frames.clean_frame(frame, "drill_p1") is None


def test_gate_rejects_chinese_in_english_step():
    frame = _base_frame()
    frame["steps"][0]["en"] = "It's ___ , 就在市中心。"
    assert answer_frames.clean_frame(frame, "drill_p1") is None


def test_gate_requires_exactly_three_steps():
    frame = _base_frame()
    frame["steps"] = frame["steps"][:2]
    assert answer_frames.clean_frame(frame, "drill_p1") is None


def test_gate_rejects_overlong_example():
    frame = _base_frame()
    frame["example"] = " ".join(["word"] * 200)
    assert answer_frames.clean_frame(frame, "drill_p1") is None


def test_gate_rejects_too_short_example():
    frame = _base_frame()
    frame["example"] = "It's a flat."
    assert answer_frames.clean_frame(frame, "drill_p1") is None


# ---------------------------------------------------------------- 报告契约


def _report(mode: str, frame):
    transcript = (
        "I live in a small flat near the river. It is about sixty square metres, "
        "and I usually walk to work in the morning. I like it because the light is good."
    )
    assessed = {
        "dimensions": [
            {"key": "fc", "band": 6.0, "comment": "连贯", "evidence": ["I live in a small flat"]},
            {"key": "lr", "band": 6.0, "comment": "词汇", "evidence": ["about sixty square metres"]},
            {"key": "gra", "band": 6.0, "comment": "语法", "evidence": ["I usually walk to work"]},
        ],
        "corrections": [],
        "highlights": ["细节具体"],
        "improvements": ["补一句原因"],
        "sample_answer": "I live in a flat near the river, about sixty square metres. I usually walk to work, which takes twenty minutes, and I like it because the light is good.",
        "next_task": "再练一次描述类问题。",
    }
    return ielts_service.build_report(
        transcript=transcript,
        assessed=assessed,
        measured={"words": 30, "duration_sec": 40},
        mode=mode,
        topic="Your home",
        duration_sec=40,
        text_mode=True,
        answer_frame=frame,
    )


def test_report_carries_frame_for_drill_p1():
    frame = answer_frames.build_frame("drill_p1", ["Where do you live?"])
    report = _report("drill_p1", frame)
    assert report["answer_frame"]["key"] == "description"
    assert report["answer_frame"]["question"] == "Where do you live?"
    assert len(report["answer_frame"]["steps"]) == 3


def test_report_has_no_frame_for_mock_even_if_one_is_passed():
    frame = answer_frames.build_frame("drill_p1", ["Where do you live?"])
    report = _report("mock", frame)
    assert report["answer_frame"] is None


def test_report_has_no_frame_for_p2():
    report = _report("drill_p2", None)
    assert report["answer_frame"] is None


def test_report_frame_survives_json_roundtrip():
    """报告要落库、要进 localStorage，骨架必须是纯 JSON 可序列化的。"""
    report = _report("drill_p1", answer_frames.build_frame("drill_p1", ["Do you like your home?"]))
    dumped = json.dumps(report, ensure_ascii=False)
    assert json.loads(dumped)["answer_frame"]["key"] == "preference"
