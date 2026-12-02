"""同一天连练不重复（B1）。

以前选题种子只有「用户 + 日期 + 模式」，同一天练 5 次拿到 5 次同一道题，
「刷题」这件事根本不成立。这里锁三条行为：

1. 同一轮次结果稳定 —— 中途刷新页面不会换题；
2. 同一天相邻轮次不撞题 —— 连练三次拿到三道不同的题；
3. 轮次走满一圈后才回到起点 —— 不能出现「走两步又跳回去」。
"""

import random

import pytest

from app.api import ielts_routes
from app.api.ielts_routes import _pick_card, _rotate


@pytest.fixture(scope="module")
def topics():
    return ielts_routes.load_topics()


def _draw(topics, mode, round_no, seed="u1-2026-12-02"):
    # 种子里刻意不含轮次：轮次只是步长，参与播种就会让「稳定」和「轮换」互相打架
    return _pick_card(topics, mode, None, None, random.Random(seed), round_no)


@pytest.mark.parametrize("mode", ["drill_p1", "drill_p2", "drill_p3"])
def test_same_round_is_stable(topics, mode):
    assert _draw(topics, mode, 3)["id"] == _draw(topics, mode, 3)["id"]


@pytest.mark.parametrize("mode", ["drill_p1", "drill_p2", "drill_p3"])
def test_consecutive_rounds_do_not_repeat(topics, mode):
    ids = [_draw(topics, mode, n)["id"] for n in range(3)]
    assert len(set(ids)) == 3, f"{mode} 同一天连练三次撞题：{ids}"


@pytest.mark.parametrize("mode", ["drill_p1", "drill_p2", "drill_p3"])
def test_rounds_cycle_without_jumping_back(topics, mode):
    # 取一整圈：轮次 n 与 n+1 相邻，走满一圈后才允许回到第一个
    size = len(_candidates(topics, mode))
    ids = [_draw(topics, mode, n)["id"] for n in range(size)]
    assert len(set(ids)) == size, "一圈之内出现了重复"
    assert _draw(topics, mode, size)["id"] == ids[0], "走满一圈没有回到起点"


def _candidates(topics, mode):
    """与 _pick_card 同一口径的候选集，只用来算一圈有多长。"""
    cards = []
    for family in topics.get("families", []):
        bucket = {"drill_p1": "part1", "drill_p2": "part2", "drill_p3": "part3"}[mode]
        cards.extend(family.get(bucket, []))
    return sorted(cards, key=lambda card: str(card.get("id")))


def test_mock_part1_and_part3_rotate(topics):
    """模考的 Part 1 / Part 3 以前写死取 [0]，练三次模考是同一场考三遍。

    每族 p1/p3 各 2 组（题库现状），所以这里只要求「取满一圈内全部不重复」。
    """
    family = topics["families"][0]
    day = "u1-2026-12-02-x"
    for bucket, label in (("part1", "Part 1"), ("part3", "Part 3")):
        items = family[bucket]
        seen = {
            _rotate(items, key=day + f"-{bucket}", round_no=n)["id"]
            for n in range(len(items))
        }
        assert len(seen) == len(items), f"模考 {label} 每一轮都是同一组"
        # 走满一圈回到起点
        assert (
            _rotate(items, key=day + f"-{bucket}", round_no=len(items))["id"]
            == _rotate(items, key=day + f"-{bucket}", round_no=0)["id"]
        )


def test_count_today_starts_at_zero_for_new_user():
    from app.services import ielts_service

    assert ielts_service.count_today("nobody-has-this-id") == 0
