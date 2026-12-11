"""同义替换：把《剑10–剑20 听力/阅读同义替换词》用起来。

数据来自 `backend/data/ielts_synonyms.json`（由 `tools/content/build_synonyms.py` 从 PDF 解析，
2152 对）。原始 PDF 是第三方教研资料，不入库，只有派生的词对 JSON 进版本管理。

**为什么只认「基础词 → 非基础词」这一个方向**：
表里两列是「题目词汇 / 原文词汇」，谁更地道并不固定，很多对只是同一道题里的
两种说法（improve / refurbish、problem / difficulty）。如果两边都拿来说
「换成另一个」，会给出「cost a fortune → expensive」这种反向建议。
所以维护一份**口语里最常见的内容词**（BASIC_WORDS），只在「考生用了基础词、
表里给了另一个更具体的说法」时才提示——方向确定，建议才站得住。

功能词（and / but / because / so / like）一律不进这个表：它们没有替换价值，
「and → together with」只会让人说话更别扭。
"""

from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path

# 口语里最常见、且「换一个说法确实更精确」的内容词。
# 刻意不收：功能词（and/but/because/so/very）、轻动词（get/make/do/go/take/give）、
# 语义漂移大的词（like 既可以是「喜欢」也可以是「例如」）。
BASIC_WORDS = frozenset(
    """
    good bad big small great nice important difficult hard easy happy sad busy tired
    interesting boring beautiful ugly cheap expensive quick slow fast early late young old
    new long short high low hot cold warm cool
    problem answer question idea place people person time day year home house room city town
    country world school student teacher job money car food water book friend family child
    change increase decrease improve reduce cause effect reason result way part number amount
    level area group company business market system process
    show develop provide allow offer include seem talk speak walk think believe want need help
    work live play use find start stop try ask tell feel become leave hear run move open close
    buy pay wait
    """.split()
)

# 原创口语补充词对：与真题来源区分。不是机械追求白名单数量，保留词性和长度护栏。
SPEAKING_PAIRS = {
    "buy": ("purchase", "购买"), "help": ("assist", "帮助"),
    "choose": ("select", "选择"), "finish": ("complete", "完成"),
    "begin": ("commence", "开始"), "keep": ("retain", "保留"),
    "explain": ("clarify", "解释清楚"), "check": ("verify", "核实"),
    "fix": ("repair", "修理"), "collect": ("gather", "收集"),
    "build": ("construct", "建造"), "protect": ("safeguard", "保护"),
    "avoid": ("steer clear of", "避开"), "happen": ("occur", "发生"),
    "enough": ("sufficient", "足够的"), "clear": ("straightforward", "清晰易懂的"),
    "useful": ("beneficial", "有益的"), "careful": ("cautious", "谨慎的"),
    "common": ("widespread", "普遍的"), "famous": ("well-known", "知名的"),
    "local": ("nearby", "附近的"), "empty": ("vacant", "空置的"),
    "chance": ("opportunity", "机会"), "goal": ("objective", "目标"),
    "skill": ("ability", "技能"), "choice": ("option", "选择"),
    "trip": ("journey", "旅程"), "shop": ("store", "商店"),
    "rule": ("regulation", "规定"), "cost": ("expense", "费用"),
    "mistake": ("error", "错误"), "method": ("approach", "方法"),
}
BASIC_WORDS = BASIC_WORDS | SPEAKING_PAIRS.keys()

# 建议词长度上界：超过三个词就不是「替换一个词」，而是一整句改写。
ALT_MAX_WORDS = 3
ALT_MAX_CHARS = 32

# 人工复核出来的噪声。这 36 组是逐条看过的，下面这些替换**在别的语境里是错的**：
#   use → cultivate（耕种，不是「使用」）  result → arise（语义不同）
#   move → travel（搬家 ≠ 旅行）        new → replace（换新 ≠ 替换）
#   food → drink and sandwiches（把例子当同义词）
# 宁可少给一条，也不能让人照着改出一句错话。
ALT_BLOCKLIST = frozenset(
    (
        "cultivate",
        "arise",
        "travel",
        "replace",
        "coming up soon",
        "switch it on",
        "transformation",
        "involves",
        "necessary",
        "drink and sandwiches",
        "dig for",
        "give",
        "lose",
        "field",
        "space",
        "slower",
        "to begin with",
    )
)

# 词性护栏用的最小词表：只收本索引里真出现过的词。
# 动词 → 不能建议名词化形式（change → transformation 换进原句要重写整句）；
# 名词 → 不能建议形容词（city → urban 看着像同义，实际词性不对）。
VERB_USED = frozenset(
    "ask cause change find improve include increase move need provide reduce result show start stop use".split()
)
NOUN_USED = frozenset("area city food group job level money number problem result".split())
NOUN_SUFFIXES = ("tion", "sion", "ment", "ness", "ity", "ance", "ence", "ship", "hood")
ADJ_SUFFIXES = ("an", "al", "ic", "ous", "ive", "able", "ful", "less")


def _load() -> dict:
    # 直接按本文件位置算 data 目录，不 import ielts_service：
    # ielts_service 会 import 本模块，反向 import 会绕成环。
    path = Path(__file__).resolve().parents[2] / "data" / "ielts_synonyms.json"
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {"pairs": []}


@lru_cache(maxsize=1)
def index() -> dict[str, list[dict]]:
    """基础词 → 该词的替换项列表。启动后只算一次。"""
    table: dict[str, list[dict]] = {}
    for pair in _load().get("pairs", []):
        a = str(pair.get("a") or "").strip()
        b = str(pair.get("b") or "").strip()
        if not a or not b:
            continue
        a_key, b_key = a.lower(), b.lower()
        a_basic = len(a.split()) == 1 and a_key in BASIC_WORDS
        b_basic = len(b.split()) == 1 and b_key in BASIC_WORDS
        # 两边都是基础词（big / large）或都不是（refurbish / renovate）→ 方向不确定，不用
        if a_basic == b_basic:
            continue
        used, alt = (a_key, b) if a_basic else (b_key, a)
        if not _alt_ok(alt, used):
            continue
        bucket = table.setdefault(used, [])
        if any(item["alt"].lower() == alt.lower() for item in bucket):
            continue
        bucket.append(
            {
                "alt": alt,
                "zh": str(pair.get("zh") or "").strip()[:24],
                "src": str(pair.get("src") or ""),
                "book": str(pair.get("book") or ""),
            }
        )
    for used, (alt, zh) in SPEAKING_PAIRS.items():
        if _alt_ok(alt, used):
            bucket = table.setdefault(used, [])
            if not any(item["alt"].lower() == alt.lower() for item in bucket):
                bucket.append({"alt": alt, "zh": zh, "src": "curated", "book": ""})
    # 每个词最多留 3 个说法：一屏里出现五条「reduce 还能怎么说」会淹没重点
    for used, items in table.items():
        items.sort(key=lambda item: (len(item["alt"].split()), len(item["alt"])))
        table[used] = items[:3]
    return table


def _alt_ok(alt: str, used: str) -> bool:
    if not alt or len(alt) > ALT_MAX_CHARS:
        return False
    if alt.lower() in ALT_BLOCKLIST:
        return False
    if any("\u4e00" <= ch <= "\u9fff" for ch in alt):
        return False
    if len(alt.split()) > ALT_MAX_WORDS:
        return False
    # 变形词（constructed / manufactured）换进原句常常不合语法，宁可不提
    low = alt.lower()
    if low.endswith(("ed", "ing")) and low not in BASIC_WORDS:
        return False
    # 动词不给名词化建议，名词不给形容词建议（见 VERB_USED / NOUN_USED 的注释）
    if used in VERB_USED and low.endswith(NOUN_SUFFIXES):
        return False
    if used in NOUN_USED and low.endswith(ADJ_SUFFIXES):
        return False
    return bool(re.match(r"^[A-Za-z][A-Za-z' \-]*$", alt))


def _pattern(word: str) -> re.Pattern:
    # 只认规则变形：-s / -es / -ed / -ing。不规则形式（city→cities）放过，
    # 漏一条建议比给一条错建议便宜。
    return re.compile(rf"\b{re.escape(word)}(?:s|es|ed|ing|d)?\b", re.IGNORECASE)


def hints(transcript: str, limit: int = 4) -> list[dict]:
    """找考生用过、且表里有更具体说法的词。

    返回按「首次出现位置」排序，最多 limit 组：
        [{"used": "reduce", "alts": ["lower", "lessen"], "zh": "减少，降低", "book": "C14"}]
    """
    text = str(transcript or "")
    if not text.strip():
        return []
    table = index()
    found: list[tuple[int, dict]] = []
    for used, items in table.items():
        if used not in BASIC_WORDS:
            continue
        match = _pattern(used).search(text)
        if not match:
            continue
        alts = [item["alt"] for item in items]
        if not alts:
            continue
        first = items[0]
        found.append(
            (
                match.start(),
                {
                    "used": used,
                    "alts": alts,
                    "zh": first["zh"],
                    "src": first["src"],
                    "book": first["book"],
                },
            )
        )
    found.sort(key=lambda item: item[0])
    return [item[1] for item in found[:limit]]


def clean_hints(raw) -> list[dict]:
    """渲染前的闸：字段齐全、英文里没有汉字、每组至少一个说法。

    报告可能来自归档记录（旧版本写进去的），前端也会再闸一次；
    这里保证「要么给一组合格的，要么不给」，不出现半截数据。
    """
    if not isinstance(raw, list):
        return []
    out = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        used = str(item.get("used") or "").strip()
        alts = [str(a).strip() for a in (item.get("alts") or []) if str(a).strip()]
        if not used or not alts:
            continue
        if any("\u4e00" <= ch <= "\u9fff" for ch in used + " ".join(alts)):
            continue
        out.append(
            {
                "used": used,
                "alts": alts[:3],
                "zh": str(item.get("zh") or "").strip()[:24],
                "src": str(item.get("src") or ""),
                "book": str(item.get("book") or ""),
            }
        )
    return out[:4]
