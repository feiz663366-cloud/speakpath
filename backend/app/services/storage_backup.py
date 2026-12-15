"""2 期数据持久化：SQLite 快照 ↔ Supabase Storage。

背景：Render 免费 Web Service 没有持久磁盘，休眠/重启/重新部署会让本地
`backend/data/yanlian.db` 回到初始状态，导致客户新激活的码、账号、练习记录全部丢失。

方案（方案 1b 的免绑卡版本）：把 SQLite 整库快照存到 Supabase 免费 Storage
（1GB 免费额度，单个 100~300KB 的库文件覆盖同一个对象，体积不增长）：
  · 启动时：先下载云端快照覆盖本地库；云端还没有快照（首次部署，404）则视为全新启动；
    下载遇到网络/鉴权错误必须拒绝启动，避免空库启动后把云端旧数据覆盖掉。
  · 运行中：每个写接口（POST/PUT/DELETE/PATCH）成功后，用 sqlite3 backup 做一致性
    快照再上传；客户端收到「成功」就代表数据已经落到云端。
  · 未配置 `SUPABASE_URL` / `SUPABASE_SERVICE_KEY` 时所有函数都是空操作，不影响本地开发与测试。
"""
from __future__ import annotations

import logging
import sqlite3
import tempfile
import threading
import time
from pathlib import Path

import httpx

from app.core.config import settings

logger = logging.getLogger(__name__)

_sync_lock = threading.Lock()
_last_error: str | None = None
_last_sync_at: float | None = None


def is_configured() -> bool:
    return bool(settings.supabase_url.strip() and settings.supabase_service_key.strip())


def _object_url() -> str:
    base = settings.supabase_url.strip().rstrip("/")
    bucket = settings.storage_bucket.strip() or "speakpath-data"
    obj = settings.storage_object.strip() or "yanlian.db"
    return f"{base}/storage/v1/object/{bucket}/{obj}"


def _headers(content_type: str | None = None) -> dict[str, str]:
    key = settings.supabase_service_key.strip()
    headers = {"apikey": key, "Authorization": f"Bearer {key}"}
    if content_type:
        headers["Content-Type"] = content_type
    return headers


def _request(method: str, url: str, **kwargs) -> httpx.Response:
    """独立函数便于测试替换。"""
    with httpx.Client(timeout=20) as client:
        return client.request(method, url, **kwargs)


def _ensure_bucket() -> None:
    """首次部署时创建私有 bucket；已存在（400/409）忽略。"""
    base = settings.supabase_url.strip().rstrip("/")
    bucket = settings.storage_bucket.strip() or "speakpath-data"
    try:
        resp = _request(
            "POST",
            f"{base}/storage/v1/bucket",
            headers=_headers("application/json"),
            json={"id": bucket, "name": bucket, "public": False},
        )
        if resp.status_code not in (200, 201, 400, 409):
            logger.warning("[persist] 创建存储桶返回 %s：%s", resp.status_code, resp.text[:200])
    except Exception as exc:  # noqa: BLE001
        logger.warning("[persist] 创建存储桶失败：%s", exc)


def snapshot_bytes(db_path: Path) -> bytes:
    """用 sqlite3 backup 生成一致性快照（避免直接读正在写入的库文件）。"""
    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as tmp:
        tmp_path = Path(tmp.name)
    try:
        src = sqlite3.connect(str(db_path))
        try:
            dst = sqlite3.connect(str(tmp_path))
            try:
                src.backup(dst)
            finally:
                dst.close()
        finally:
            src.close()
        return tmp_path.read_bytes()
    finally:
        try:
            tmp_path.unlink()
        except OSError:
            pass


def restore_bytes(data: bytes, dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".restore")
    tmp.write_bytes(data)
    tmp.replace(dest)


def _is_missing_response(resp: httpx.Response) -> bool:
    """Supabase Storage 对「对象/桶不存在」有时返回 HTTP 400 + statusCode 404 的 JSON。"""
    if resp.status_code == 404:
        return True
    if resp.status_code != 400:
        return False
    try:
        data = resp.json()
    except Exception:  # noqa: BLE001
        data = {}
    code = str(data.get("statusCode", "")) + " " + str(data.get("code", ""))
    text = resp.text.lower()
    return (
        data.get("statusCode") in (404, "404")
        or str(data.get("code", "")).lower() in {"nosuchkey", "not_found", "notfound"}
        or "object not found" in text
        or "not found" in text
        or "bucket not found" in text
    )


def restore_on_startup(db_path: Path) -> str:
    """启动恢复。返回 'skipped' / 'restored' / 'fresh'；配置了但失败会抛 RuntimeError。"""
    if not is_configured():
        return "skipped"
    url = _object_url()
    last_exc: Exception | None = None
    for attempt in range(3):
        try:
            resp = _request("GET", url, headers=_headers())
            if resp.status_code == 200:
                restore_bytes(resp.content, db_path)
                logger.info("[persist] 已从云端恢复数据库（%d 字节）", len(resp.content))
                return "restored"
            if _is_missing_response(resp):
                # 可能是首次部署（还没有对象），也可能是 bucket 还没建
                _ensure_bucket()
                logger.info("[persist] 云端暂无数据库快照，按首次部署处理")
                return "fresh"
            raise RuntimeError(f"下载快照返回 {resp.status_code}：{resp.text[:200]}")
        except RuntimeError:
            raise
        except Exception as exc:  # noqa: BLE001
            last_exc = exc
            time.sleep(1 + attempt)
    raise RuntimeError(f"无法从云端恢复数据库，拒绝用空库启动（避免覆盖云端数据）：{last_exc}")


def sync_now(db_path: Path, _retries: int = 3) -> bool:
    """把当前数据库快照上传到云端。未配置时直接返回 True（空操作）。"""
    global _last_error, _last_sync_at
    if not is_configured():
        return True
    if not db_path.exists():
        return False
    with _sync_lock:
        for attempt in range(_retries):
            try:
                data = snapshot_bytes(db_path)
                resp = _request(
                    "PUT",
                    _object_url(),
                    headers={**_headers("application/octet-stream"), "x-upsert": "true"},
                    content=data,
                )
                if 200 <= resp.status_code < 300:
                    _last_error = None
                    _last_sync_at = time.time()
                    return True
                if resp.status_code in (400, 404):
                    # bucket 不存在时补建后重试
                    _ensure_bucket()
                _last_error = f"上传快照返回 {resp.status_code}：{resp.text[:160]}"
            except Exception as exc:  # noqa: BLE001
                _last_error = str(exc)
            if attempt + 1 < _retries:
                time.sleep(0.5 * (attempt + 1))
        logger.error("[persist] 数据库快照上传失败：%s", _last_error)
        return False


def status() -> dict:
    return {
        "configured": is_configured(),
        "last_sync_at": _last_sync_at,
        "last_error": _last_error,
    }
