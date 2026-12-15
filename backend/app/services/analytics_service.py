"""2 期数据看板：匿名访问/完成事件 + 运营汇总。

只记录判断「有没有人真的在用」需要的匿名事实：
  · 打开次数（按设备 visitor_id 去重，不存 IP、不存指纹）
  · 是否完成过一次练习（出分报告）
  · 按北京时间的每日活跃设备数（算 7 天复用率）
配合已有的激活码/用户/记录表，给管理员看完成率、复用率与练习量。
"""
from __future__ import annotations

import re
import sqlite3

from app.services.chinese_service import DB_PATH, _db_lock, _now

_VISITOR_RE = re.compile(r"^[A-Za-z0-9_-]{8,64}$")
EVENTS = ("visit", "complete")


def init_db() -> None:
    with _db_lock, sqlite3.connect(DB_PATH) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS analytics_visitors (
                visitor_id TEXT PRIMARY KEY,
                first_seen TEXT NOT NULL,
                last_seen TEXT NOT NULL,
                visits INTEGER NOT NULL DEFAULT 1,
                completed INTEGER NOT NULL DEFAULT 0,
                completed_at TEXT
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS analytics_daily_visits (
                day TEXT NOT NULL,
                visitor_id TEXT NOT NULL,
                PRIMARY KEY (day, visitor_id)
            )
            """
        )
        conn.execute("CREATE INDEX IF NOT EXISTS idx_analytics_daily_day ON analytics_daily_visits(day)")
        conn.commit()


def record_event(visitor_id: str, event: str = "visit") -> dict:
    """记录一次打开或完成事件。visitor_id 由前端本地生成，不含个人信息。"""
    vid = (visitor_id or "").strip()
    if not _VISITOR_RE.match(vid):
        raise ValueError("visitor_id 格式不合法")
    if event not in EVENTS:
        raise ValueError("event 只能是 visit 或 complete")
    init_db()
    now = _now()
    day = now[:10]
    with _db_lock, sqlite3.connect(DB_PATH) as conn:
        row = conn.execute(
            "SELECT completed FROM analytics_visitors WHERE visitor_id = ?", (vid,)
        ).fetchone()
        if not row:
            conn.execute(
                "INSERT INTO analytics_visitors"
                " (visitor_id, first_seen, last_seen, visits, completed, completed_at)"
                " VALUES (?, ?, ?, 1, ?, ?)",
                (vid, now, now, 1 if event == "complete" else 0, now if event == "complete" else None),
            )
        else:
            if event == "complete":
                conn.execute(
                    "UPDATE analytics_visitors SET last_seen = ?, visits = visits + 1,"
                    " completed = 1, completed_at = COALESCE(completed_at, ?)"
                    " WHERE visitor_id = ?",
                    (now, now, vid),
                )
            else:
                conn.execute(
                    "UPDATE analytics_visitors SET last_seen = ?, visits = visits + 1"
                    " WHERE visitor_id = ?",
                    (now, vid),
                )
        conn.execute(
            "INSERT OR IGNORE INTO analytics_daily_visits(day, visitor_id) VALUES (?, ?)",
            (day, vid),
        )
        conn.commit()
    return {"ok": True, "event": event}


def _last_days(count: int = 7) -> list[str]:
    """返回含今天在内的最近 N 天日期（YYYY-MM-DD），按时间正序。"""
    from datetime import datetime, timedelta

    try:
        today = datetime.strptime(_now()[:10], "%Y-%m-%d")
    except ValueError:
        today = datetime.now()
    return [(today - timedelta(days=offset)).strftime("%Y-%m-%d") for offset in range(count - 1, -1, -1)]


def overview() -> dict:
    """管理员数据看板汇总。所有数据来自本地库（已由 Snapshots 持久化）。"""
    init_db()
    from app.services import activation_service, ielts_service
    from app.services.chinese_service import init_db as init_base_db

    init_base_db()
    try:
        ielts_service.init_db()
    except Exception:  # noqa: BLE001
        pass
    days = _last_days(7)
    since_7 = f"{days[0]} 00:00:00"
    today = days[-1]
    with _db_lock, sqlite3.connect(DB_PATH) as conn:
        visitors_total = conn.execute("SELECT COUNT(*) FROM analytics_visitors").fetchone()[0]
        completed_total = conn.execute(
            "SELECT COUNT(*) FROM analytics_visitors WHERE completed = 1"
        ).fetchone()[0]
        returning = conn.execute(
            "SELECT COUNT(*) FROM (SELECT visitor_id FROM analytics_daily_visits"
            " GROUP BY visitor_id HAVING COUNT(DISTINCT day) >= 2)"
        ).fetchone()[0]
        visit_days = {
            row[0]: row[1]
            for row in conn.execute(
                "SELECT day, COUNT(*) FROM analytics_daily_visits WHERE day >= ? GROUP BY day",
                (days[0],),
            ).fetchall()
        }
        record_days = {
            row[0]: row[1]
            for row in conn.execute(
                "SELECT substr(created_at, 1, 10) AS d, COUNT(*) FROM ielts_records"
                " WHERE substr(created_at, 1, 10) >= ? GROUP BY d",
                (days[0],),
            ).fetchall()
        }
        records_total, records_today, records_7d, avg_band, practicing_users = conn.execute(
            "SELECT COUNT(*),"
            " COALESCE(SUM(CASE WHEN substr(created_at,1,10) = ? THEN 1 ELSE 0 END), 0),"
            " COALESCE(SUM(CASE WHEN created_at >= ? THEN 1 ELSE 0 END), 0),"
            " AVG(band),"
            " COUNT(DISTINCT user_id)"
            " FROM ielts_records",
            (today, since_7),
        ).fetchone()
        users_total = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
    try:
        codes = activation_service.code_stats()
    except Exception:  # noqa: BLE001
        codes = {"unused": 0, "used": 0, "revoked": 0, "total": 0, "activated_users": 0}
    daily = [
        {
            "day": day,
            "visitors": int(visit_days.get(day, 0)),
            "records": int(record_days.get(day, 0)),
        }
        for day in days
    ]
    return {
        "generated_at": _now(),
        "visitors": {
            "total": visitors_total,
            "completed": completed_total,
            "completion_rate": round(completed_total / visitors_total, 4) if visitors_total else 0,
            "returning": returning,
            "return_rate_7d": round(returning / visitors_total, 4) if visitors_total else 0,
        },
        "codes": codes,
        "users": {"total": users_total, "activated": codes.get("activated_users", 0)},
        "records": {
            "total": records_total,
            "today": int(records_today or 0),
            "last_7d": int(records_7d or 0),
            "avg_band": round(float(avg_band), 2) if avg_band is not None else None,
            "practicing_users": practicing_users,
        },
        "daily": daily,
        "note": "主动问价人数为线下微信/私聊人工记录，系统无法自动统计。",
    }
