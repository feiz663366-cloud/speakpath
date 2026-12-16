"""启动引导体验码：免费容器重启后 SQLite 重置，固定的「码 + 口令」仍能登录。"""
from __future__ import annotations

import secrets
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.services import activation_service as A
from app.services.chinese_service import DB_PATH


def _make_code() -> str:
    body = "".join(secrets.choice(A.CODE_ALPHABET) for _ in range(A.CODE_BODY_LEN))
    return A.format_code(body)


def _cleanup(code: str, user_id: str) -> None:
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute("DELETE FROM activation_code_browsers WHERE code = ?", (code,))
        conn.execute("DELETE FROM activation_codes WHERE code = ?", (code,))
        conn.execute("DELETE FROM users WHERE id = ?", (user_id,))
        conn.commit()


def test_bootstrap_code_can_login_web_with_pin():
    code = _make_code()
    user_id = ""
    try:
        created = A.ensure_bootstrap_web_code(code, "2468")
        user_id = created["user_id"]
        assert A.code_state(code)["state"] == "ready"

        session = A.login_web(code, "2468")
        assert session["user_id"] == user_id
        assert session["activated"] is True
        assert session["scope"] == ["p1", "p2", "p3"]
        assert session["is_permanent"] is True

        # 重复执行幂等，且口令可被重置成配置值
        A.ensure_bootstrap_web_code(code, "1357")
        assert A.login_web(code, "1357")["user_id"] == user_id
    finally:
        if user_id:
            _cleanup(code, user_id)


def test_bootstrap_code_rejects_bad_format():
    try:
        A.ensure_bootstrap_web_code("bad-code", "2468")
        assert False, "should raise"
    except ValueError:
        pass
