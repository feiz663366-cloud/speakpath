"""激活码服务。

商业模式：小程序内不提供任何付费入口，用户从站外（社媒）购得激活码后在此兑换。
因此这里的逻辑只做「校验 + 绑定 + 叠加有效期」，不涉及订单、金额、退款。

安全设计：
- 激活码一次一用，兑换用 `WHERE status='unused'` 做条件更新，并发下不会一码多用
- 码体去掉 0/O/1/I/L 等易混字符（用户会手抄、会看截图转发）
- 同一用户连续输错达上限后短暂锁定，防在线爆破

网页版（H5）多一层：**码 + 口令**
- 网页版没有微信 openid，无法用 wx.login 认人，所以「码」直接当账号用
- 用户首次激活时自设 4–8 位数字口令，之后任何设备输「码 + 口令」即可回到同一账号
- 不绑定设备：绑定设备会让「换手机 / 清缓存」变成需要人工解绑的客服工单，
  而它换来的安全性很有限——口令才是真正的第二因素
- 转发码无口令进不去；码 + 口令一起转发挡不住，这是刻意接受的取舍（见 docs）
"""
from __future__ import annotations

import hashlib
import secrets
import sqlite3
from datetime import datetime, timedelta

from fastapi import Depends, HTTPException

from app.core.config import settings
from app.services.auth_service import current_user
from app.services.chinese_service import CST, DB_PATH, _db_lock, _now, init_db

# 去掉 0 O 1 I L，避免手抄歧义
CODE_ALPHABET = "23456789ABCDEFGHJKMNPQRSTUVWXYZ"
CODE_PREFIX = "YL"
CODE_BODY_LEN = 12

PERMANENT_EXPIRE_AT = "9999-12-31 23:59:59"
MAX_FAIL_PER_USER = 5
LOCK_SECONDS = 600

# ---- 会员可用范围（SKU）--------------------------------------------------
# 7 个 SKU 都是这三种 Part 的组合：p1 / p2 / p3 / p1p2 / p2p3 / p1p3 / p1p2p3。
# 存库统一成「有序逗号串」（"p1,p3"），对外 API 再转成数组。
# 非雅思功能（对话/日常聊天/听力）不受 scope 限制，由 require_active_user 单独把着。
PART_KEYS = ("p1", "p2", "p3")
SCOPE_ALL = "p1,p2,p3"


def normalize_scope(raw: str | None) -> str:
    """把各种写法统一成「p1,p2」这种有序逗号串。

    接受 'p1p2'（SKU 写法）、'p1,p2'、['p1','p2']、'all'。无法识别的返回空串。
    """
    if not raw:
        return ""
    text = str(raw).lower().replace(" ", "").replace("[", "").replace("]", "").replace("'", "")
    if text in ("all", "*", "p1p2p3"):
        return SCOPE_ALL
    picked = [p for p in PART_KEYS if p in text]
    return ",".join(picked)


def scope_list(raw: str | None) -> list[str]:
    s = normalize_scope(raw)
    return s.split(",") if s else []


def has_part(raw: str | None, part: str) -> bool:
    return part in scope_list(raw)


def merge_scope(current: str | None, incoming: str | None) -> str:
    """两张码叠加时取并集：先买 P1 再买 P2，结果是 P1P2。"""
    return normalize_scope(f"{normalize_scope(current)}{normalize_scope(incoming)}")


# 进程内失败计数：user_id -> (次数, 首次失败时间)
# 只用于防在线爆破，不是安全边界，重启丢失可接受。
_fail_state: dict[str, tuple[int, datetime]] = {}


# ----------------------------------------------------------------------------
# 建表
# ----------------------------------------------------------------------------
def init_activation_db() -> None:
    """建激活码表，并给 users 补 vip_expire_at 列。幂等，可重复调用。"""
    init_db()  # 先确保 users 表存在
    with _db_lock, sqlite3.connect(DB_PATH) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS activation_codes (
                code TEXT PRIMARY KEY,
                plan_days INTEGER NOT NULL DEFAULT 0,
                plan_name TEXT,
                batch TEXT,
                status TEXT NOT NULL DEFAULT 'unused',
                bound_user_id TEXT,
                bound_openid TEXT,
                created_at TEXT NOT NULL,
                used_at TEXT,
                note TEXT,
                pin_hash TEXT,
                activated_via TEXT
            )
            """
        )
        conn.execute("CREATE INDEX IF NOT EXISTS idx_codes_status ON activation_codes(status)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_codes_batch ON activation_codes(batch)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_codes_user ON activation_codes(bound_user_id)")
        # 老库补列：CREATE TABLE IF NOT EXISTS 不会给已存在的表加字段
        code_cols = {row[1] for row in conn.execute("PRAGMA table_info(activation_codes)").fetchall()}
        if "pin_hash" not in code_cols:
            conn.execute("ALTER TABLE activation_codes ADD COLUMN pin_hash TEXT")
        if "activated_via" not in code_cols:
            conn.execute("ALTER TABLE activation_codes ADD COLUMN activated_via TEXT")
        if "scope" not in code_cols:
            conn.execute("ALTER TABLE activation_codes ADD COLUMN scope TEXT")
        if "fixed_expire_at" not in code_cols:
            conn.execute("ALTER TABLE activation_codes ADD COLUMN fixed_expire_at TEXT")
        columns = {row[1] for row in conn.execute("PRAGMA table_info(users)").fetchall()}
        if "vip_expire_at" not in columns:
            conn.execute("ALTER TABLE users ADD COLUMN vip_expire_at TEXT")
        if "scope" not in columns:
            conn.execute("ALTER TABLE users ADD COLUMN scope TEXT")
        # 迁移：SKU 之前激活过的老用户没有 scope，按「全量」补齐，否则一夜之间被降权
        conn.execute(
            "UPDATE users SET scope = ? WHERE scope IS NULL AND vip_expire_at IS NOT NULL",
            (SCOPE_ALL,),
        )
        conn.commit()


# ----------------------------------------------------------------------------
# 码的生成与规范化
# ----------------------------------------------------------------------------
def _random_body() -> str:
    return "".join(secrets.choice(CODE_ALPHABET) for _ in range(CODE_BODY_LEN))


def format_code(body: str) -> str:
    """YL-XXXX-XXXX-XXXX，分组便于手抄与拍照识别。"""
    return f"{CODE_PREFIX}-{body[0:4]}-{body[4:8]}-{body[8:12]}"


def normalize_code(raw: str) -> str:
    """用户可能输成小写、带空格、漏掉横杠，统一还原成标准格式再查库。"""
    cleaned = "".join(ch for ch in (raw or "").upper() if ch.isalnum())
    if cleaned.startswith(CODE_PREFIX):
        cleaned = cleaned[len(CODE_PREFIX):]
    if len(cleaned) != CODE_BODY_LEN:
        return (raw or "").strip().upper()
    return format_code(cleaned)


def create_codes(
    count: int,
    plan_days: int = 0,
    plan_name: str | None = None,
    batch: str | None = None,
    note: str | None = None,
    scope: str | None = None,
    fixed_expire_at: str | None = None,
) -> list[str]:
    """批量生成激活码。

    plan_days=0 表示永久；fixed_expire_at 非空表示「统一到期日」的季卡
    （两者同时给时以 fixed_expire_at 为准，天数被忽略）。
    scope 是可用范围：p1 / p2 / p3 / p1p2 / p2p3 / p1p3 / p1p2p3，不给则全量。
    """
    if count <= 0:
        return []
    if count > 500:
        raise ValueError("单次最多生成 500 个")
    if plan_days < 0:
        raise ValueError("plan_days 不能为负")

    init_activation_db()
    scope_norm = normalize_scope(scope) or SCOPE_ALL
    label = plan_name or ("永久卡" if plan_days == 0 else f"{plan_days} 天卡")
    now = _now()
    created: list[str] = []

    with _db_lock, sqlite3.connect(DB_PATH) as conn:
        while len(created) < count:
            code = format_code(_random_body())
            try:
                conn.execute(
                    "INSERT INTO activation_codes"
                    "(code, plan_days, plan_name, batch, status, created_at, note, scope, fixed_expire_at)"
                    " VALUES(?,?,?,?,'unused',?,?,?,?)",
                    (code, plan_days, label, batch, now, note, scope_norm, fixed_expire_at),
                )
                created.append(code)
            except sqlite3.IntegrityError:
                # 极小概率撞码，重新生成即可
                continue
        conn.commit()
    return created


# ----------------------------------------------------------------------------
# 状态查询
# ----------------------------------------------------------------------------
def ensure_user_row(user_id: str, openid: str) -> None:
    """兜底创建用户行。

    正常登录流程已由 upsert_user 建好，这里只覆盖开发环境的虚拟用户（dev-local），
    否则 ALTER 后的 vip_expire_at 无处可写。
    """
    init_db()
    with _db_lock, sqlite3.connect(DB_PATH) as conn:
        exists = conn.execute("SELECT 1 FROM users WHERE id = ?", (user_id,)).fetchone()
        if not exists:
            now = _now()
            try:
                conn.execute(
                    "INSERT INTO users(id, openid, unionid, created_at, last_login_at, vip_expire_at)"
                    " VALUES(?,?,NULL,?,?,NULL)",
                    (user_id, openid, now, now),
                )
                conn.commit()
            except sqlite3.IntegrityError:
                # openid 已被其它 id 占用（理论上不会发生），忽略即可
                pass


def _parse_dt(value: str | None) -> datetime | None:
    if not value:
        return None
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
        try:
            return datetime.strptime(value, fmt).replace(tzinfo=CST)
        except ValueError:
            continue
    return None


def open_mode_status() -> dict:
    """开放模式（验证期免账号）下对外呈现的激活态：全量可用、不过期。"""
    return {
        "activated": True,
        "vip_expire_at": None,
        "is_permanent": False,
        "days_left": 0,
        "scope": list(PART_KEYS),
    }


def get_status(user_id: str) -> dict:
    """返回用户的激活状态与可用范围。未激活时 activated=False。"""
    if settings.open_mode:
        return open_mode_status()
    init_activation_db()
    with _db_lock, sqlite3.connect(DB_PATH) as conn:
        row = conn.execute("SELECT vip_expire_at, scope FROM users WHERE id = ?", (user_id,)).fetchone()

    expire_raw = row[0] if row else None
    scope_raw = row[1] if row else None
    expire_dt = _parse_dt(expire_raw)
    now = datetime.now(CST)

    if expire_dt is None:
        return {
            "activated": False,
            "vip_expire_at": None,
            "is_permanent": False,
            "days_left": 0,
            "scope": [],
        }

    is_permanent = expire_raw == PERMANENT_EXPIRE_AT
    activated = is_permanent or expire_dt > now
    days_left = 0
    if activated:
        # 永久卡给一个便于展示的大数，前端按 is_permanent 单独渲染
        days_left = 36500 if is_permanent else max(0, (expire_dt - now).days)
    return {
        "activated": activated,
        "vip_expire_at": expire_raw,
        "is_permanent": is_permanent,
        "days_left": days_left,
        "scope": scope_list(scope_raw) if activated else [],
    }


# ----------------------------------------------------------------------------
# 兑换
# ----------------------------------------------------------------------------
def _check_lock(user_id: str) -> None:
    state = _fail_state.get(user_id)
    if not state:
        return
    count, first_at = state
    if (datetime.now(CST) - first_at).total_seconds() > LOCK_SECONDS:
        _fail_state.pop(user_id, None)
        return
    if count >= MAX_FAIL_PER_USER:
        remain = int(LOCK_SECONDS - (datetime.now(CST) - first_at).total_seconds())
        raise HTTPException(status_code=429, detail=f"尝试次数过多，请 {max(1, remain // 60)} 分钟后再试")


def _record_fail(user_id: str) -> None:
    count, first_at = _fail_state.get(user_id, (0, datetime.now(CST)))
    _fail_state[user_id] = (count + 1, first_at)


def _clear_fail(user_id: str) -> None:
    _fail_state.pop(user_id, None)


def redeem(code_input: str, user_id: str, openid: str) -> dict:
    """兑换激活码。成功返回新的到期信息，失败抛 HTTPException。"""
    _check_lock(user_id)
    code = normalize_code(code_input)
    if not code:
        raise HTTPException(status_code=400, detail="请输入激活码")

    init_activation_db()
    ensure_user_row(user_id, openid)
    now_str = _now()
    now_dt = datetime.now(CST)

    with _db_lock, sqlite3.connect(DB_PATH) as conn:
        row = conn.execute(
            "SELECT code, plan_days, plan_name, status, bound_user_id, scope, fixed_expire_at"
            " FROM activation_codes WHERE code = ?",
            (code,),
        ).fetchone()

        if not row:
            _record_fail(user_id)
            raise HTTPException(status_code=404, detail="激活码不存在，请检查是否输入有误")

        _, plan_days, plan_name, status, bound_user_id, code_scope, fixed_expire = row

        if status == "revoked":
            raise HTTPException(status_code=403, detail="该激活码已被停用，请联系卖家")
        if status == "used" or bound_user_id:
            if bound_user_id == user_id:
                raise HTTPException(status_code=409, detail="该激活码你已经使用过了")
            raise HTTPException(status_code=409, detail="该激活码已被使用")

        # 条件更新：并发下只有一个请求能成功抢到这张码
        updated = conn.execute(
            "UPDATE activation_codes SET status='used', bound_user_id=?, bound_openid=?, used_at=?"
            " WHERE code=? AND status='unused'",
            (user_id, openid, now_str, code),
        ).rowcount
        if updated != 1:
            raise HTTPException(status_code=409, detail="该激活码已被使用")

        user_row = conn.execute("SELECT vip_expire_at, scope FROM users WHERE id = ?", (user_id,)).fetchone()
        current_raw = user_row[0] if user_row else None
        current_scope = user_row[1] if user_row else None
        current_dt = _parse_dt(current_raw)

        if fixed_expire:
            # 季卡：到期日写死在码上（统一 4-30），不与已有时长相加；已有的更晚就保留更晚的
            fixed_dt = _parse_dt(fixed_expire)
            new_raw = current_raw if (current_dt and fixed_dt and current_dt > fixed_dt) else fixed_expire
        elif plan_days == 0:
            new_raw = PERMANENT_EXPIRE_AT
        else:
            base = current_dt if (current_dt and current_dt > now_dt) else now_dt
            new_raw = (base + timedelta(days=plan_days)).strftime("%Y-%m-%d %H:%M:%S")

        # 没有 scope 的码（历史码 / 永久码）按全量处理，保持老行为
        new_scope = merge_scope(current_scope, code_scope or SCOPE_ALL)

        conn.execute(
            "UPDATE users SET vip_expire_at = ?, scope = ? WHERE id = ?",
            (new_raw, new_scope, user_id),
        )
        conn.commit()

    _clear_fail(user_id)
    status_after = get_status(user_id)
    return {
        "ok": True,
        "plan_name": plan_name,
        "added_days": plan_days,
        "vip_expire_at": status_after["vip_expire_at"],
        "is_permanent": status_after["is_permanent"],
        "days_left": status_after["days_left"],
        "scope": status_after["scope"],
    }


# ----------------------------------------------------------------------------
# 网页版：激活码即账号（码 + 口令）
# ----------------------------------------------------------------------------
PIN_MIN_LEN = 4
PIN_MAX_LEN = 8
MAX_FAIL_PER_CODE = 5

# 进程内失败计数：code -> (次数, 首次失败时间)
# 与 _fail_state 分开：防止有人用同一批错码把别人的正常登录也锁掉
_code_fail_state: dict[str, tuple[int, datetime]] = {}


def derive_web_identity(code: str) -> tuple[str, str]:
    """从激活码确定性派生网页版用户身份。

    为什么不用随机 uuid：客户换手机、清缓存、换浏览器后必须能回到**同一个账号**
    （否则训练记录就丢了）。身份只能由「他手里那张码」推出来，不能由设备推。
    """
    digest = hashlib.sha256(("web:" + code).encode()).hexdigest()
    return f"web_{digest[:16]}", "web:" + code


def _pin_hash(code: str, pin: str) -> str:
    """口令哈希。用码本身当 salt。

    4 位数字只有 1 万种组合，赤裸的 sha256 一秒就能查表破出来；
    混入码之后，攻击者必须先知道是哪张码，成本就和「直接猜码」拉平了。
    """
    return hashlib.sha256(f"{code}:{pin}".encode()).hexdigest()


def _normalize_pin(pin_input: str) -> str:
    pin = "".join(ch for ch in (pin_input or "") if ch.isdigit())
    if not (PIN_MIN_LEN <= len(pin) <= PIN_MAX_LEN):
        raise HTTPException(
            status_code=400,
            detail=f"口令需为 {PIN_MIN_LEN}–{PIN_MAX_LEN} 位数字",
        )
    return pin


def _check_code_lock(code: str) -> None:
    state = _code_fail_state.get(code)
    if not state:
        return
    count, first_at = state
    elapsed = (datetime.now(CST) - first_at).total_seconds()
    if elapsed > LOCK_SECONDS:
        _code_fail_state.pop(code, None)
        return
    if count >= MAX_FAIL_PER_CODE:
        remain = int(LOCK_SECONDS - elapsed)
        raise HTTPException(
            status_code=429,
            detail=f"口令错误次数过多，请 {max(1, remain // 60)} 分钟后再试",
        )


def _record_code_fail(code: str) -> None:
    count, first_at = _code_fail_state.get(code, (0, datetime.now(CST)))
    _code_fail_state[code] = (count + 1, first_at)


def code_state(code_input: str) -> dict:
    """给前端判断该显示哪一步：首次设口令 / 输口令 / 码无效。

    公开接口。会暴露「码是否存在」，所以前端在 404 时只提示「码有误」，
    不区分「格式对但不存在」，避免被用来批量探测。
    """
    code = normalize_code(code_input)
    if not code or not code.startswith(CODE_PREFIX):
        raise HTTPException(status_code=400, detail="激活码格式不对，形如 YL-XXXX-XXXX-XXXX")

    init_activation_db()
    with _db_lock, sqlite3.connect(DB_PATH) as conn:
        row = conn.execute(
            "SELECT plan_name, status, pin_hash FROM activation_codes WHERE code = ?", (code,)
        ).fetchone()

    if not row:
        raise HTTPException(status_code=404, detail="激活码有误，请核对后重试")

    plan_name, status, pin_hash = row
    if status == "revoked":
        raise HTTPException(status_code=403, detail="该激活码已被停用，请联系卖家")

    if status == "unused":
        return {"code": code, "state": "fresh", "plan_name": plan_name}
    if pin_hash:
        return {"code": code, "state": "ready", "plan_name": plan_name}
    # 在小程序期内兑换过的老码：绑的是微信身份，没有口令，网页版认不了
    return {"code": code, "state": "legacy", "plan_name": plan_name}


def activate_web(code_input: str, pin_input: str) -> dict:
    """网页版首次激活：校验码 → 设口令 → 绑定派生身份 → 写入有效期。"""
    code = normalize_code(code_input)
    pin = _normalize_pin(pin_input)
    if not code:
        raise HTTPException(status_code=400, detail="请输入激活码")

    _check_code_lock(code)
    init_activation_db()
    user_id, openid = derive_web_identity(code)
    ensure_user_row(user_id, openid)
    now_str = _now()
    now_dt = datetime.now(CST)

    with _db_lock, sqlite3.connect(DB_PATH) as conn:
        row = conn.execute(
            "SELECT plan_days, plan_name, status, pin_hash FROM activation_codes WHERE code = ?",
            (code,),
        ).fetchone()
        if not row:
            _record_code_fail(code)
            raise HTTPException(status_code=404, detail="激活码有误，请核对后重试")

        plan_days, plan_name, status, pin_hash = row
        if status == "revoked":
            raise HTTPException(status_code=403, detail="该激活码已被停用，请联系卖家")
        if status != "unused":
            if pin_hash:
                raise HTTPException(status_code=409, detail="这张码已经设过口令了，直接输入口令登录")
            raise HTTPException(status_code=409, detail="该激活码已被使用")

        # 条件更新：并发下只有一次能抢到
        updated = conn.execute(
            "UPDATE activation_codes"
            " SET status='used', pin_hash=?, bound_user_id=?, bound_openid=?,"
            "     used_at=?, activated_via='web'"
            " WHERE code=? AND status='unused'",
            (_pin_hash(code, pin), user_id, openid, now_str, code),
        ).rowcount
        if updated != 1:
            raise HTTPException(status_code=409, detail="该激活码已被使用")

        user_row = conn.execute("SELECT vip_expire_at FROM users WHERE id = ?", (user_id,)).fetchone()
        current_dt = _parse_dt(user_row[0] if user_row else None)
        if plan_days == 0:
            new_raw = PERMANENT_EXPIRE_AT
        else:
            base = current_dt if (current_dt and current_dt > now_dt) else now_dt
            new_raw = (base + timedelta(days=plan_days)).strftime("%Y-%m-%d %H:%M:%S")

        conn.execute("UPDATE users SET vip_expire_at = ? WHERE id = ?", (new_raw, user_id))
        conn.commit()

    _code_fail_state.pop(code, None)
    return {"user_id": user_id, "openid": openid, "plan_name": plan_name, **get_status(user_id)}


def ensure_bootstrap_web_code(
    code_input: str, pin_input: str = "2468", plan_name: str = "验证期体验"
) -> dict:
    """启动引导体验码：容器重置 SQLite 后也能用固定的「码 + 口令」登录。

    免费容器没有持久磁盘，普通激活码重启即丢。这里把环境变量里的一个固定码
    写成「已设口令、永久有效、全量 Part」的网页版账号；仅在码缺失或口令不一致时补写，
    重复调用幂等。注意：它只是让登录入口在重启后仍然可用，练习记录仍不持久。
    """
    code = normalize_code(code_input)
    if not code or not code.startswith(CODE_PREFIX):
        raise ValueError(f"引导体验码格式不对：{code_input!r}")
    pin = _normalize_pin(pin_input)
    init_activation_db()
    user_id, openid = derive_web_identity(code)
    ensure_user_row(user_id, openid)
    now_str = _now()
    pin_hash = _pin_hash(code, pin)
    with _db_lock, sqlite3.connect(DB_PATH) as conn:
        row = conn.execute(
            "SELECT status, pin_hash, bound_user_id FROM activation_codes WHERE code = ?", (code,)
        ).fetchone()
        if not row:
            conn.execute(
                "INSERT INTO activation_codes(code, plan_days, plan_name, batch, status,"
                " bound_user_id, bound_openid, created_at, used_at, note, pin_hash,"
                " activated_via, scope, fixed_expire_at)"
                " VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,NULL)",
                (
                    code,
                    0,
                    plan_name,
                    "bootstrap",
                    "used",
                    user_id,
                    openid,
                    now_str,
                    now_str,
                    "启动引导体验码（容器重启自动重建）",
                    pin_hash,
                    "web",
                    SCOPE_ALL,
                ),
            )
        elif row[0] != "used" or row[1] != pin_hash or row[2] != user_id:
            conn.execute(
                "UPDATE activation_codes SET plan_days=0, status='used', pin_hash=?,"
                " bound_user_id=?, bound_openid=?, activated_via='web', scope=?,"
                " fixed_expire_at=NULL WHERE code=?",
                (pin_hash, user_id, openid, SCOPE_ALL, code),
            )
        conn.execute(
            "UPDATE users SET vip_expire_at = ?, scope = ? WHERE id = ?",
            (PERMANENT_EXPIRE_AT, SCOPE_ALL, user_id),
        )
        conn.commit()
    return {"code": code, "user_id": user_id, "activated_via": "web"}


def login_web(code_input: str, pin_input: str) -> dict:
    """网页版再次登录：码 + 口令 → 同一个账号。

    这里**不绑定设备**：换手机直接重新登录即可，无需解绑。
    """
    code = normalize_code(code_input)
    pin = _normalize_pin(pin_input)
    if not code:
        raise HTTPException(status_code=400, detail="请输入激活码")

    _check_code_lock(code)
    init_activation_db()

    with _db_lock, sqlite3.connect(DB_PATH) as conn:
        row = conn.execute(
            "SELECT status, pin_hash, bound_user_id, bound_openid FROM activation_codes WHERE code = ?",
            (code,),
        ).fetchone()

    if not row:
        _record_code_fail(code)
        raise HTTPException(status_code=404, detail="激活码或口令不正确")

    status, pin_hash, bound_user_id, bound_openid = row
    if status == "revoked":
        raise HTTPException(status_code=403, detail="该激活码已被停用，请联系卖家")
    if not pin_hash:
        # 不留「这张码存在但没口令」的细分提示，避免变成探测工具
        _record_code_fail(code)
        raise HTTPException(status_code=401, detail="激活码或口令不正确")

    if not secrets.compare_digest(pin_hash, _pin_hash(code, pin)):
        _record_code_fail(code)
        raise HTTPException(status_code=401, detail="激活码或口令不正确")

    _code_fail_state.pop(code, None)
    user_id, openid = derive_web_identity(code)
    uid = bound_user_id or user_id
    ensure_user_row(uid, bound_openid or openid)
    return {"user_id": uid, "openid": bound_openid or openid, **get_status(uid)}


# ----------------------------------------------------------------------------
# 运营查询
# ----------------------------------------------------------------------------
def list_codes(batch: str | None = None, status: str | None = None, limit: int = 200) -> list[dict]:
    init_activation_db()
    sql = (
        "SELECT code, plan_days, plan_name, batch, status, bound_openid, created_at, used_at, note"
        " FROM activation_codes"
    )
    conditions: list[str] = []
    params: list[object] = []
    if batch:
        conditions.append("batch = ?")
        params.append(batch)
    if status:
        conditions.append("status = ?")
        params.append(status)
    if conditions:
        sql += " WHERE " + " AND ".join(conditions)
    sql += " ORDER BY created_at DESC LIMIT ?"
    params.append(max(1, min(limit, 2000)))

    with _db_lock, sqlite3.connect(DB_PATH) as conn:
        rows = conn.execute(sql, params).fetchall()
    keys = ("code", "plan_days", "plan_name", "batch", "status", "bound_openid", "created_at", "used_at", "note")
    return [dict(zip(keys, row)) for row in rows]


def code_stats() -> dict:
    init_activation_db()
    with _db_lock, sqlite3.connect(DB_PATH) as conn:
        rows = conn.execute("SELECT status, COUNT(*) FROM activation_codes GROUP BY status").fetchall()
        activated_users = conn.execute(
            "SELECT COUNT(*) FROM users WHERE vip_expire_at IS NOT NULL AND vip_expire_at > ?", (_now(),)
        ).fetchone()
    by_status = {row[0]: row[1] for row in rows}
    return {
        "unused": by_status.get("unused", 0),
        "used": by_status.get("used", 0),
        "revoked": by_status.get("revoked", 0),
        "total": sum(by_status.values()),
        "activated_users": activated_users[0] if activated_users else 0,
    }


def revoke_codes(codes: list[str]) -> int:
    """停用未使用的码。已使用的不会被回收，避免误伤已付费用户。"""
    if not codes:
        return 0
    normalized = [normalize_code(c) for c in codes]
    init_activation_db()
    changed = 0
    with _db_lock, sqlite3.connect(DB_PATH) as conn:
        for code in normalized:
            changed += conn.execute(
                "UPDATE activation_codes SET status='revoked' WHERE code=? AND status='unused'", (code,)
            ).rowcount
        conn.commit()
    return changed


# ----------------------------------------------------------------------------
# 依赖：要求已激活
# ----------------------------------------------------------------------------
# 本地开发用的虚拟身份：APP_ENV=development 且未带令牌时由 current_user 生成。
# 放行以免本机 H5 联调被卡住；真机与生产环境走真实 openid，照常校验。
DEV_BYPASS_USER_IDS = {"dev-local"}


def is_active_user(user_id: str) -> bool:
    """统一的"这个用户能不能用训练功能"判断。

    存在的理由：`/practice/audio` 与 `/reading/audio` 这类**自己解析令牌**的接口
    不经过 `require_active_user`，于是各自抄了一遍 `get_status(...)["activated"]`，
    两处都漏掉了 `DEV_BYPASS_USER_IDS`——本地联调时录音回放恒 403，
    而线上又是对的，这种差异最难查。统一走这里，只留一个判断口。
    """
    if settings.open_mode:
        return True
    if user_id in DEV_BYPASS_USER_IDS:
        return True
    return bool(get_status(user_id)["activated"])


def require_active_user(user: dict = Depends(current_user)) -> dict:
    """挂在需要付费权限的接口上。未激活返回 403 NEED_ACTIVATION 供前端识别。"""
    status = get_status(user["id"])
    if not status["activated"] and user["id"] not in DEV_BYPASS_USER_IDS and not settings.open_mode:
        raise HTTPException(status_code=403, detail="NEED_ACTIVATION")
    return {**user, **status}


# mode → Part：drill_p1/2/3 各管一个 Part，mock 要三个全开
MODE_PART = {"drill_p1": "p1", "drill_p2": "p2", "drill_p3": "p3"}


def ensure_mode(user: dict, mode: str) -> None:
    """校验当前会员范围能不能练这个 mode。

    403 的 detail 带上前缀 `NEED_SCOPE:`，前端据此弹「去激活解锁」而不是「请先激活」。
    mock（完整模考）跨三个 Part，缺一个就不给，避免半套模考算出来的分数失真。
    """
    scope = user.get("scope") or []
    if mode == "mock":
        missing = [p for p in PART_KEYS if p not in scope]
        if missing:
            raise HTTPException(status_code=403, detail=f"NEED_SCOPE:{','.join(missing)}")
        return
    part = MODE_PART.get(mode)
    if part and part not in scope:
        raise HTTPException(status_code=403, detail=f"NEED_SCOPE:{part}")
