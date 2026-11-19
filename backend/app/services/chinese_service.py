"""中文口才训练服务。

评分策略：客观指标用算法算，主观评价交给 AI。
- 朗读：字准率、覆盖率、语速、停顿全部由识别结果计算，AI 只做点评与示范
- 自由表达：AI 评逻辑与内容，语速/停顿作为客观事实喂给 AI

这样报告里的每个分数都有可追溯的依据，而不是模型随口给的数字。
"""
from __future__ import annotations

import json
import sqlite3
import threading
import uuid
from datetime import datetime, timezone, timedelta
from pathlib import Path

from app.core.config import settings
from app.services.http_client import get_client

BACKEND_DIR = Path(__file__).resolve().parents[2]
DATA_DIR = BACKEND_DIR / "data"
DB_PATH = DATA_DIR / "yanlian.db"
MATERIALS_PATH = BACKEND_DIR / "app" / "data" / "materials.json"

CST = timezone(timedelta(hours=8))
_db_lock = threading.Lock()

_materials_cache: dict | None = None


# ----------------------------------------------------------------------------
# 素材库
# ----------------------------------------------------------------------------
def load_materials() -> dict:
    global _materials_cache
    if _materials_cache is not None:
        return _materials_cache
    data = json.loads(MATERIALS_PATH.read_text(encoding="utf-8"))
    _materials_cache = data
    return data


def list_boards() -> dict:
    data = load_materials()
    materials = data["materials"]
    boards = []
    for board in data["boards"]:
        items = [m for m in materials if m["board"] == board["key"]]
        boards.append({**board, "count": len(items)})
    return {"boards": boards, "free_boards": data["free_boards"]}


def list_materials(board: str | None = None) -> list[dict]:
    materials = load_materials()["materials"]
    if board:
        materials = [m for m in materials if m["board"] == board]
    # 列表不返回全文，减小响应体
    return [
        {
            "id": m["id"],
            "board": m["board"],
            "title": m["title"],
            "scenario": m["scenario"],
            "tags": m.get("tags", []),
            "est_seconds": m.get("est_seconds", 60),
            "word_count": len(m["text"]),
        }
        for m in materials
    ]


def get_material(material_id: str) -> dict | None:
    for item in load_materials()["materials"]:
        if item["id"] == material_id:
            return item
    return None


# ----------------------------------------------------------------------------
# DeepSeek 调用
# ----------------------------------------------------------------------------
async def _deepseek_json(system_prompt: str, user_prompt: str) -> dict:
    if not settings.deepseek_api_key:
        raise RuntimeError("尚未配置 DEEPSEEK_API_KEY。请先在 backend/.env 中填写密钥。")
    headers = {
        "Authorization": f"Bearer {settings.deepseek_api_key}",
        "Content-Type": "application/json",
    }
    payload = {
        "model": settings.deepseek_model,
        "temperature": 0.35,
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
    }
    response = await get_client().post(
        f"{settings.deepseek_base_url.rstrip('/')}/chat/completions",
        headers=headers,
        json=payload,
    )
    if response.status_code != 200:
        raise RuntimeError(f"AI 调用失败（{response.status_code}）：{response.text[:200]}")
    data = response.json()
    return json.loads(data["choices"][0]["message"]["content"])


# ----------------------------------------------------------------------------
# AI 生成题目（自由表达）
# ----------------------------------------------------------------------------
FREE_BOARD_HINTS = {
    "goal": "目标管理与拆解",
    "execution": "目标执行与推进",
    "analysis": "问题分析与根因定位",
    "decision": "决策分析与方案取舍",
    "review": "复盘总结与经验提炼",
    "improv": "即兴表达",
    "viewpoint": "观点立场表达",
    "workplace": "职场沟通与汇报",
    "social": "社交表达与破冰",
}


async def generate_topic(topic_hint: str, board: str, duration_sec: int) -> dict:
    """根据用户输入的话题，生成一道可练的题目 + 表达思路 + 答案提示。"""
    board_name = FREE_BOARD_HINTS.get(board, "自由表达")
    minutes = max(1, round(duration_sec / 60))
    system = (
        "你是一名中文表达训练教练，擅长把用户随口说的一个话题，变成一道具体、可开口练习的口语题。"
        "只返回 JSON，不要 Markdown。所有内容用简体中文。"
    )
    user = f"""用户想练的话题：{topic_hint}
训练板块：{board_name}
目标时长：{minutes} 分钟（约 {minutes * 230} 字口语内容）

请生成一道适合口述的题目，要求：
1. 题目要具体、有场景、能让人立刻开口，不要空泛（反例：「谈谈你的目标」；正例：「模拟面试中，你如何用一分钟介绍自己并突出与岗位的匹配度？」）
2. 表达思路给 4 条，每条 8-16 字，是可直接照做的步骤，不是空洞口号
3. 答案提示给一段 120-180 字的示范性思路（不是标准答案，是示范怎么组织内容），要具体到可模仿
4. 给 3 个可用的表达句式（如「我先说结论……」「这里有个细节值得注意……」）

返回 JSON，字段：title（题目，25 字以内）、prompt（完整题目描述，60 字以内）、outline（字符串数组，4 条）、hint（示范思路）、phrases（字符串数组，3 条）、focus（本题最该练的一个能力点，10 字以内）。"""
    result = await _deepseek_json(system, user)
    return {
        "title": str(result.get("title") or topic_hint).strip(),
        "prompt": str(result.get("prompt") or "").strip(),
        "outline": _to_lines(result.get("outline"), 6),
        "hint": str(result.get("hint") or "").strip(),
        "phrases": _to_lines(result.get("phrases"), 4),
        "focus": str(result.get("focus") or "").strip(),
        "board": board,
        "duration_sec": duration_sec,
    }


# ----------------------------------------------------------------------------
# 客观指标计算
# ----------------------------------------------------------------------------
def _clean(text: str) -> str:
    return "".join(ch for ch in text if ch.strip() and ch not in "，。！？、；：“”‘’（）《》…—,．!?;:\"'()")


def char_accuracy(reference: str, hypothesis: str) -> float:
    """字准率 = 1 - 编辑距离/参考长度。原始值含识别引擎误差，需校准后再打分。"""
    ref, hyp = _clean(reference), _clean(hypothesis)
    # 防止超长文本触发 O(n*m) 的 CPU 消耗。
    if len(ref) > 5000 or len(hyp) > 5000:
        ref, hyp = ref[:5000], hyp[:5000]
    if not ref:
        return 0.0
    prev = list(range(len(hyp) + 1))
    for i, rc in enumerate(ref, 1):
        cur = [i]
        for j, hc in enumerate(hyp, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (rc != hc)))
        prev = cur
    return max(0.0, 1 - prev[-1] / len(ref))


def calibrated_accuracy_score(raw: float) -> int:
    """把原始字准率映射为分数。

    Vosk small 中文模型对标准朗读的基线误差约 5-8%（同音字、连读）。
    直接用原始字准率打分会把识别误差算成"读错"，冤枉用户。
    这里以 93% 作为"完全读对"的基准线做校准。
    """
    if raw >= 0.93:
        return 100
    if raw >= 0.88:
        return int(round(85 + (raw - 0.88) / 0.05 * 15))
    if raw >= 0.70:
        return int(round(68 + (raw - 0.70) / 0.18 * 17))
    return max(0, int(round(raw / 0.70 * 68)))


def speech_metrics(words: list[dict], duration_sec: float, transcript: str) -> dict:
    """从词级时间戳提取语速与停顿。"""
    char_count = len(_clean(transcript))
    total = max(0.1, duration_sec)
    span = 0.0
    pauses: list[float] = []
    if len(words) >= 2:
        span = max(0.1, float(words[-1]["end"]) - float(words[0]["start"]))
        pauses = [
            float(words[i + 1]["start"]) - float(words[i]["end"])
            for i in range(len(words) - 1)
        ]
        pauses = [p for p in pauses if p > 0]
    speech_span = span or total
    rate = char_count / speech_span * 60
    long_pauses = [p for p in pauses if p > 0.8]
    return {
        "char_count": char_count,
        "duration_sec": round(total, 1),
        "speech_span_sec": round(speech_span, 1),
        "speech_rate": round(rate, 0),
        "avg_pause_ms": round((sum(pauses) / len(pauses) * 1000), 0) if pauses else 0,
        "long_pause_count": len(long_pauses),
        "max_pause_ms": round(max(pauses) * 1000, 0) if pauses else 0,
        "silence_ratio": round(max(0.0, 1 - speech_span / total), 2),
    }


def _pace_score(rate: float) -> tuple[int, str]:
    """中文口语舒适区约 180-260 字/分钟。"""
    if rate == 0:
        return 0, "没有检测到有效语速"
    if 190 <= rate <= 260:
        return 100, f"{rate:.0f} 字/分钟，语速舒适"
    if 160 <= rate < 190:
        return 88, f"{rate:.0f} 字/分钟，稍慢，可以更从容地推进"
    if 260 < rate <= 300:
        return 84, f"{rate:.0f} 字/分钟，偏快，注意留出停顿"
    if 130 <= rate < 160:
        return 74, f"{rate:.0f} 字/分钟，明显偏慢，容易显得犹豫"
    if 300 < rate <= 360:
        return 70, f"{rate:.0f} 字/分钟，过快，听众会跟不上"
    return 58, f"{rate:.0f} 字/分钟，偏离正常口语节奏"


def _to_lines(value, limit: int = 5) -> list[str]:
    """模型可能返回字符串数组，也可能返回对象数组，统一压成可展示的字符串。"""
    if not value:
        return []
    lines: list[str] = []
    for item in value:
        if isinstance(item, dict):
            ref = item.get("原文") or item.get("reference") or item.get("original") or ""
            hyp = item.get("识别为") or item.get("recognized") or item.get("hypothesis") or ""
            note = item.get("note") or item.get("备注") or ""
            if ref or hyp:
                text = f"原文「{ref}」→ 识别为「{hyp}」"
                if note:
                    text += f"（{note}）"
            else:
                text = "；".join(f"{k}：{v}" for k, v in item.items() if str(v).strip())
        else:
            text = str(item)
        text = text.strip()
        if text:
            lines.append(text)
    return lines[:limit]


def _fluency_score(metrics: dict) -> tuple[int, str]:
    long_pauses = metrics["long_pause_count"]
    max_pause = metrics["max_pause_ms"]
    char_count = metrics["char_count"]
    per_100 = long_pauses / max(1, char_count / 100)
    if per_100 <= 0.4 and max_pause < 1500:
        return 100, "停顿自然，几乎没有卡顿"
    if per_100 <= 0.8 and max_pause < 2500:
        return 88, f"有 {long_pauses} 次稍长停顿，整体连贯"
    if per_100 <= 1.4:
        return 76, f"出现 {long_pauses} 次明显停顿，最长 {max_pause/1000:.1f} 秒"
    return 64, f"停顿偏多（{long_pauses} 次，最长 {max_pause/1000:.1f} 秒），表达被打断得比较频繁"


# ----------------------------------------------------------------------------
# 评分主流程
# ----------------------------------------------------------------------------
async def evaluate_practice(
    practice_type: str,
    prompt: str,
    transcript: str,
    reference: str | None,
    words: list[dict],
    duration_sec: float,
    duration_target_sec: int,
) -> dict:
    metrics = speech_metrics(words, duration_sec, transcript)
    pace_score, pace_comment = _pace_score(metrics["speech_rate"])
    fluency_score, fluency_comment = _fluency_score(metrics)

    dimensions: list[dict] = []

    if practice_type == "reading" and reference:
        raw_accuracy = char_accuracy(reference, transcript)
        coverage = min(1.0, len(_clean(transcript)) / max(1, len(_clean(reference))))
        ref_chars = len(_clean(reference))
        accuracy_score = calibrated_accuracy_score(raw_accuracy)
        completeness = int(round(min(1.0, coverage) * 100))
        if completeness >= 97:
            completeness = 100
        if accuracy_score >= 99:
            accuracy_comment = (
                f"与原文比对达到完整朗读水平（原始字准率 {raw_accuracy*100:.0f}%，"
                f"已扣除识别引擎基线误差）。"
            )
        elif accuracy_score >= 85:
            accuracy_comment = (
                f"整体接近原文，有个别字词偏差（原始字准率 {raw_accuracy*100:.0f}%）。"
                "其中部分可能是识别误差，建议回听录音确认。"
            )
        else:
            accuracy_comment = (
                f"与原文差异较明显（原始字准率 {raw_accuracy*100:.0f}%），"
                "建议对照原文逐句再读一遍。"
            )
        dimensions = [
            {
                "name": "准确度",
                "score": accuracy_score,
                "comment": accuracy_comment,
                "evidence": f"{ref_chars} 字原文，识别 {metrics['char_count']} 字；按编辑距离计算并扣除识别基线误差",
            },
            {
                "name": "完整度",
                "score": completeness,
                "comment": f"完成原文约 {coverage*100:.0f}%。"
                + ("内容读完整。" if completeness >= 95 else "有部分句子没读完。"),
                "evidence": f"识别 {metrics['char_count']} 字 / 原文 {ref_chars} 字",
            },
            {
                "name": "流畅度",
                "score": fluency_score,
                "comment": fluency_comment,
                "evidence": f"平均停顿 {metrics['avg_pause_ms']:.0f}ms，长停顿 {metrics['long_pause_count']} 次",
            },
            {
                "name": "语速节奏",
                "score": pace_score,
                "comment": pace_comment,
                "evidence": f"有效发声 {metrics['speech_span_sec']:.1f} 秒，共 {metrics['char_count']} 字",
            },
            {
                "name": "时长控制",
                "score": int(
                    max(
                        72,
                        min(
                            100,
                            100 - abs(duration_sec - duration_target_sec) / max(1, duration_target_sec) * 55,
                        ),
                    )
                ),
                "comment": f"目标 {duration_target_sec//60} 分钟，实际录音 {duration_sec:.0f} 秒。",
                "evidence": "按目标时长与实测时长偏差计算，30% 以内偏差影响很小",
            },
        ]
        # 客观分占主导：朗读训练的核心是读得准、读得顺
        total = int(round(
            accuracy_score * 0.34
            + completeness * 0.22
            + fluency_score * 0.2
            + pace_score * 0.14
            + dimensions[4]["score"] * 0.1
        ))
    else:
        # 自由表达：AI 评内容，客观指标作为事实输入
        system = (
            "你是一名严谨、友善的中文表达教练。你只评价表达质量，不评价观点立场，也不评判价值观。"
            "必须引用用户原话作为证据，不得编造用户没有说过的内容。"
            "如果内容太短不足以判断，要明确说明这是初步评估。只返回 JSON，全部用简体中文。"
        )
        user = f"""题目：{prompt}

用户的口述内容（语音识别结果，可能有少量同音字错误，请按上下文理解，不要因此扣分）：
{transcript}

客观测量数据：时长 {duration_sec:.0f} 秒，有效发声 {metrics['speech_span_sec']:.1f} 秒，语速 {metrics['speech_rate']:.0f} 字/分钟，长停顿 {metrics['long_pause_count']} 次。

请按以下四个维度各给 0-100 分（整数），并各写一句具体点评 + 一条原话证据（20 字以内）：
- 切题度：是否正面回答了题目要求
- 结构清晰度：是否有明确的层次或逻辑线
- 内容充实度：是否有具体例子、细节、数据，而非空泛表态
- 用词表达力：是否有准确的动词、具体的描述，而非套话

另外给出：
- highlights：2 条做得好地方（必须是具体行为，不要「表达不错」这类空话）
- improvements：2-3 条可执行的改进建议（每条 20-40 字，可照着做）
- suggestions：2-3 条原句改写，每条包含 original（用户原话）、revised（改进版）、reason（为什么这么改，20 字内）
- sample_answer：一段 100-150 字的示范表达，针对同一题目
- retry_task：一个更容易上手的下一次练习任务（30 字内）
- weak_points：2 个最需要加强的点，各 4-6 字（如「结构松散」「论据不足」）

返回 JSON，字段：dimensions（数组，每项含 name/score/comment/evidence）、highlights、improvements、suggestions、sample_answer、retry_task、weak_points、overall_comment（60 字内总评）。"""
        result = await _deepseek_json(system, user)
        ai_dims = result.get("dimensions") or []
        names = ["切题度", "结构清晰度", "内容充实度", "用词表达力"]
        for index, name in enumerate(names):
            item = ai_dims[index] if index < len(ai_dims) else {}
            dimensions.append(
                {
                    "name": str(item.get("name") or name),
                    "score": max(0, min(100, int(item.get("score") or 70))),
                    "comment": str(item.get("comment") or "").strip(),
                    "evidence": str(item.get("evidence") or "").strip(),
                }
            )
        dimensions.append(
            {
                "name": "语速节奏",
                "score": pace_score,
                "comment": pace_comment,
                "evidence": f"识别 {metrics['char_count']} 字，有效发声 {metrics['speech_span_sec']:.1f} 秒",
            }
        )
        dimensions.append(
            {
                "name": "流畅度",
                "score": fluency_score,
                "comment": fluency_comment,
                "evidence": f"长停顿 {metrics['long_pause_count']} 次，平均停顿 {metrics['avg_pause_ms']:.0f}ms",
            }
        )
        total = int(round(
            dimensions[0]["score"] * 0.24
            + dimensions[1]["score"] * 0.24
            + dimensions[2]["score"] * 0.2
            + dimensions[3]["score"] * 0.16
            + pace_score * 0.08
            + fluency_score * 0.08
        ))
        return {
            "total_score": max(0, min(100, total)),
            "overall_comment": str(result.get("overall_comment") or "").strip(),
            "dimensions": dimensions,
            "highlights": _to_lines(result.get("highlights"), 4),
            "improvements": _to_lines(result.get("improvements"), 4),
            "suggestions": [
                {
                    "original": str(x.get("original") or "").strip(),
                    "revised": str(x.get("revised") or "").strip(),
                    "reason": str(x.get("reason") or "").strip(),
                }
                for x in (result.get("suggestions") or [])
                if isinstance(x, dict)
            ][:4],
            "sample_answer": str(result.get("sample_answer") or "").strip(),
            "retry_task": str(result.get("retry_task") or "").strip(),
            "weak_points": _to_lines(result.get("weak_points"), 3),
            "metrics": metrics,
            "practice_type": practice_type,
        }

    # 朗读模式：AI 只做点评（不参与打分）
    system = (
        "你是一名中文朗读教练，正在点评学生的朗读。只做文字点评，不重新打分。"
        "铁律：语音识别结果里的单字差异极可能是识别误差，不是学生读错。"
        "你只能列出「整词或整句级、且上下文明显不通」的偏差，且每条必须标注可能是识别误差。"
        "你没有听过音频，不能断言发音好坏，只能基于文本与测量数据给建议。"
        "语言简洁具体，不说套话。只返回 JSON，全部用简体中文。"
    )
    user = f"""原文（用于对照）：
{reference}

学生的朗读（语音识别结果，含约 5-8% 识别误差）：
{transcript}

客观测量与结论（系统已算出的确定结论，请直接采信，不要推翻或自行重新判断）：
- 准确度 {accuracy_score}/100（原始字准率 {raw_accuracy*100:.0f}%，已扣除识别基线误差）
- 完整度 {completeness}/100（覆盖原文约 {coverage*100:.0f}%）
- 流畅度 {fluency_score}/100：{fluency_comment}
- 语速 {metrics['speech_rate']:.0f} 字/分钟：{pace_comment}
- 录音时长 {duration_sec:.0f} 秒（目标 {duration_target_sec//60} 分钟）

请严格依据上述结论给出：
- overall_comment：50 字内总评。只说真正的短板；若各项都好，就直接说表现稳定、可以挑战更长文本
- highlights：2 条具体优点（结合原文位置，如「第二段三个时间节点读得清楚」）
- improvements：2-3 条可执行建议（每条 20-40 字），必须与上面的结论一致，不要与「语速舒适」这类结论矛盾
- missed：最多 3 处疑似偏差，格式：原文「……」，识别为「……」（可能是识别误差，建议回听确认）。没有就返回空数组，不要凑数
- retry_task：一个具体到可执行的重练建议（30 字内）
- weak_points：2 个最需要加强的点，各 4-6 字；若整体良好，给「保持稳定」「挑战长文」这类正向标签

返回 JSON，字段：overall_comment、highlights、improvements、missed、retry_task、weak_points。"""
    ai = await _deepseek_json(system, user)
    return {
        "total_score": max(0, min(100, total)),
        "overall_comment": str(ai.get("overall_comment") or "").strip(),
        "dimensions": dimensions,
        "highlights": _to_lines(ai.get("highlights"), 4),
        "improvements": _to_lines(ai.get("improvements"), 4),
        "missed": _to_lines(ai.get("missed"), 5),
        "retry_task": str(ai.get("retry_task") or "").strip(),
        "weak_points": _to_lines(ai.get("weak_points"), 3),
        "metrics": metrics,
        "practice_type": practice_type,
    }


# ----------------------------------------------------------------------------
# 智能断句
# ----------------------------------------------------------------------------
async def punctuate(text: str) -> str:
    """给语音识别文本补标点。

    Vosk 不输出标点，200 字连成一串非常难读。这里只补标点、严禁改字，
    并用长度校验兜底：长度偏离过大就丢弃结果，避免模型改写影响后续字准率。
    """
    text = text.strip()
    if len(text) < 14:
        return text
    existing = sum(1 for ch in text if ch in "，。！？；：、,.!?;:")
    if existing >= max(2, len(text) // 45):
        return text

    system = (
        "你是中文文本整理助手。你的唯一任务是为语音识别文本补全标点。"
        "严禁修改、增加或删除任何字词，严禁改写句子，严禁解释。只返回 JSON。"
    )
    user = f"""给下面这段语音识别文本补标点（逗号、句号、问号）。
规则：只在原有文字之间插入标点符号，一个字都不能改、不能加、不能删。
遇到语义停顿用逗号，句末用句号，疑问语气用问号。

原文：
{text}

返回 JSON：{{"text": "补好标点的文本"}}"""
    try:
        result = await _deepseek_json(system, user)
    except Exception:  # noqa: BLE001
        return text
    formatted = str(result.get("text") or "").strip()
    if not formatted:
        return text
    # 安全校验：去掉标点后字数必须基本一致，防止模型改写内容
    if formatted == text:
        return text
    if abs(len(_clean(formatted)) - len(_clean(text))) > 3:
        return text
    return formatted


# ----------------------------------------------------------------------------
# 记录存储（SQLite）
# ----------------------------------------------------------------------------
def _now() -> str:
    return datetime.now(CST).strftime("%Y-%m-%d %H:%M:%S")


def init_db() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    with _db_lock, sqlite3.connect(DB_PATH) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS practice_records (
                id TEXT PRIMARY KEY,
                created_at TEXT NOT NULL,
                practice_type TEXT NOT NULL,
                board TEXT,
                material_id TEXT,
                title TEXT,
                prompt TEXT,
                reference TEXT,
                transcript TEXT,
                duration_sec REAL,
                speech_rate REAL,
                total_score INTEGER,
                report TEXT,
                audio_url TEXT
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS users (
                id TEXT PRIMARY KEY,
                openid TEXT NOT NULL UNIQUE,
                unionid TEXT,
                created_at TEXT NOT NULL,
                last_login_at TEXT NOT NULL
            )
            """
        )
        columns = {row[1] for row in conn.execute("PRAGMA table_info(practice_records)").fetchall()}
        if "user_id" not in columns:
            conn.execute("ALTER TABLE practice_records ADD COLUMN user_id TEXT")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_records_user_created ON practice_records(user_id, created_at DESC)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_records_created ON practice_records(created_at DESC)")
        conn.commit()


def upsert_user(openid: str, unionid: str | None = None) -> dict:
    """Create or update a WeChat user without ever storing session_key."""
    import uuid

    init_db()
    now = _now()
    with _db_lock, sqlite3.connect(DB_PATH) as conn:
        row = conn.execute("SELECT id, openid, created_at FROM users WHERE openid = ?", (openid,)).fetchone()
        if row:
            conn.execute("UPDATE users SET unionid = COALESCE(?, unionid), last_login_at = ? WHERE id = ?", (unionid, now, row[0]))
            user = {"id": row[0], "openid": row[1], "created_at": row[2]}
        else:
            user_id = uuid.uuid4().hex
            conn.execute("INSERT INTO users(id, openid, unionid, created_at, last_login_at) VALUES(?,?,?,?,?)", (user_id, openid, unionid, now, now))
            user = {"id": user_id, "openid": openid, "created_at": now}
        conn.commit()
    return user


def save_record(
    practice_type: str,
    title: str,
    prompt: str,
    transcript: str,
    report: dict,
    board: str | None = None,
    material_id: str | None = None,
    reference: str | None = None,
    audio_url: str | None = None,
    user_id: str | None = None,
) -> str:
    init_db()
    record_id = uuid.uuid4().hex[:12]
    metrics = report.get("metrics") or {}
    with _db_lock, sqlite3.connect(DB_PATH) as conn:
        conn.execute(
            """
            INSERT INTO practice_records
              (id, created_at, practice_type, board, material_id, title, prompt, reference,
               transcript, duration_sec, speech_rate, total_score, report, audio_url, user_id)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            """,
            (
                record_id,
                _now(),
                practice_type,
                board,
                material_id,
                title,
                prompt,
                reference,
                transcript,
                float(metrics.get("duration_sec") or 0),
                float(metrics.get("speech_rate") or 0),
                int(report.get("total_score") or 0),
                json.dumps(report, ensure_ascii=False),
                audio_url,
                user_id,
            ),
        )
        conn.commit()
    return record_id


def list_records(practice_type: str | None = None, limit: int = 30, user_id: str | None = None) -> list[dict]:
    init_db()
    sql = "SELECT id, created_at, practice_type, board, title, duration_sec, speech_rate, total_score, audio_url, report FROM practice_records"
    params: list = []
    conditions: list[str] = []
    if practice_type and practice_type != "all":
        conditions.append("practice_type = ?")
        params.append(practice_type)
    if user_id:
        conditions.append("user_id = ?")
        params.append(user_id)
    if conditions:
        sql += " WHERE " + " AND ".join(conditions)
    sql += " ORDER BY created_at DESC LIMIT ?"
    params.append(limit)
    with _db_lock, sqlite3.connect(DB_PATH) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute(sql, params).fetchall()
    result = []
    for row in rows:
        report = json.loads(row["report"]) if row["report"] else {}
        result.append(
            {
                "id": row["id"],
                "created_at": row["created_at"],
                "practice_type": row["practice_type"],
                "board": row["board"],
                "title": row["title"],
                "duration_sec": row["duration_sec"],
                "speech_rate": row["speech_rate"],
                "total_score": row["total_score"],
                "audio_url": row["audio_url"],
                "weak_points": report.get("weak_points") or [],
            }
        )
    return result


def get_record(record_id: str, user_id: str | None = None) -> dict | None:
    init_db()
    with _db_lock, sqlite3.connect(DB_PATH) as conn:
        conn.row_factory = sqlite3.Row
        if user_id:
            row = conn.execute("SELECT * FROM practice_records WHERE id = ? AND user_id = ?", (record_id, user_id)).fetchone()
        else:
            row = conn.execute("SELECT * FROM practice_records WHERE id = ?", (record_id,)).fetchone()
    if not row:
        return None
    return {
        "id": row["id"],
        "created_at": row["created_at"],
        "practice_type": row["practice_type"],
        "board": row["board"],
        "title": row["title"],
        "prompt": row["prompt"],
        "reference": row["reference"],
        "transcript": row["transcript"],
        "duration_sec": row["duration_sec"],
        "speech_rate": row["speech_rate"],
        "total_score": row["total_score"],
        "audio_url": row["audio_url"],
        "report": json.loads(row["report"]) if row["report"] else {},
    }


def has_audio_for_user(filename: str, user_id: str) -> bool:
    init_db()
    with _db_lock, sqlite3.connect(DB_PATH) as conn:
        return conn.execute(
            "SELECT 1 FROM practice_records WHERE user_id = ? AND audio_url LIKE ? LIMIT 1",
            (user_id, f"%/{filename}"),
        ).fetchone() is not None


def stats(practice_type: str | None = "all", user_id: str | None = None) -> dict:
    """成长记录：总次数、平均分、累计时长、趋势、薄弱关键词。"""
    init_db()
    where = ""
    params: list = []
    if practice_type and practice_type != "all":
        where = " WHERE practice_type = ?"
        params.append(practice_type)
    if user_id:
        where += " AND " if where else " WHERE "
        where += "user_id = ?"
        params.append(user_id)

    with _db_lock, sqlite3.connect(DB_PATH) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            f"SELECT created_at, total_score, duration_sec, report FROM practice_records{where} ORDER BY created_at ASC",
            params,
        ).fetchall()

    total_count = len(rows)
    if total_count == 0:
        return {
            "total_count": 0,
            "avg_score": 0,
            "total_duration_sec": 0,
            "best_score": 0,
            "recent_scores": [],
            "weak_keywords": [],
            "latest": None,
        }

    scores = [int(r["total_score"] or 0) for r in rows]
    durations = [float(r["duration_sec"] or 0) for r in rows]
    weak_counter: dict[str, int] = {}
    for row in rows[-10:]:
        report = json.loads(row["report"]) if row["report"] else {}
        for word in report.get("weak_points") or []:
            key = str(word).strip()
            if key:
                weak_counter[key] = weak_counter.get(key, 0) + 1
    weak_keywords = [
        {"text": k, "count": v}
        for k, v in sorted(weak_counter.items(), key=lambda kv: -kv[1])[:4]
    ]

    return {
        "total_count": total_count,
        "avg_score": int(round(sum(scores) / total_count)),
        "total_duration_sec": int(round(sum(durations))),
        "best_score": max(scores),
        "recent_scores": [
            {"date": r["created_at"][5:10], "score": int(r["total_score"] or 0)}
            for r in rows[-12:]
        ],
        "weak_keywords": weak_keywords,
        "latest": {
            "date": rows[-1]["created_at"],
            "score": int(rows[-1]["total_score"] or 0),
        },
    }
