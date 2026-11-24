"""朗读打分服务：AI 生成朗读文章 + 四维评分。

设计要点
--------
**准确度与完整度是两个不同的东西，必须分开算**：

- 准确度（precision）= 正确识别词数 / **识别出的总词数** → 衡量"读出来的对不对"
- 完整度（coverage） = 1 − **漏读词数** / 原文总词数   → 衡量"该读的读全了没有"

漏读会拉低完整度但不拉低准确度；多读（插话、重复）会拉低准确度但不拉低完整度；
读错（替换）只拉低准确度——用户"读了"那个字，只是读错了，不算没读完。
三个动作分别对应三种改法：读完、读准、别加词。如果把三者合并成一个"正确率"，
用户被判低分时无法知道自己该改什么。

**发音维度不给分**：本项目没有音素级评测能力。硬用 ASR 置信度冒充发音分，
会让同一用户换麦克风就掉一档分——不可解释的数字比没有数字更伤信任。
本模块返回 `pronunciation: null` 与三个客观测量，前端按"待开放"呈现。

流利度的两个分量
----------------
- 语速：中文按「字/分钟」（朗读舒适区 200-260），英文按「词/分钟」（130-170）
- 停顿：>0.8s 记为长停顿，越长越多分越低

语速过高不等于流利（那是赶），过低也不等于差（那是稳），所以用区间打分而非单调递增。
"""
from __future__ import annotations

import difflib
import re
from typing import Any

from app.services.chinese_service import _deepseek_json

# ---------------------------------------------------------------- 参数枚举

LANGUAGES: dict[str, dict[str, str]] = {
    "zh": {"label": "中文", "unit": "字", "sample_rate": "字/分钟"},
    "en": {"label": "English", "unit": "词", "sample_rate": "词/分钟"},
}

LEVELS: dict[str, dict[str, Any]] = {
    "a2": {"label": "入门", "cefr": "A2", "desc": "常用词、短句，适合恢复语感"},
    "b1": {"label": "初级", "cefr": "B1", "desc": "日常话题，句式简单但有变化"},
    "b2": {"label": "中级", "cefr": "B2", "desc": "抽象话题，含从句与连接词"},
    "c1": {"label": "高级", "cefr": "C1", "desc": "议论性内容，长句与低频词"},
}

TOPICS: dict[str, dict[str, str]] = {
    "daily": {"zh": "日常生活", "en": "Everyday life"},
    "campus": {"zh": "校园学习", "en": "Campus & study"},
    "work": {"zh": "职场沟通", "en": "Workplace"},
    "travel": {"zh": "旅行出行", "en": "Travel"},
    "tech": {"zh": "科技与社会", "en": "Technology & society"},
    "environment": {"zh": "环境与可持续", "en": "Environment"},
    "culture": {"zh": "文化与习俗", "en": "Culture & customs"},
    "health": {"zh": "健康与运动", "en": "Health & fitness"},
}

# 字数档位：中文按字、英文按词，这样两个语言的"读多久"才可比
LENGTHS: dict[str, dict[str, int]] = {
    "short": {"zh": 120, "en": 90, "minutes": 1},
    "medium": {"zh": 200, "en": 150, "minutes": 2},
    "long": {"zh": 300, "en": 220, "minutes": 3},
}

STYLES: dict[str, dict[str, str]] = {
    "narrative": {"zh": "叙述", "en": "Narrative"},
    "expository": {"zh": "说明", "en": "Expository"},
    "argumentative": {"zh": "议论", "en": "Argumentative"},
}

# ---------------------------------------------------------------- 文章生成


def _length_spec(language: str, length: str) -> tuple[int, int, int]:
    """返回 (目标字数, 允许下限, 允许上限)。"""
    conf = LENGTHS.get(length, LENGTHS["medium"])
    target = conf.get(language, conf["zh"])
    return target, int(target * 0.8), int(target * 1.2)


async def generate_reading(
    language: str = "zh",
    topic: str = "daily",
    level: str = "b1",
    length: str = "medium",
    style: str = "narrative",
    topic_hint: str = "",
) -> dict:
    """生成一篇适合朗读的文章。

    为什么由后端生成而不是前端随机拼
    --------------------------------
    1. 必须保证文章"可朗读"：没有生僻专名、没有数字串、句子长度可控——
       这些是 ASR 与评分的前提，随机拼接做不到；
    2. 生成结果要带上难度与关键词，供评分时判断"读错的是难词还是常用词"；
    3. 同一篇文章要能复现（存进记录），便于用户回看与对比。
    """
    lang = language if language in LANGUAGES else "zh"
    lv = LEVELS.get(level, LEVELS["b1"])
    tl = TOPICS.get(topic, TOPICS["daily"])
    st = STYLES.get(style, STYLES["narrative"])
    target, low, high = _length_spec(lang, length)
    unit = LANGUAGES[lang]["unit"]

    is_zh = lang == "zh"
    topic_name = tl["zh"] if is_zh else tl["en"]
    extra = f"\n用户额外要求：{topic_hint.strip()}" if topic_hint.strip() else ""

    if is_zh:
        system = (
            "你是一名朗读训练材料编辑，擅长写出**念出来好听、断句清楚**的短文。"
            "只返回 JSON，不要 Markdown。"
        )
        user = f"""请写一篇适合朗读练习的中文短文。

主题：{topic_name}
难度：{lv['cefr']}（{lv['label']}）—— {lv['desc']}
文体：{st['zh']}
长度：{target} 字左右（{low}–{high} 字之间）{extra}

硬性要求（违反会直接影响朗读评分的准确性）：
1. **不要出现专有名词、人名、地名、品牌名、缩写**——识别引擎会错，会冤枉用户
2. **不要出现连续数字、年份、百分比、金额**——同样容易识别错
3. 句子长度控制在 15–25 字，长句要拆开，**按呼吸节奏断句**
4. 用常用词；难词不超过 3 个，且必须是这个难度应该掌握的
5. 内容要有起承转合，读起来有起伏，不要是平铺直叙的清单
6. 不要写标题行以外的任何说明文字

返回 JSON，字段：
- title：标题，12 字以内，不含标点
- body：正文，{low}–{high} 字，段落之间用 \\n\\n 分隔
- keywords：3–5 个本文最该读准的词（用于提示发音重点）
- difficulty_note：一句话说明这篇的难点在哪，20 字以内"""
    else:
        system = (
            "You write short read-aloud passages for English learners. "
            "They must sound natural when spoken and be easy to follow by ear. "
            "Return JSON only, no Markdown."
        )
        user = f"""Write a short English passage for read-aloud practice.

Topic: {topic_name}
Level: {lv['cefr']} ({lv['desc']})
Style: {st['en']}
Length: about {target} words (between {low} and {high}){extra}

Hard constraints (they directly affect scoring accuracy):
1. NO proper nouns, names of people/places, brand names, or abbreviations — the recognizer will get them wrong and the learner will be penalised unfairly.
2. NO long digit strings, years, percentages, or currency amounts — same reason.
3. Keep sentences 8–16 words. Break long ones. Write for breathing rhythm.
4. Use common vocabulary. At most 3 challenging words, and they must fit the level.
5. Give it a shape: a beginning, a turn, an ending. Not a flat list.
6. No commentary outside the JSON.

Return JSON with:
- title: under 8 words, no punctuation
- body: the passage, {low}–{high} words, separate paragraphs with \\n\\n
- keywords: 3–5 words from the passage that are most worth pronouncing carefully
- difficulty_note: one sentence (under 15 words) on where the difficulty lies"""

    result = await _deepseek_json(system, user)
    body = str(result.get("body") or "").strip()
    if not body:
        raise RuntimeError("文章生成失败：模型未返回正文，请重试。")

    spoken_len = _count_units(lang, body)
    return {
        "language": lang,
        "topic": topic,
        "topic_label": tl["zh"],
        "level": level if level in LEVELS else "b1",
        "level_label": lv["label"],
        "cefr": lv["cefr"],
        "style": st["zh"],
        "title": str(result.get("title") or tl["zh"]).strip(),
        "body": body,
        "word_count": spoken_len,
        "unit": unit,
        "target_count": target,
        "keywords": [str(k).strip() for k in (result.get("keywords") or []) if str(k).strip()][:5],
        "difficulty_note": str(result.get("difficulty_note") or "").strip(),
        "estimated_duration_sec": max(30, round(spoken_len / (240 if is_zh else 150) * 60)),
    }


# ---------------------------------------------------------------- 分词与对齐

_ZH_PUNCT = "，。！？、；：“”‘’（）《》…—,．!?;:\"'()"


def _clean_zh(text: str) -> str:
    return "".join(ch for ch in text if ch.strip() and ch not in _ZH_PUNCT)


def _clean_en(text: str) -> str:
    """英文只保留字母、数字与撇号，统一小写后按空格切分。"""
    lowered = text.lower().replace("’", "'")
    lowered = re.sub(r"[^a-z0-9'\s]", " ", lowered)
    return re.sub(r"\s+", " ", lowered).strip()


def _count_units(language: str, text: str) -> int:
    if language == "zh":
        return len(_clean_zh(text))
    return len(_clean_en(text).split()) if _clean_en(text) else 0


def _tokens(language: str, text: str) -> list[str]:
    if language == "zh":
        return list(_clean_zh(text))
    cleaned = _clean_en(text)
    return cleaned.split() if cleaned else []


def _join(language: str, tokens: list[str]) -> str:
    return "".join(tokens) if language == "zh" else " ".join(tokens)


# 错读清单里单条最多显示多少个单位。
# 如果用户整段读成了别的内容，difflib 会吐出一个横跨上百个单位的替换区间，
# 原样展示就是一面墙——既看不懂也没法照着改。截断后仍保留"这里偏离了原文"的信息。
_CLIP_UNITS = 24


def _clip(language: str, tokens: list[str]) -> tuple[str, bool]:
    """返回 (可展示文本, 是否被截断)。"""
    if len(tokens) <= _CLIP_UNITS:
        return _join(language, tokens), False
    return _join(language, tokens[:_CLIP_UNITS]) + "…", True


def align_reading(language: str, reference: str, transcript: str) -> dict:
    """把原文与识别结果做序列对齐，算出准确度、完整度与错读清单。

    用精确率/召回率而不是单一"正确率"，是因为两者指向完全不同的改进动作：
    准确度低 → 该读准；完整度低 → 该读完。
    """
    ref_tokens = _tokens(language, reference)
    hyp_tokens = _tokens(language, transcript)
    if not ref_tokens:
        return {
            "accuracy": 0.0,
            "completeness": 0.0,
            "ref_count": 0,
            "spoken_count": len(hyp_tokens),
            "matched_count": 0,
            "errors": [],
        }

    matcher = difflib.SequenceMatcher(None, ref_tokens, hyp_tokens, autojunk=False)
    matched = 0
    dropped = 0  # 只统计"该读而没读"，读错不算漏读
    errors: list[dict] = []
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            matched += i2 - i1
            continue
        if tag == "delete":  # 原文有、识别没有 → 漏读
            dropped += i2 - i1
            expected, expected_cut = _clip(language, ref_tokens[i1:i2])
            errors.append({
                "type": "miss",
                "expected": expected,
                "expected_len": i2 - i1,
                "heard": "",
                "index": i1,
                "truncated": expected_cut,
            })
        elif tag == "insert":  # 识别有、原文没有 → 多读/插话
            heard, heard_cut = _clip(language, hyp_tokens[j1:j2])
            errors.append({
                "type": "extra",
                "expected": "",
                "expected_len": 0,
                "heard": heard,
                "index": i1,
                "truncated": heard_cut,
            })
        else:  # replace → 读错
            # 原文 2 个字读成 1 个，多出来的那一个算漏读，否则完整度会虚高
            dropped += max(0, (i2 - i1) - (j2 - j1))
            expected, expected_cut = _clip(language, ref_tokens[i1:i2])
            heard, heard_cut = _clip(language, hyp_tokens[j1:j2])
            errors.append({
                "type": "wrong",
                "expected": expected,
                "expected_len": i2 - i1,
                "heard": heard,
                "index": i1,
                "truncated": expected_cut or heard_cut,
            })

    accuracy_raw = matched / len(hyp_tokens) if hyp_tokens else 0.0
    # 完整度只看漏读：读错的是"读得不准"，不是"没读完"。
    # 两个维度必须指向不同的改进动作，否则用户看到低分不知道改什么。
    completeness_raw = 1 - dropped / len(ref_tokens)
    return {
        "accuracy": round(min(1.0, max(0.0, accuracy_raw)), 4),
        "completeness": round(min(1.0, max(0.0, completeness_raw)), 4),
        "ref_count": len(ref_tokens),
        "spoken_count": len(hyp_tokens),
        "matched_count": matched,
        "dropped_count": dropped,
        # 错读清单按出现顺序，前端只展示前 8 条，避免长文变噪
        "errors": errors[:40],
    }


# ---------------------------------------------------------------- 三维打分


def _accuracy_score(raw: float, language: str) -> int:
    """把精确率映射为 0-100。

    识别引擎有基线误差（同音字、连读、口音），直接用原始精确率打分会把
    引擎的错算成用户读错。中文 small 模型基线约 93%，英文约 90% 记为满分线。
    """
    full_mark = 0.93 if language == "zh" else 0.90
    if raw >= full_mark:
        return 100
    if raw >= full_mark - 0.05:
        return int(round(85 + (raw - (full_mark - 0.05)) / 0.05 * 15))
    if raw >= 0.70:
        return int(round(68 + (raw - 0.70) / (full_mark - 0.05 - 0.70) * 17))
    return max(0, int(round(raw / 0.70 * 68)))


def _completeness_score(raw: float) -> int:
    """覆盖率直接映射：读全了就是 100，漏一半就是 50。

    这个维度不需要校准——漏读是用户真实行为，不是引擎误差。
    """
    return max(0, min(100, int(round(raw * 100))))


def _pace_score(language: str, unit_per_min: float) -> tuple[int, str]:
    """语速按区间打分：过快是"赶"，过慢是"卡"，都不给高分。"""
    if language == "zh":
        ideal, fast, slow = (200, 260), 320, 120
    else:
        ideal, fast, slow = (130, 170), 210, 80

    low, high = ideal
    if low <= unit_per_min <= high:
        return 100, f"语速 {unit_per_min:.0f}，处在朗读舒适区"
    if unit_per_min > high:
        if unit_per_min >= fast:
            return 62, f"语速 {unit_per_min:.0f}，明显偏快，听众跟不上"
        ratio = (fast - unit_per_min) / max(1, fast - high)
        return int(round(78 + ratio * 18)), f"语速 {unit_per_min:.0f}，略快，可以再稳一点"
    if unit_per_min <= slow:
        return 60, f"语速 {unit_per_min:.0f}，偏慢，读起来不够连贯"
    ratio = (unit_per_min - slow) / max(1, low - slow)
    return int(round(74 + ratio * 20)), f"语速 {unit_per_min:.0f}，偏慢但可接受"


def _fluency_score(
    language: str,
    unit_per_min: float,
    long_pauses: int,
    max_pause_ms: float,
    unit_count: int,
    silence_ratio: float,
) -> tuple[int, str]:
    pace, pace_note = _pace_score(language, unit_per_min)

    # 长停顿按"每 100 个单位的出现密度"判，避免长文天然停顿多而被误判。
    # 不足 100 个单位的短文退化为按绝对次数判（分母兜底为 1），
    # 否则一句 15 个词的录音里停 2 次会被算成密度 13，判罚过重。
    density = long_pauses / max(1, unit_count / 100)
    if density <= 0.6 and max_pause_ms < 1500:
        pause_score, pause_note = 100, f"{long_pauses} 次稍长停顿，整体连贯"
    elif density <= 1.2 and max_pause_ms < 2500:
        pause_score, pause_note = 84, f"{long_pauses} 次停顿，最长 {max_pause_ms/1000:.1f} 秒"
    elif density <= 2.2:
        pause_score, pause_note = 68, f"停顿偏多（{long_pauses} 次），节奏被打断"
    else:
        pause_score, pause_note = 52, f"停顿密集（{long_pauses} 次，最长 {max_pause_ms/1000:.1f} 秒），读得很吃力"

    # 有效发声比过低说明长时间静默（在找词/走神），单独扣一层
    if silence_ratio > 0.35:
        pause_score = max(40, pause_score - 12)
        pause_note += f"；有效发声仅 {round((1 - silence_ratio) * 100)}%"

    score = int(round(pace * 0.5 + pause_score * 0.5))
    return score, f"{pace_note}；{pause_note}"


def speech_stats(words: list[dict], duration_sec: float, unit_count: int) -> dict:
    """从词级时间戳取语速与停顿。没有时间戳时明确返回 unavailable，不猜。"""
    total = max(0.1, float(duration_sec or 0))
    if len(words) >= 2:
        try:
            span = max(0.1, float(words[-1]["end"]) - float(words[0]["start"]))
            pauses = [
                float(words[i + 1]["start"]) - float(words[i]["end"])
                for i in range(len(words) - 1)
            ]
            pauses = [p for p in pauses if p > 0]
        except (KeyError, TypeError, ValueError):
            span, pauses = 0.0, []
    else:
        span, pauses = 0.0, []

    if span <= 0:
        # 没有词级时间戳：只能给"平均语速"，停顿相关全部不可得
        return {
            "available": False,
            "duration_sec": round(total, 1),
            "unit_per_min": round(unit_count / total * 60) if total > 0 else 0,
            "long_pause_count": None,
            "max_pause_ms": None,
            "silence_ratio": None,
            "reason": "本次录音没有取得词级时间戳，停顿数据不可用",
        }

    long_pauses = [p for p in pauses if p > 0.8]
    return {
        "available": True,
        "duration_sec": round(total, 1),
        "speech_span_sec": round(span, 1),
        "unit_per_min": round(unit_count / span * 60) if span > 0 else 0,
        "long_pause_count": len(long_pauses),
        "max_pause_ms": round(max(pauses) * 1000, 0) if pauses else 0,
        "avg_pause_ms": round(sum(pauses) / len(pauses) * 1000, 0) if pauses else 0,
        "silence_ratio": round(max(0.0, 1 - span / total), 2),
    }


def evaluate_reading(
    language: str,
    reference: str,
    transcript: str,
    words: list[dict] | None = None,
    duration_sec: float = 0.0,
) -> dict:
    """四维评分。发音维度恒为 null——没有音素级评测就不给分。"""
    lang = language if language in LANGUAGES else "zh"
    unit = LANGUAGES[lang]["unit"]
    aligned = align_reading(lang, reference, transcript)
    spoken_units = aligned["spoken_count"] or _count_units(lang, transcript)
    stats = speech_stats(words or [], duration_sec, spoken_units)

    accuracy = _accuracy_score(aligned["accuracy"], lang)
    completeness = _completeness_score(aligned["completeness"])

    if stats["available"]:
        fluency, fluency_note = _fluency_score(
            lang,
            stats["unit_per_min"],
            stats["long_pause_count"] or 0,
            stats["max_pause_ms"] or 0,
            spoken_units,
            stats["silence_ratio"] or 0.0,
        )
    else:
        # 停顿不可得时，流利度只能由语速单独支撑，且必须标注为"仅语速"
        pace, pace_note = _pace_score(lang, stats["unit_per_min"])
        fluency = int(round(pace * 0.9))
        fluency_note = f"{pace_note}（本次仅有语速数据，停顿未计入）"

    # 总分只由三维构成，权重写死在这里，前端不重复计算
    total = int(round(accuracy * 0.4 + fluency * 0.35 + completeness * 0.25))

    if total >= 90:
        grade, grade_label = "excellent", "优秀"
    elif total >= 78:
        grade, grade_label = "good", "良好"
    elif total >= 65:
        grade, grade_label = "fair", "合格"
    else:
        grade, grade_label = "weak", "待提高"

    return {
        "language": lang,
        "total": total,
        "grade": grade,
        "grade_label": grade_label,
        "dimensions": [
            {
                "key": "accuracy",
                "name": "准确度",
                "name_en": "ACCURACY",
                "score": accuracy,
                "weight": 0.4,
                "source": "measured",
                "note": f"识别出 {aligned['spoken_count']} 个{ LANGUAGES[lang]['unit'] }，其中 {aligned['matched_count']} 个与原文一致",
            },
            {
                "key": "fluency",
                "name": "流利度",
                "name_en": "FLUENCY",
                "score": fluency,
                "weight": 0.35,
                "source": "measured" if stats["available"] else "partial",
                "note": fluency_note,
            },
            {
                "key": "completeness",
                "name": "完整度",
                "name_en": "COMPLETENESS",
                "score": completeness,
                "weight": 0.25,
                "source": "measured",
                "note": (
                    f"原文 {aligned['ref_count']} 个{unit}，无漏读"
                    if aligned["dropped_count"] == 0
                    else f"原文 {aligned['ref_count']} 个{unit}，漏读 {aligned['dropped_count']} 个"
                ),
            },
            {
                "key": "pronunciation",
                "name": "发音",
                "name_en": "PRONUNCIATION",
                "score": None,
                "weight": 0.0,
                "source": "unavailable",
                "note": "暂不评分：当前没有音素级发音评测能力",
            },
        ],
        "stats": stats,
        "alignment": {
            "ref_count": aligned["ref_count"],
            "spoken_count": aligned["spoken_count"],
            "matched_count": aligned["matched_count"],
            "dropped_count": aligned["dropped_count"],
            "errors": aligned["errors"][:8],
            "error_total": len(aligned["errors"]),
        },
        "transcript": transcript,
    }


# ---------------------------------------------------------------- AI 点评


async def review_reading(result: dict, passage: dict) -> dict:
    """基于已知的量化结果写点评。

    模型只负责"解释已经算出来的结论"，**不许推翻分数**——
    与朗读客观指标冲突时，以算法结果为准。
    """
    dims = {d["key"]: d for d in result["dimensions"]}
    errors = result["alignment"]["errors"]
    error_lines = []
    for item in errors[:6]:
        if item["type"] == "wrong":
            if item.get("truncated"):
                # 长区间说明整段偏离原文，此时逐字对照没有意义，直接说明范围
                error_lines.append(
                    f"从「{item['expected']}」起的 {item['expected_len']} 个字偏离原文"
                    f"（识别成了「{item['heard']}」）"
                )
            else:
                error_lines.append(f"「{item['expected']}」读成了「{item['heard']}」")
        elif item["type"] == "miss":
            error_lines.append(f"漏读「{item['expected']}」")
        else:
            error_lines.append(f"多读了「{item['heard']}」")

    system = (
        "你是一名朗读教练。你只解释已经算好的评分结果，"
        "不要推翻分数、不要发明新的错误、不要泛泛鼓励。"
        "只返回 JSON，所有内容用简体中文。"
    )
    user = f"""朗读材料：《{passage.get('title', '')}》（{passage.get('cefr', '')} 难度，共 {passage.get('word_count', 0)} {passage.get('unit', '字')}）

已有评分（不可推翻）：
- 总分 {result['total']}（{result['grade_label']}）
- 准确度 {dims['accuracy']['score']}：{dims['accuracy']['note']}
- 流利度 {dims['fluency']['score']}：{dims['fluency']['note']}
- 完整度 {dims['completeness']['score']}：{dims['completeness']['note']}

具体错读记录：
{chr(10).join(error_lines) if error_lines else '（没有明显错读）'}

请输出：
- summary：2 句话点评，先说最该改的一件事，再说明原因
- fixes：2-3 条具体到词的改进建议，每条一句话，
  必须引用上面错读记录里的具体词，不要写"多练习""注意发音"这类空话
- focus_word：下一遍最该盯住的一个词

返回 JSON：summary（字符串）、fixes（字符串数组）、focus_word（字符串）。"""

    try:
        data = await _deepseek_json(system, user)
    except Exception as exc:  # noqa: BLE001
        # 点评失败不能让整次朗读作废（分数已经算出来了），但也**不能静默**——
        # 静默的后果是所有用户都看不到点评，而日志里什么都没有，无从排查。
        print(f"[reading] AI 点评失败：{type(exc).__name__}: {exc}", flush=True)
        return {"summary": "", "fixes": [], "focus_word": "", "available": False}

    return {
        "summary": str(data.get("summary") or "").strip(),
        "fixes": [str(x).strip() for x in (data.get("fixes") or []) if str(x).strip()][:3],
        "focus_word": str(data.get("focus_word") or "").strip(),
        "available": True,
    }
