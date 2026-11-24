"""朗读记录存取（SQLite）。

为什么单独建一张表而不复用 practice_records
--------------------------------------------
1. 朗读记录的核心字段是**原文**（reference）与**错读明细**，pass 与 free 表达的
   prompt/board 语义完全不同，塞进同一张表会让两类查询都得靠 practice_type 过滤，
   索引选择性极差；
2. 朗读是唯一会因为「同一篇文章读第二遍」而产生对比需求的模块，
   需要 (user_id, passage_hash) 索引来取「这篇我最好成绩」；
3. 录音归属校验必须能一次查到，不能依赖别的服务。

表结构与 practice_records 保持同样的字段命名习惯，便于将来合并统计。
"""
from __future__ import annotations

import json
import sqlite3
import threading
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[2]
DATA_DIR = BACKEND_DIR / "data"
DB_PATH = DATA_DIR / "yanlian.db"

CST = timezone(timedelta(hours=8))
_db_lock = threading.Lock()


def _now() -> str:
    return datetime.now(CST).strftime("%Y-%m-%d %H:%M:%S")


def init_db() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    with _db_lock, sqlite3.connect(DB_PATH) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS reading_records (
                id TEXT PRIMARY KEY,
                created_at TEXT NOT NULL,
                user_id TEXT,
                language TEXT NOT NULL,
                title TEXT,
                passage TEXT,
                passage_hash TEXT,
                level TEXT,
                topic TEXT,
                word_count INTEGER,
                transcript TEXT,
                duration_sec REAL,
                total_score INTEGER,
                accuracy INTEGER,
                fluency INTEGER,
                completeness INTEGER,
                report TEXT,
                review TEXT,
                audio_url TEXT
            )
            """
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_reading_user_created "
            "ON reading_records(user_id, created_at DESC)"
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_reading_passage "
            "ON reading_records(user_id, passage_hash, total_score DESC)"
        )
        conn.commit()


def save_reading(
    *,
    user_id: str | None,
    language: str,
    passage: dict,
    transcript: str,
    report: dict,
    review: dict | None = None,
    audio_url: str | None = None,
) -> str:
    init_db()
    record_id = uuid.uuid4().hex[:12]
    dims = {d["key"]: d for d in report.get("dimensions", [])}
    body = str(passage.get("body") or "")

    def _score(key: str) -> int | None:
        value = (dims.get(key) or {}).get("score")
        return int(value) if isinstance(value, int) else None

    with _db_lock, sqlite3.connect(DB_PATH) as conn:
        conn.execute(
            """
            INSERT INTO reading_records
              (id, created_at, user_id, language, title, passage, passage_hash, level,
               topic, word_count, transcript, duration_sec, total_score, accuracy,
               fluency, completeness, report, review, audio_url)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            """,
            (
                record_id,
                _now(),
                user_id,
                language,
                str(passage.get("title") or ""),
                body,
                passage_hash(body),
                str(passage.get("level") or ""),
                str(passage.get("topic") or ""),
                int(passage.get("word_count") or 0),
                transcript,
                float((report.get("stats") or {}).get("duration_sec") or 0),
                int(report.get("total") or 0),
                _score("accuracy"),
                _score("fluency"),
                _score("completeness"),
                json.dumps(report, ensure_ascii=False),
                json.dumps(review or {}, ensure_ascii=False),
                audio_url,
            ),
        )
        conn.commit()
    return record_id


def passage_hash(body: str) -> str:
    """同一篇文章要能跨记录识别出来，用于「我读过这篇几次 / 最好成绩」。"""
    import hashlib

    return hashlib.sha1(body.strip().encode("utf-8")).hexdigest()[:16]


def _row_to_summary(row: sqlite3.Row | tuple) -> dict:
    (
        record_id,
        created_at,
        language,
        title,
        word_count,
        duration_sec,
        total_score,
        accuracy,
        fluency,
        completeness,
        audio_url,
    ) = row
    return {
        "id": record_id,
        "created_at": created_at,
        "language": language,
        "title": title,
        "word_count": word_count,
        "duration_sec": duration_sec,
        "total": total_score,
        "dimensions": {
            "accuracy": accuracy,
            "fluency": fluency,
            "completeness": completeness,
        },
        "audio_url": audio_url,
    }


_LIST_COLUMNS = (
    "id, created_at, language, title, word_count, duration_sec, "
    "total_score, accuracy, fluency, completeness, audio_url"
)


def list_readings(
    user_id: str | None, language: str | None = None, limit: int = 30
) -> list[dict]:
    init_db()
    sql = f"SELECT {_LIST_COLUMNS} FROM reading_records"
    conditions: list[str] = []
    params: list = []
    if user_id:
        conditions.append("user_id = ?")
        params.append(user_id)
    if language and language != "all":
        conditions.append("language = ?")
        params.append(language)
    if conditions:
        sql += " WHERE " + " AND ".join(conditions)
    sql += " ORDER BY created_at DESC LIMIT ?"
    params.append(int(limit))
    with _db_lock, sqlite3.connect(DB_PATH) as conn:
        rows = conn.execute(sql, params).fetchall()
    return [_row_to_summary(row) for row in rows]


def get_reading(record_id: str, user_id: str | None = None) -> dict | None:
    init_db()
    sql = "SELECT * FROM reading_records WHERE id = ?"
    params: list = [record_id]
    if user_id:
        sql += " AND user_id = ?"
        params.append(user_id)
    with _db_lock, sqlite3.connect(DB_PATH) as conn:
        conn.row_factory = sqlite3.Row
        row = conn.execute(sql, params).fetchone()
    if not row:
        return None
    data = dict(row)
    for key in ("report", "review"):
        try:
            data[key] = json.loads(data.get(key) or "{}")
        except (TypeError, ValueError):
            data[key] = {}
    return data


def best_score(user_id: str, body_hash: str) -> int | None:
    """同一篇文章的历史最好成绩。首次朗读返回 None，前端据此隐藏「最好成绩」一行。"""
    init_db()
    with _db_lock, sqlite3.connect(DB_PATH) as conn:
        row = conn.execute(
            "SELECT MAX(total_score) FROM reading_records WHERE user_id = ? AND passage_hash = ?",
            (user_id, body_hash),
        ).fetchone()
    value = row[0] if row else None
    return int(value) if value is not None else None


def has_audio_for_user(filename: str, user_id: str) -> bool:
    """录音回放鉴权：文件名是 UUID，但仍要确认这条记录属于当前用户。"""
    init_db()
    with _db_lock, sqlite3.connect(DB_PATH) as conn:
        row = conn.execute(
            "SELECT 1 FROM reading_records WHERE audio_url LIKE ? AND user_id = ? LIMIT 1",
            (f"%{filename}", user_id),
        ).fetchone()
    return row is not None


def stats(user_id: str | None = None) -> dict:
    """成长统计：只统计该用户，未登录为空。"""
    init_db()
    where = "WHERE user_id = ?" if user_id else ""
    params: list = [user_id] if user_id else []
    with _db_lock, sqlite3.connect(DB_PATH) as conn:
        row = conn.execute(
            f"""
            SELECT COUNT(*), AVG(total_score), AVG(accuracy), AVG(fluency), AVG(completeness)
            FROM reading_records {where}
            """,
            params,
        ).fetchone()
        recent = conn.execute(
            f"SELECT {_LIST_COLUMNS} FROM reading_records {where} "
            "ORDER BY created_at DESC LIMIT 10",
            params,
        ).fetchall()
    count = int(row[0] or 0)
    return {
        "sessions": count,
        "averages": {
            "total": round(row[1], 1) if row[1] is not None else None,
            "accuracy": round(row[2], 1) if row[2] is not None else None,
            "fluency": round(row[3], 1) if row[3] is not None else None,
            "completeness": round(row[4], 1) if row[4] is not None else None,
        }
        if count
        else None,
        "recent": [_row_to_summary(item) for item in recent],
    }
