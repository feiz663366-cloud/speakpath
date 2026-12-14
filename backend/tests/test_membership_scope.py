"""会员 SKU（可用范围）：7 种组合 × 统一到期日。

产品规则（2026-12-14 拍板）：
  · 有效期统一到 2027-04-30，不按购买日累加
  · 7 个 SKU：p1 / p2 / p3 / p1p2 / p2p3 / p1p3 / p1p2p3
  · 没买的 Part 仍然显示，点进去提示解锁（接口层必须真的拦住）
  · 非雅思功能（对话/日常聊天/听力）不受 scope 限制，仍只看「是否激活」
  · mock（完整模考）跨三个 Part，缺一个就不给，避免半套模考算分失真

这组断言守三件事：
1. scope 写法归一化正确（用户下单时的 SKU 标识可能写成 p1p2，也可能传数组）
2. 两张码叠加取并集，不会把已买的范围冲掉
3. ensure_mode 真的能挡住越界（403 + NEED_SCOPE 前缀），前端据此弹「去激活」
"""
from __future__ import annotations

import sqlite3
import sys
import uuid
from pathlib import Path

import pytest
from fastapi import HTTPException

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.services import activation_service as A
from app.services.chinese_service import DB_PATH


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("p1", "p1"),
        ("p2", "p2"),
        ("p1p2", "p1,p2"),
        ("p2p3", "p2,p3"),
        ("p1p3", "p1,p3"),
        ("p1p2p3", "p1,p2,p3"),
        ("p3p1", "p1,p3"),          # 顺序无关，统一按 p1 p2 p3 排
        ("P1, P2", "p1,p2"),        # 大小写、空格、逗号都容忍
        ("all", "p1,p2,p3"),
        (None, ""),
        ("", ""),
        ("garbage", ""),
    ],
)
def test_normalize_scope(raw, expected):
    assert A.normalize_scope(raw) == expected


def test_merge_scope_takes_union():
    assert A.merge_scope("p1", "p2") == "p1,p2"
    assert A.merge_scope("p1,p2", "p2") == "p1,p2"      # 重复不叠加
    assert A.merge_scope("p1,p3", "p2") == "p1,p2,p3"
    assert A.merge_scope(None, "p1") == "p1"
    assert A.merge_scope("p1", None) == "p1"


def test_has_part():
    assert A.has_part("p1,p2", "p1")
    assert not A.has_part("p1,p2", "p3")
    assert A.has_part("all", "p3")
    assert not A.has_part(None, "p1")


def test_ensure_mode_allows_owned_part():
    user = {"scope": ["p1", "p2"]}
    A.ensure_mode(user, "drill_p1")
    A.ensure_mode(user, "drill_p2")


def test_ensure_mode_blocks_unowned_part_with_scope_detail():
    user = {"scope": ["p1"]}
    with pytest.raises(HTTPException) as exc:
        A.ensure_mode(user, "drill_p2")
    assert exc.value.status_code == 403
    # 前端靠这个前缀区分「去激活解锁」与「请先激活」
    assert exc.value.detail == "NEED_SCOPE:p2"


def test_mock_requires_all_three_parts():
    A.ensure_mode({"scope": ["p1", "p2", "p3"]}, "mock")
    with pytest.raises(HTTPException) as exc:
        A.ensure_mode({"scope": ["p1", "p2"]}, "mock")
    assert exc.value.status_code == 403
    assert exc.value.detail == "NEED_SCOPE:p3"


def _cleanup(user_id: str, codes: list[str]) -> None:
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute("DELETE FROM users WHERE id = ?", (user_id,))
        for code in codes:
            conn.execute("DELETE FROM activation_codes WHERE code = ?", (code,))
        conn.commit()


def test_redeem_merges_scope_and_sets_fixed_expire():
    """P1 码 + P2 码叠加 → 范围并集；到期日取码上的固定日期。"""
    user_id = f"qa-scope-{uuid.uuid4().hex[:8]}"
    codes: list[str] = []
    try:
        (code_p1,) = A.create_codes(1, plan_days=0, note="qa-p1", scope="p1", fixed_expire_at="2027-04-30 23:59:59")
        (code_p2,) = A.create_codes(1, plan_days=0, note="qa-p2", scope="p2", fixed_expire_at="2027-04-30 23:59:59")
        codes = [code_p1, code_p2]

        first = A.redeem(code_p1, user_id, f"qa-openid-{user_id}")
        assert first["scope"] == ["p1"]
        assert first["vip_expire_at"] == "2027-04-30 23:59:59"

        second = A.redeem(code_p2, user_id, f"qa-openid-{user_id}")
        assert second["scope"] == ["p1", "p2"]          # 并集，没把 p1 冲掉
        assert second["vip_expire_at"] == "2027-04-30 23:59:59"   # 固定到期，不累加天数
    finally:
        _cleanup(user_id, codes)


def test_redeem_without_scope_defaults_to_all():
    """历史码 / 手工插入的码没有 scope，按全量发放，保持老行为。"""
    user_id = f"qa-scope-{uuid.uuid4().hex[:8]}"
    codes: list[str] = []
    try:
        (code,) = A.create_codes(1, plan_days=0, note="qa-legacy")
        codes = [code]
        with sqlite3.connect(DB_PATH) as conn:
            conn.execute("UPDATE activation_codes SET scope = NULL WHERE code = ?", (code,))
            conn.commit()
        res = A.redeem(code, user_id, f"qa-openid-{user_id}")
        assert res["scope"] == ["p1", "p2", "p3"]
    finally:
        _cleanup(user_id, codes)
