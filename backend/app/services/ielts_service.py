"""雅思口语评分内核。

这个文件承担整个产品最核心的一件事：**把一段英文口语变成一份可信的 band 成绩单**。

三条铁律（写在这里是因为它们决定了这个模块的每一处结构）：

1. **客观测量不许模型碰。** 词数、wpm、停顿次数、语速滑窗全部由本文件的纯函数算。
   模型看不到这些数字的「决定权」，它只能看到我们算完之后的结果用于写点评。

2. **分维 band 由模型给，但必须过校验器。** 模型输出 1–9、0.5 步进的 band，
   且每条判断都要挂原文引文。不合规就重试一次，仍不合规**抛错**。
   绝不「取个差不多的值」——一份成绩单里只要有一个数字是猜的，整份就不可信了。

3. **总分只能由纯函数算。** `derive_overall()` 拿三个分维 band 算均值再按官方规则
   四舍五入到 0.5。模型无权指定总分，连建议权都没有。

关于「三维」而不是「四维」：雅思口语官方是 FC / LR / GRA / P 四维，其中发音（P）
需要音素级引擎才能测。本项目**没有**音素引擎，所以发音维度明确返回 unavailable，
总分按三维均值估算，并在报告里标注「不含发音」。这不是缺陷隐瞒，是诚实标注——
把三维均值冒充分数会让用户拿它去对标真实考试，那是误导。
"""
from __future__ import annotations

import json
import math
import re
import sqlite3
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from threading import Lock

from app.core.config import settings
from app.prompts.ielts_assessment import MODE_GUIDANCE, PROMPT_VERSION, SYSTEM_PROMPT
from app.services import answer_frames, synonyms
from app.services.http_client import get_client

CST = timezone(timedelta(hours=8))
DATA_DIR = Path(__file__).resolve().parents[2] / "data"
DB_PATH = DATA_DIR / "yanlian.db"

_db_lock = Lock()

# ------------------------------------------------------------------ 维度定义

DIMENSIONS: tuple[dict, str] = (
    {
        "key": "fc",
        "label_en": "Fluency & Coherence",
        "label_cn": "流利与连贯",
        "source": "assessed+measured",
    },
    {
        "key": "lr",
        "label_en": "Lexical Resource",
        "label_cn": "词汇资源",
        "source": "assessed",
    },
    {
        "key": "gra",
        "label_en": "Grammatical Range & Accuracy",
        "label_cn": "语法多样性与准确性",
        "source": "assessed",
    },
)

DIMENSION_KEYS = tuple(item["key"] for item in DIMENSIONS)

# 官方 band descriptor 词汇表，索引 = floor(band)。
BAND_DESCRIPTORS = (
    "Non User",              # 1
    "Intermittent User",     # 2
    "Extremely Limited User",  # 3
    "Limited User",          # 4
    "Modest User",           # 5
    "Competent User",        # 6
    "Good User",             # 7
    "Very Good User",        # 8
    "Expert User",           # 9
)

# 语速的合理性区间（英文口语，词/分钟）。
# 低于 90 基本是边想边说，高于 220 在雅思里会被判「过快影响清晰度」。
WPM_COMFORT_LOW = 110
WPM_COMFORT_HIGH = 180

LONG_PAUSE_SEC = 1.0      # 统计 long pause 的门槛
GAP_MARKER_SEC = 1.5      # Part 2 里标记为「卡住了」的门槛
WINDOW_SEC = 15.0         # 语速滑窗宽度
WINDOW_STEP_SEC = 5.0     # 滑窗步长


# ------------------------------------------------------------------ 纯函数：词与语速

# 英文词：字母起头，允许内部连字符/撇号（well-known / don't）；
# 纯数字也算一个词（"2020" 在雅思里是词）。中文汉字不计入英文词数。
_WORD_RE = re.compile(r"[A-Za-z0-9]+(?:['\u2019-][A-Za-z0-9]+)*")
_CJK_RE = re.compile(r"[\u4e00-\u9fff]")


def count_english_words(text: str) -> int:
    """数英文词数。中文字符不计入——这是「不能把中文字数当 wpm 用」的落地实现。"""
    if not text:
        return 0
    return len(_WORD_RE.findall(text))


def has_cjk(text: str) -> bool:
    """是否存在中文。用于识别「用中文模型转写了英文」这类错配。"""
    return bool(_CJK_RE.search(text or ""))


def _word_spans(words: list[dict]) -> list[tuple[float, float]]:
    """把 Vosk 的词级结果压成 (start, end) 列表，丢掉残缺项。"""
    spans: list[tuple[float, float]] = []
    for item in words or ():
        try:
            start = float(item["start"])
            end = float(item["end"])
        except (KeyError, TypeError, ValueError):
            continue
        if end > start >= 0:
            spans.append((start, end))
    spans.sort(key=lambda pair: pair[0])
    return spans


def wpm_stats(
    words: list[dict],
    transcript: str,
    duration_sec: float,
) -> dict:
    """英文语速与停顿。

    返回的每一项都可以为 None（拿不到就是拿不到，不填假数字）。

    wpm_avg 用词数 / 有效说话时长；滑窗统计只统计**完整落在说话区间内**的窗口，
    否则静音段会把 min 拉到接近 0，用户会以为自己语速崩了，其实是没说话。
    """
    word_count = count_english_words(transcript)
    total = max(0.1, float(duration_sec or 0))

    spans = _word_spans(words)
    if spans:
        span_start = spans[0][0]
        span_end = spans[-1][1]
        speech_span = max(0.1, span_end - span_start)
    else:
        span_start = 0.0
        speech_span = total

    result = {
        "words": word_count,
        "duration_sec": round(total, 1),
        "speech_span_sec": round(speech_span, 1),
        "wpm_avg": None,
        "wpm_min_15s": None,
        "wpm_max_15s": None,
        "pause_long_count": None,
        "pause_max_ms": None,
        "speech_ratio": None,
    }

    if word_count <= 0:
        return result

    # 没有词级时间戳时，只能用总时长兜底算一个平均语速。
    # 这时的 speech_ratio / 停顿类指标一律留 None，因为算不出来。
    if not spans:
        result["wpm_avg"] = round(word_count / total * 60)
        return result

    voiced = sum(end - start for start, end in spans)
    result["speech_ratio"] = round(min(1.0, max(0.0, voiced / total)), 2)
    # 用「有声音的时长」而不是总时长算语速，才不会被开头结尾的沉默拉低。
    result["wpm_avg"] = round(word_count / max(0.1, voiced) * 60)

    # 停顿
    gaps = [
        spans[i + 1][0] - spans[i][1]
        for i in range(len(spans) - 1)
        if spans[i + 1][0] > spans[i][1]
    ]
    if gaps:
        result["pause_long_count"] = sum(1 for gap in gaps if gap >= LONG_PAUSE_SEC)
        result["pause_max_ms"] = round(max(gaps) * 1000)

    # 15 秒滑窗。说话区间不足一个窗口时不给 min/max（给了也是假的）。
    if speech_span >= WINDOW_SEC:
        window_counts: list[int] = []
        cursor = span_start
        while cursor + WINDOW_SEC <= span_start + speech_span + 1e-6:
            limit = cursor + WINDOW_SEC
            count = sum(1 for start, _end in spans if cursor <= start < limit)
            window_counts.append(count)
            cursor += WINDOW_STEP_SEC
        # 少于 2 个窗口说明变化趋势没有意义，不如不给
        if len(window_counts) >= 2:
            result["wpm_min_15s"] = round(min(window_counts) / WINDOW_SEC * 60)
            result["wpm_max_15s"] = round(max(window_counts) / WINDOW_SEC * 60)

    return result


def part2_stats(
    words: list[dict],
    speak_sec: float,
    target_sec: float = 120.0,
    prep_sec_used: float | None = None,
) -> dict | None:
    """Part 2 长独白的分段数据：说了多久、在哪几处卡住、准备了多久。

    gap_markers 只在 Part 2 有意义——Part 1 每问十几秒，标出来全是标记。
    """
    if not speak_sec and not words:
        return None
    spans = _word_spans(words)
    markers: list[dict] = []
    for i in range(len(spans) - 1):
        gap = spans[i + 1][0] - spans[i][1]
        if gap >= GAP_MARKER_SEC:
            markers.append({"at_sec": round(spans[i][1], 1), "ms": round(gap * 1000)})
    # 只保留最长的 5 处，多了页面上没法看
    markers.sort(key=lambda item: item["ms"], reverse=True)
    return {
        "speak_sec": round(max(0.0, float(speak_sec or 0)), 1),
        "target_sec": round(float(target_sec), 1),
        "gap_markers": markers[:5],
        "prep_sec_used": None if prep_sec_used is None else round(float(prep_sec_used), 1),
    }


# ------------------------------------------------------------------ 纯函数：band 换算


def normalize_band(value) -> float | None:
    """校验并规整 band。不合法返回 None，调用方据此重试或报错。

    雅思 band 只有 1.0–9.0、0.5 步进这一种合法形态。
    模型给出 6.7 / 7 / "6.5" / 10 都要在这里被拦住。
    """
    if isinstance(value, bool):  # bool 是 int 的子类，先排掉
        return None
    if isinstance(value, str):
        try:
            value = float(value.strip())
        except ValueError:
            return None
    if not isinstance(value, (int, float)):
        return None
    number = float(value)
    if math.isnan(number) or math.isinf(number):
        return None
    if not (1.0 <= number <= 9.0):
        return None
    doubled = number * 2
    if abs(doubled - round(doubled)) > 1e-6:  # 不是 0.5 的整数倍
        return None
    return round(doubled) / 2


def derive_overall(bands: dict[str, float], target_band: float | None = None) -> dict:
    """由三个分维 band 算总分。**模型无权指定总分，一律走这里。**

    官方规则：均分按最近的 0.5 取整，落在 .25 进位到 .5、落在 .75 进位到下一个整分。
    实现上 `floor(mean*2 + 0.5)/2` 正好等价，已验证 6.25→6.5、6.75→7.0、6.3→6.5。
    """
    usable = [
        normalize_band(bands.get(key))
        for key in DIMENSION_KEYS
        if bands.get(key) is not None
    ]
    usable = [value for value in usable if value is not None]
    if not usable:
        raise ValueError("没有任何一个有效维度的 band，无法计算总分")

    mean = sum(usable) / len(usable)
    band = math.floor(mean * 2 + 0.5) / 2
    band = max(1.0, min(9.0, band))

    descriptor = BAND_DESCRIPTORS[max(1, min(9, int(math.floor(band)))) - 1]
    rule = (
        f"三个维度均值 {mean:.2f}，按最近 0.5 取整得 {band:g}。"
        "发音维度未评估（无音素引擎），故本分数为三维估算，低于官方四维口径。"
    )
    result = {
        "band": band,
        "mean": round(mean, 2),
        "rule": rule,
        "descriptor": descriptor,
        "dimension_count": len(usable),
        "excludes": ["pronunciation"],
    }
    if target_band is not None:
        normalized_target = normalize_band(target_band)
        if normalized_target is not None:
            result["target_band"] = normalized_target
            result["gap"] = round(normalized_target - band, 1)
    return result


def band_pos(band: float) -> float:
    """band → 0–100 百分比位置，与前端 BandBar 的 (b-1)/8 映射一致。"""
    return (max(1.0, min(9.0, band)) - 1) / 8 * 100


# ------------------------------------------------------------------ 模型：分维判断

_SYSTEM_PROMPT = SYSTEM_PROMPT

_USER_TEMPLATE = """题型：{mode_label}
本模式评分重点：{mode_guidance}
题目：{topic}

考生转写：
\"\"\"
{transcript}
\"\"\"

客观测量（已算好，供你参考，不要改动这些数字）：
{measured}

请返回 JSON：
{{
  "dimensions": [
    {{"key": "fc",  "band": 6.5, "comment": "中文点评", "evidence": ["原文引文"]}},
    {{"key": "lr",  "band": 6.0, "comment": "...", "evidence": ["..."]}},
    {{"key": "gra", "band": 5.5, "comment": "...", "evidence": ["..."]}}
  ],
  "corrections": [
    {{"original": "原文", "revised": "改写", "reason": "中文原因", "type": "grammar"}}
  ],
  "highlights": ["做得好的地方"],
  "improvements": ["下一步最该改的一件事"],
  "sample_answer": "一段符合该题目的 band 7 示范答案：{sample_hint}",
  "next_task": "下一次练习的具体建议，一句话"
}}"""

_MODE_LABELS = {
    "mock": "完整模考（Part 1–3）",
    "drill_p1": "Part 1 快练（日常问答）",
    "drill_p2": "Part 2 长独白（cue card）",
    "drill_p3": "Part 3 深入讨论",
}

# 示范答案的长度要求，必须与 SAMPLE_WORDS 的闸门区间相容：
# 只写「120 词左右」时，Part 1 会拿到一段两分钟的独白——那是教错人，不是示范。
_SAMPLE_HINT = {
    "drill_p1": "3–5 句、40–70 词，Part 1 的答案要短，不要写成独白",
    "drill_p3": "4–6 句、60–100 词，给出观点加一个理由",
    "drill_p2": "120 词左右，按 cue card 的四条提示推进",
    "mock": "120 词左右，按 cue card 的四条提示推进",
}
_SAMPLE_HINT_DEFAULT = "80 词左右"


def _evidence_supported(quote: str, transcript: str) -> bool:
    """引文是否真的能在转写里找到。

    先试逐字包含；对不上就退一步看关键词覆盖率，因为模型常把标点、
    大小写、「um」「well」这类填充词改掉，逐字比对会误杀真引文。
    """
    quote_norm = re.sub(r"\s+", " ", (quote or "").strip().lower())
    text_norm = re.sub(r"\s+", " ", (transcript or "").strip().lower())
    if len(quote_norm) < 3:
        return False
    if quote_norm in text_norm:
        return True
    quote_words = [w for w in _WORD_RE.findall(quote_norm) if len(w) >= 3]
    if len(quote_words) < 2:
        return False
    text_words = set(_WORD_RE.findall(text_norm))
    hits = sum(1 for word in quote_words if word in text_words)
    return hits / len(quote_words) >= 0.6


def _validate_dimensions(raw, transcript: str) -> tuple[list[dict], list[str]]:
    """校验模型返回的分维结果。

    返回 (合法的维度列表, 问题列表)。问题列表非空代表这次调用不可用，需要重试。
    """
    problems: list[str] = []
    if not isinstance(raw, list):
        return [], ["dimensions 不是数组"]

    by_key: dict[str, dict] = {}
    for item in raw:
        if isinstance(item, dict) and item.get("key") in DIMENSION_KEYS:
            by_key[str(item["key"])] = item

    result: list[dict] = []
    for meta in DIMENSIONS:
        key = meta["key"]
        item = by_key.get(key)
        if item is None:
            problems.append(f"缺少维度 {key}")
            continue
        band = normalize_band(item.get("band"))
        if band is None:
            problems.append(f"{key} 的 band={item.get('band')!r} 不是 1–9 的 0.5 倍数")
            continue
        comment = str(item.get("comment") or "").strip()
        if not comment:
            problems.append(f"{key} 缺 comment")

        # 引文逐条验真：对不上的直接丢掉，不让它出现在成绩单上。
        evidences: list[str] = []
        for quote in item.get("evidence") or ():
            text = str(quote).strip()
            if _evidence_supported(text, transcript):
                evidences.append(text)

        result.append(
            {
                "key": key,
                "label_en": meta["label_en"],
                "label_cn": meta["label_cn"],
                "band": band,
                "source": meta["source"],
                "comment": comment,
                "evidence": evidences,
            }
        )
    return result, problems


async def _call_model(transcript: str, mode: str, topic: str, measured: dict, *, strict: bool) -> dict:
    if not settings.deepseek_api_key:
        raise RuntimeError("尚未配置 DEEPSEEK_API_KEY，雅思评分不可用")

    user_content = _USER_TEMPLATE.format(
        mode_label=_MODE_LABELS.get(mode, mode),
        mode_guidance=MODE_GUIDANCE.get(mode, MODE_GUIDANCE["default"]),
        topic=topic or "（未提供题目）",
        transcript=transcript,
        measured=json.dumps(measured, ensure_ascii=False),
        sample_hint=_SAMPLE_HINT.get(mode, _SAMPLE_HINT_DEFAULT),
    )
    if strict:
        user_content += (
            "\n\n上一次返回的 band 不合规。这次必须严格遵守："
            "band 只能取 1.0/1.5/2.0/.../9.0 这类 0.5 的整数倍，且必须是 JSON 数字。"
        )

    headers = {
        "Authorization": f"Bearer {settings.deepseek_api_key}",
        "Content-Type": "application/json",
    }
    payload = {
        "model": settings.deepseek_model,
        "temperature": 0.2,
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": _SYSTEM_PROMPT},
            {"role": "user", "content": user_content},
        ],
    }
    response = await get_client().post(
        f"{settings.deepseek_base_url.rstrip('/')}/chat/completions",
        headers=headers,
        json=payload,
    )
    response.raise_for_status()
    content = response.json()["choices"][0]["message"]["content"]
    try:
        return json.loads(content)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"模型返回的不是合法 JSON：{str(exc)[:120]}") from exc


async def assess_dimensions(
    transcript: str,
    mode: str = "drill_p2",
    topic: str = "",
    measured: dict | None = None,
) -> dict:
    """调模型出三维 band，过一次校验，不合规重试一次，仍不合规则抛错。

    抛错而不是编一个值，是因为成绩单的可信度是这个产品的全部价值。
    """
    measured = measured or {}
    # 只把模型**参考得上**的客观数字给它，且明确告诉它这些不可改。
    visible = {
        key: measured.get(key)
        for key in ("words", "wpm_avg", "pause_long_count", "speech_ratio")
        if measured.get(key) is not None
    }

    first = await _call_model(transcript, mode, topic, visible, strict=False)
    dimensions, problems = _validate_dimensions(first.get("dimensions"), transcript)
    if not problems:
        return {**first, "dimensions": dimensions, "retried": False}

    second = await _call_model(transcript, mode, topic, visible, strict=True)
    dimensions, problems = _validate_dimensions(second.get("dimensions"), transcript)
    if problems:
        raise RuntimeError(
            "评分结果不合规，已重试一次仍不通过：" + "；".join(problems[:4])
        )
    return {**second, "dimensions": dimensions, "retried": True}


# ------------------------------------------------------------------ 组装报告

_CORRECTION_TYPES = {"grammar", "vocab", "coherence"}


def _map_corrections(raw) -> list[dict]:
    if not isinstance(raw, list):
        return []
    result: list[dict] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        original = str(item.get("original") or "").strip()
        revised = str(item.get("revised") or "").strip()
        if not original or not revised or original == revised:
            continue
        kind = str(item.get("type") or "").strip().lower()
        entry = {
            "original": original,
            "revised": revised,
            "reason": str(item.get("reason") or "").strip(),
        }
        if kind in _CORRECTION_TYPES:
            entry["type"] = kind
        result.append(entry)
    return result[:6]


def _str_list(value, limit: int = 5) -> list[str]:
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, list):
        return []
    return [str(item).strip() for item in value if str(item).strip()][:limit]


# 示范答案的合法长度（英文词），按 mode 分开。
# Part 1 / Part 3 是两到四句的短答，Part 2 与模考是一段长独白。
# 这是**闸**不是目标：目标长度写在 prompt 里（见 _SAMPLE_HINT，与这里必须相容），
# 这里定义的是「短到没示范 / 长到教错人」的两条边界。
SAMPLE_WORDS: dict[str, tuple[int, int]] = {
    "drill_p1": (25, 100),
    "drill_p3": (25, 140),
    "drill_p2": (90, 400),
    "mock": (90, 400),
}
SAMPLE_WORDS_DEFAULT = (25, 400)


def _clean_sample_answer(raw, mode: str) -> str | None:
    """示范答案的两道闸，任一不过就返回 None（前端整块不渲染）。

    1. 语言闸：出现汉字说明模型把答案写成了中文（或翻了中文再翻回来），
       考生拿到手是一段没法跟读的文本，比没有更糟。
    2. 长度闸：Part 1 给一段 200 词的「示范」会让人以为 Part 1 要讲两分钟；
       Part 2 给 40 词则等于没示范。按 mode 定长，越界一律丢弃。
    """
    text = str(raw or "").strip()
    if not text:
        return None
    if has_cjk(text):
        return None
    low, high = SAMPLE_WORDS.get(mode, SAMPLE_WORDS_DEFAULT)
    if not (low <= count_english_words(text) <= high):
        return None
    return text


# 教研范文的合法区间。它是机构写好的 250–320 词独白，比 AI 现写的更稳，
# 所以只拦「明显不像 Part 2 独白」的两端，不做 mode 细分。
REFERENCE_WORDS = (150, 520)


def _clean_reference(raw) -> str | None:
    """教研范文的闸：中文一律丢弃，长度必须像一段 Part 2 独白。

    这份文本来自题库文件（人工/机构编写），不是模型输出，所以不做「重试」，
    不合格就当没有——宁可不给范例，也不能给一段错的范例。
    """
    text = str(raw or "").strip()
    if not text or has_cjk(text):
        return None
    low, high = REFERENCE_WORDS
    return text if low <= count_english_words(text) <= high else None


# 当前模式 → 下一次该练的模式。
# 模考是「诊断」，诊断完要落回具体的一道题上，所以模考之后推荐 Part 2 快练
# （练的就是这次那张 cue card，见 next_task.script_id）。
# 其余模式原样返回：这一轮要消掉的是「硬编码跳 drill_p2」，不是重新设计路径。
_NEXT_MODE = {
    "mock": "drill_p2",
    "drill_p1": "drill_p1",
    "drill_p2": "drill_p2",
    "drill_p3": "drill_p3",
}
NEXT_MODE_DEFAULT = "drill_p1"


def next_task_payload(text, mode: str, script_id: str | None) -> dict | None:
    """「下次练什么」的可执行契约：文案 + 模式 + 具体题目。

    以前只回 {"text": str}，前端只能硬编码跳 drill_p2：做完 Part 1 的人点
    「就练这个」被送去练 Part 2，而那段文案讲的是 Part 1 的事。
    mode / script_id 只能由后端给——只有后端知道这次用的是哪张卡。
    """
    body = str(text or "").strip()
    if not body:
        return None
    return {
        "text": body,
        "mode": _NEXT_MODE.get(mode, NEXT_MODE_DEFAULT),
        "script_id": script_id or None,
    }


def build_report(
    *,
    transcript: str,
    assessed: dict,
    measured: dict,
    mode: str,
    topic: str,
    target_band: float | None = None,
    audio_url: str | None = None,
    part2: dict | None = None,
    duration_sec: float = 0.0,
    text_mode: bool = False,
    record_id: str | None = None,
    script_id: str | None = None,
    reference_answer: str | None = None,
    answer_frame: dict | None = None,
) -> dict:
    """把校验过的分维结果 + 客观测量拼成前端契约（IeltsReport）。"""
    dimensions = assessed["dimensions"]
    overall = derive_overall({item["key"]: item["band"] for item in dimensions}, target_band)

    pronunciation = {
        "status": "unavailable",
        "reason_code": "no_phoneme_engine",
        "note": "发音评分需要音素级识别引擎，当前未接入，因此不计入总分。",
        "metrics": {
            "wpm": measured.get("wpm_avg"),
            "long_pause_count": measured.get("pause_long_count"),
            "speech_ratio": measured.get("speech_ratio"),
        },
    }

    meta = {
        "asr": "vosk-en-us-0.15",
        "assessor": settings.deepseek_model,
        "rubric_version": "ielts-3dim-v1",
        "prompt_version": PROMPT_VERSION,
        "text_mode": bool(text_mode),
        "synced": bool(record_id),
        "dimension_count": overall["dimension_count"],
        "band_estimated": True,
    }

    return {
        "id": record_id or None,
        "mode": mode,
        "created_at": _now(),
        "duration_sec": round(float(duration_sec or measured.get("duration_sec") or 0), 1),
        "topic": topic or None,
        "transcript": transcript,
        "audio_url": audio_url,
        "overall": overall,
        "dimensions": dimensions,
        "pronunciation": pronunciation,
        "measured": measured,
        "part2": part2,
        "corrections": _map_corrections(assessed.get("corrections")),
        "highlights": _str_list(assessed.get("highlights")),
        "improvements": _str_list(assessed.get("improvements")),
        "sample_answer": _clean_sample_answer(assessed.get("sample_answer"), mode),
        # 教研范文（机经库自带）：与 AI 现写的示范答案并存，
        # 前者是稳定的对照样本，后者是针对这次转写的改法。
        "reference_answer": _clean_reference(reference_answer),
        # 答题骨架：Tell 型建议（「多练连贯」）之外，给出这类问题的实体结构。
        # 只对 Part 1 / Part 3 快练出现，模考为 None（见 answer_frames 的说明）。
        "answer_frame": answer_frames.clean_frame(answer_frame, mode),
        # 同义替换：考生用过、且剑 10–20 真题里出现过更具体说法的词。
        # 没有命中就是空数组，前端整节不渲染。
        "vocab_hints": synonyms.clean_hints(synonyms.hints(transcript)),
        "next_task": next_task_payload(assessed.get("next_task"), mode, script_id),
        "meta": meta,
    }


# ------------------------------------------------------------------ 存储

def _now() -> str:
    return datetime.now(CST).strftime("%Y-%m-%d %H:%M:%S")


def init_db() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    with _db_lock, sqlite3.connect(DB_PATH) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS ielts_records (
                id TEXT PRIMARY KEY,
                created_at TEXT NOT NULL,
                user_id TEXT,
                mode TEXT NOT NULL,
                topic TEXT,
                script_id TEXT,
                band REAL,
                duration_sec REAL,
                report TEXT NOT NULL,
                audio_url TEXT
            )
            """
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_ielts_user_created "
            "ON ielts_records(user_id, created_at DESC)"
        )
        # 用户偏好（目标分 / 考试日期）。B9 的落地：不再只存本地。
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS ielts_prefs (
                user_id TEXT PRIMARY KEY,
                exam_date TEXT,
                target_band REAL,
                updated_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS ielts_favorites (
                user_id TEXT NOT NULL,
                mode TEXT NOT NULL,
                script_id TEXT NOT NULL,
                created_at TEXT NOT NULL,
                PRIMARY KEY (user_id, mode, script_id)
            )
            """
        )
        conn.commit()


def list_favorites(user_id: str) -> list[dict]:
    init_db()
    with _db_lock, sqlite3.connect(DB_PATH) as conn:
        rows = conn.execute(
            "SELECT mode, script_id, created_at FROM ielts_favorites "
            "WHERE user_id = ? ORDER BY created_at DESC",
            (user_id,),
        ).fetchall()
    return [{"mode": row[0], "script_id": row[1], "created_at": row[2]} for row in rows]


def set_favorite(user_id: str, mode: str, script_id: str, favorite: bool) -> None:
    init_db()
    with _db_lock, sqlite3.connect(DB_PATH) as conn:
        if favorite:
            conn.execute(
                "INSERT OR IGNORE INTO ielts_favorites (user_id, mode, script_id, created_at) "
                "VALUES (?, ?, ?, ?)",
                (user_id, mode, script_id, _now()),
            )
        else:
            conn.execute(
                "DELETE FROM ielts_favorites WHERE user_id = ? AND mode = ? AND script_id = ?",
                (user_id, mode, script_id),
            )
        conn.commit()


def save_record(
    *,
    user_id: str,
    mode: str,
    topic: str,
    script_id: str | None,
    report: dict,
    audio_url: str | None,
) -> str:
    init_db()
    record_id = uuid.uuid4().hex[:16]
    with _db_lock, sqlite3.connect(DB_PATH) as conn:
        conn.execute(
            "INSERT INTO ielts_records "
            "(id, created_at, user_id, mode, topic, script_id, band, duration_sec, report, audio_url) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                record_id,
                report.get("created_at") or _now(),
                user_id,
                mode,
                topic,
                script_id,
                (report.get("overall") or {}).get("band"),
                report.get("duration_sec"),
                json.dumps(report, ensure_ascii=False),
                audio_url,
            ),
        )
        conn.commit()
    report["id"] = record_id
    report.setdefault("meta", {})["synced"] = True
    return record_id


def get_record(record_id: str, user_id: str) -> dict | None:
    init_db()
    with _db_lock, sqlite3.connect(DB_PATH) as conn:
        row = conn.execute(
            "SELECT report, mode FROM ielts_records WHERE id = ? AND user_id = ?",
            (record_id, user_id),
        ).fetchone()
    if not row:
        return None
    try:
        report = json.loads(row[0])
        # 数据库列是本次练习模式的权威来源，兼容未在 JSON 中保存 mode 的旧记录。
        report["mode"] = row[1]
        report["id"] = record_id
        report.setdefault("meta", {})["synced"] = True
        return report
    except json.JSONDecodeError:
        return None


def list_records(user_id: str, limit: int = 30) -> list[dict]:
    init_db()
    with _db_lock, sqlite3.connect(DB_PATH) as conn:
        rows = conn.execute(
            "SELECT id, created_at, mode, topic, band, duration_sec "
            "FROM ielts_records WHERE user_id = ? ORDER BY created_at DESC LIMIT ?",
            (user_id, max(1, min(100, limit))),
        ).fetchall()
    return [
        {
            "id": row[0],
            "created_at": row[1],
            "mode": row[2],
            "topic": row[3],
            "band": row[4],
            "duration_sec": row[5],
        }
        for row in rows
    ]


def get_stats(user_id: str) -> dict:
    """全量雅思练习统计；不受记录列表分页限制，日期沿用落库的北京时间。"""
    init_db()
    with _db_lock, sqlite3.connect(DB_PATH) as conn:
        total, days = conn.execute(
            "SELECT COUNT(*), COUNT(DISTINCT substr(created_at, 1, 10)) "
            "FROM ielts_records WHERE user_id = ?", (user_id,),
        ).fetchone()
        latest = conn.execute(
            "SELECT band, mode FROM ielts_records WHERE user_id = ? "
            "ORDER BY created_at DESC, rowid DESC LIMIT 1", (user_id,),
        ).fetchone()
    return {
        "days_practiced": days,
        "current_band": latest[0] if latest else None,
        "total_records": total,
        "last_mode": latest[1] if latest else None,
    }


def count_today(user_id: str, mode: str | None = None) -> int:
    """今天这个用户已经出过几次成绩（可限定 mode）。选题的轮次用它。

    为什么按「已落库的记录」数而不是按「打开页面的次数」：记录是唯一可靠的
    事实来源，前端刷新、后退、重进都会让页面级计数失真，而记录不会。
    """
    init_db()
    today = _now()[:10]
    with _db_lock, sqlite3.connect(DB_PATH) as conn:
        if mode:
            row = conn.execute(
                "SELECT COUNT(*) FROM ielts_records "
                "WHERE user_id = ? AND mode = ? AND substr(created_at, 1, 10) = ?",
                (user_id, mode, today),
            ).fetchone()
        else:
            row = conn.execute(
                "SELECT COUNT(*) FROM ielts_records "
                "WHERE user_id = ? AND substr(created_at, 1, 10) = ?",
                (user_id, today),
            ).fetchone()
    return int(row[0]) if row else 0


def count_records(user_id: str, mode: str | None = None) -> int:
    init_db()
    with _db_lock, sqlite3.connect(DB_PATH) as conn:
        if mode:
            row = conn.execute(
                "SELECT COUNT(*) FROM ielts_records WHERE user_id = ? AND mode = ?",
                (user_id, mode),
            ).fetchone()
        else:
            row = conn.execute(
                "SELECT COUNT(*) FROM ielts_records WHERE user_id = ?", (user_id,)
            ).fetchone()
    return int(row[0]) if row else 0


def weak_dimension(user_id: str, sample: int = 5) -> str | None:
    """最近几次里平均 band 最低的维度。用来决定「下次练什么」。"""
    init_db()
    with _db_lock, sqlite3.connect(DB_PATH) as conn:
        rows = conn.execute(
            "SELECT report FROM ielts_records WHERE user_id = ? "
            "ORDER BY created_at DESC LIMIT ?",
            (user_id, max(1, sample)),
        ).fetchall()
    totals: dict[str, list[float]] = {}
    for (blob,) in rows:
        try:
            payload = json.loads(blob)
        except json.JSONDecodeError:
            continue
        for item in payload.get("dimensions") or ():
            key = item.get("key")
            band = item.get("band")
            if key in DIMENSION_KEYS and isinstance(band, (int, float)):
                totals.setdefault(key, []).append(float(band))
    if not totals:
        return None
    averages = {key: sum(values) / len(values) for key, values in totals.items()}
    return min(averages, key=averages.get)


# ------------------------------------------------------------------ 偏好

def get_prefs(user_id: str) -> dict:
    init_db()
    with _db_lock, sqlite3.connect(DB_PATH) as conn:
        row = conn.execute(
            "SELECT exam_date, target_band FROM ielts_prefs WHERE user_id = ?", (user_id,)
        ).fetchone()
    if not row:
        return {}
    result: dict = {}
    if row[0]:
        result["exam_date"] = row[0]
    if row[1] is not None:
        result["target_band"] = row[1]
    return result


def save_prefs(user_id: str, exam_date: str | None, target_band: float | None) -> dict:
    init_db()
    current = get_prefs(user_id)
    next_date = exam_date if exam_date is not None else current.get("exam_date")
    next_band = target_band if target_band is not None else current.get("target_band")
    with _db_lock, sqlite3.connect(DB_PATH) as conn:
        conn.execute(
            "INSERT INTO ielts_prefs (user_id, exam_date, target_band, updated_at) "
            "VALUES (?, ?, ?, ?) "
            "ON CONFLICT(user_id) DO UPDATE SET "
            "exam_date = excluded.exam_date, target_band = excluded.target_band, "
            "updated_at = excluded.updated_at",
            (user_id, next_date, next_band, _now()),
        )
        conn.commit()
    return {"exam_date": next_date, "target_band": next_band}


# ------------------------------------------------------------------ 录音归属校验


def has_audio_for_user(filename: str, user_id: str) -> bool:
    """该录音文件是否属于这个用户。

    录音 URL 由本服务生成，文件名是不可枚举的 UUID；但仅有不可枚举还不够，
    必须校验归属，否则换个 ID 就能听别人录音。
    """
    init_db()
    with _db_lock, sqlite3.connect(DB_PATH) as conn:
        row = conn.execute(
            "SELECT 1 FROM ielts_records WHERE user_id = ? AND audio_url LIKE ? LIMIT 1",
            (user_id, f"%{filename}"),
        ).fetchone()
    return row is not None


# ------------------------------------------------------------------ 免费额度


# 未激活用户的可试练次数：**0**。
# 2026-12-02 产品决策：不再有任何免费赠送 / 免费试用，未激活只能用首页展示内容，
# 所有训练、评分、记录接口一律 403 NEED_ACTIVATION。
# 保留这两个常量（而不是删掉额度体系）是因为 quota 契约还在用：
# 前端靠 `unlimited` 判断「要不要拦」，靠 total/left 显示「还剩几次」，
# 已激活用户走 unlimited 分支，未激活用户这里恒为 0，不需要在每个页面各写一套判断。
FREE_MOCK_TOTAL = 0
FREE_DRILL_TOTAL = 0


def quota(user_id: str, activated: bool) -> dict:
    """额度快照。

    已激活 = 不限次数（产品承诺「有效期内不限 AI 次数」）。
    未激活 = 0 次（不再赠送体验），total / left 都返回 0 而不是 None，
    这样前端不需要为「没额度」和「没这个字段」写两套分支。
    """
    if activated:
        return {
            "activated": True,
            "unlimited": True,
            "mock_total": None,
            "mock_left": None,
            "drill_total": None,
            "drill_left": None,
        }
    mock_used = count_records(user_id, "mock")
    drill_used = count_records(user_id) - mock_used
    return {
        "activated": False,
        "unlimited": False,
        "mock_total": FREE_MOCK_TOTAL,
        "mock_left": max(0, FREE_MOCK_TOTAL - mock_used),
        "drill_total": FREE_DRILL_TOTAL,
        "drill_left": max(0, FREE_DRILL_TOTAL - drill_used),
    }

