"""雅思口语模块路由。

与中文训练（`/practice`）平行、互不影响：中文那套是五维百分制，这套是 band 制，
两者的评分口径、存储表、ASR 模型都不同，硬塞进一个路由会让两边都变脏。

**权限模型（2026-12-02 起）**：没有任何免费试用。除下面三个「判断用」的接口外，
全部挂 `require_active_user`——未激活返回 403 NEED_ACTIVATION，前端跳激活页。
  · `/ielts/status`：模块可用性（模型装没装），公开，首页/启动自检用
  · `/ielts/quota`：额度快照，登录即可读，前端靠它决定「拦不拦」
  · `/ielts/prefs`：考试日期 / 目标分，首页倒计时要读，属展示配置不属训练功能
题库与题面（`/topics` `/scripts`）也**不再公开**：未激活用户只能看首页，
题面属训练内容。审核员需要看内容时，按 §7 提审流程附测试激活码。
"""
from __future__ import annotations

import base64
import random
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from app.core.config import is_dev_env, settings
from app.services import activation_service, answer_frames, asr_en_service, auth_service, ielts_service
from app.services.activation_service import ensure_mode, require_active_user
from app.services.auth_service import current_user

router = APIRouter(prefix="/ielts", tags=["ielts-speaking"])


# ---------------------------------------------------------------- 题库

_topics_cache: dict | None = None

_answer_overlay_cache: dict | None = None


def answer_overlay() -> dict:
    """参考答案覆盖层，三个 Part 分开存。

    题库文件里只有 `ielts_topics_2026q3.json` 自带答案（149 题），其余全是空的，
    题库页因此大面积显示「暂无参考答案」。答案单独维护，按 id 注入：

      ielts_p1_answers.json       人工写的 Part 1（16 个精选话题 64 题），**优先级最高**
      ielts_answers_overlay.json  AI 批量补齐的其余答案（`_verify/gen_answers.py` 产出）

    放在独立文件而不是写回题库：季更会整体替换 `ielts_topics_2026q*.json`，
    答案跟着被冲掉；题库文件也不该混进几百段英文正文。
    """
    global _answer_overlay_cache
    if _answer_overlay_cache is None:
        import json

        merged: dict = {"part1": {}, "part2": {}, "part3": {}}
        # 先读人工答案并直接赋值，再读 AI 的用 setdefault —— 人工优先，不被机器覆盖
        for filename in ("ielts_p1_answers.json", "ielts_answers_overlay.json"):
            path = ielts_service.DATA_DIR / filename
            if not path.exists():
                continue
            try:
                raw: dict = json.loads(path.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                continue
            if filename == "ielts_p1_answers.json":
                for k, v in (raw.get("answers") or {}).items():
                    if isinstance(v, list):
                        merged["part1"][str(k)] = [str(x) for x in v]
                continue
            for k, v in (raw.get("part1") or {}).items():
                if isinstance(v, list):
                    merged["part1"].setdefault(str(k), [str(x) for x in v])
            for k, v in (raw.get("part2") or {}).items():
                if isinstance(v, str) and v.strip():
                    merged["part2"].setdefault(str(k), v)
            for k, v in (raw.get("part3") or {}).items():
                if isinstance(v, list):
                    merged["part3"].setdefault(str(k), [str(x) for x in v])
        _answer_overlay_cache = merged
    return _answer_overlay_cache


def _apply_answer_overlay(data: dict) -> dict:
    """把答案填进题库。

    长度不等时不填——宁可继续显示「暂无参考答案」，也不能让答案和题目错位对上。
    Part 2 只补 `sample_answer` 为空的卡片，题库文件自带的教研范文不动。

    `*-sup-*`（原创练习补充，`source=original-practice`）**一律跳过**：
    那批题是按维度补的原创练习，刻意不带范文，避免用机器生成的答案冒充教研内容。
    `tests/test_ielts_bank_import.py` 有断言守着这条线。
    """
    overlay = answer_overlay()

    def skip(item: dict) -> bool:
        return "-sup-" in str(item.get("id", ""))

    for family in data.get("families", []):
        for item in family.get("part1", []):
            if skip(item):
                continue
            got = overlay["part1"].get(str(item.get("id")))
            if got and len(got) == len(item.get("questions") or []):
                item["answers"] = list(got)
        for item in family.get("part2", []):
            if skip(item):
                continue
            got = overlay["part2"].get(str(item.get("id")))
            if got and not str(item.get("sample_answer") or "").strip():
                item["sample_answer"] = got
        for item in family.get("part3", []):
            if skip(item):
                continue
            got = overlay["part3"].get(str(item.get("id")))
            qs = item.get("asks") or item.get("questions") or []
            if got and len(got) == len(qs):
                item["answers"] = list(got)
    return data


def load_topics() -> dict:
    """题库只读一次，常驻内存。文件很小（几百 KB），改题库后重启即可生效。

    季节文件与原创补充合并：
      ielts_topics.json          人工维护的最小集（判定边界、review 过的题）
      ielts_topics_2026q1.json   机经季更导入（`tools/content/build_bank.py` 生成）
      ielts_topics_2026q3.json   2026 Sep-Dec 机经季更导入
      ielts_topics_supplement.json 原创练习补充，不冒充当季真题
    分开存是因为生命周期不同——季更整体替换时不该动人工修订过的那份。
    合并按 family.key 对齐，同 id 的题只保留先出现的那个（人工集优先）。
    """
    global _topics_cache
    if _topics_cache is None:
        base_path = ielts_service.DATA_DIR / "ielts_topics.json"
        if not base_path.exists():
            raise HTTPException(status_code=503, detail="题库文件缺失")
        import json

        try:
            base = json.loads(base_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise HTTPException(status_code=503, detail=f"题库文件格式错误：{exc}") from exc

        for filename in (
            "ielts_topics_2026q1.json",
            "ielts_topics_2026q3.json",
            "ielts_topics_supplement.json",
        ):
            extra_path = ielts_service.DATA_DIR / filename
            if not extra_path.exists():
                continue
            try:
                extra = json.loads(extra_path.read_text(encoding="utf-8"))
            except json.JSONDecodeError as exc:
                raise HTTPException(status_code=503, detail=f"补充题库文件格式错误：{filename}") from exc
            merged = {f["key"]: f for f in base.get("families", [])}
            for fam in extra.get("families", []):
                target = merged.get(fam["key"])
                if target is None:
                    merged[fam["key"]] = {
                        "key": fam["key"],
                        "name_en": fam.get("name_en", fam["key"]),
                        "name_cn": fam.get("name_cn", fam["key"]),
                        "part1": [],
                        "part2": [],
                        "part3": [],
                    }
                    target = merged[fam["key"]]
                for part in ("part1", "part2", "part3"):
                    have = {item.get("id") for item in target.get(part, [])}
                    target.setdefault(part, [])
                    target[part].extend(
                        item for item in fam.get(part, []) if item.get("id") not in have
                    )
            version = base.get("version") if filename == "ielts_topics_supplement.json" else extra.get("version", base.get("version"))
            base = {**base, "version": version, "families": list(merged.values())}

        _topics_cache = _apply_answer_overlay(base)
    return _topics_cache


_PART_KEY = {"mock": "part2", "drill_p1": "part1", "drill_p2": "part2", "drill_p3": "part3"}


def _find_script(topics: dict, script_id: str, mode: str) -> dict | None:
    """按 id 在自己那一段里找题。

    必须按 mode 定位：part1 / part2 / part3 三段的字段结构不同
    （questions / cue_card / asks），跨段取到同名字段会拼出一份空题面。
    历史实现只在 part2 里找，于是报告页把 next_task.script_id（可能是 p1-* / p3-*）
    甩回来时一律 404——「就练这个」点了报错，比硬编码跳错更难看。
    """
    key = _PART_KEY.get(mode, "part2")
    for family in topics.get("families", []):
        for item in family.get(key, []):
            if item.get("id") == script_id:
                return {**item, "family_key": family["key"], "family_cn": family["name_cn"]}
    return None


@router.get("/topics")
async def topics(user: dict = Depends(require_active_user)):
    """题库总览。按话题族分组，每族带 Part 1 / 2 / 3 的题目。

    顶层带 `scope`：前端据此把没买的 Part 显示成锁定态（能看见内容，点进去提示解锁）。
    """
    data = load_topics()
    families = []
    for family in data.get("families", []):
        families.append(
            {
                "key": family["key"],
                "name_en": family["name_en"],
                "name_cn": family["name_cn"],
                "part1_count": len(family.get("part1", [])),
                "part2_count": len(family.get("part2", [])),
                "part3_count": len(family.get("part3", [])),
                # 题库页直接展示题目与参考答案；训练流程仍由练习页单独承载。
                "part2": [
                    {
                        "id": card["id"],
                        "title": card["title"],
                        "cue_card": card.get("cue_card", []),
                        "sample_answer": card.get("sample_answer"),
                        "challenge": card.get("challenge", []),
                    }
                    for card in family.get("part2", [])
                ],
                "part1": [
                    {
                        "id": item["id"],
                        "title": item.get("topic") or item.get("title") or item["id"],
                        "questions": item.get("questions", []),
                        "answers": item.get("answers", []),
                        "question_text": " ".join(item.get("questions") or []),
                        "challenge": item.get("challenge", []),
                    }
                    for item in family.get("part1", [])
                ],
                "part3": [
                    {
                        "id": item["id"],
                        "title": item.get("topic") or item.get("title") or item["id"],
                        "questions": item.get("asks", []),
                        "answers": item.get("answers", []),
                        "question_text": " ".join(item.get("asks") or []),
                        "challenge": item.get("challenge", []),
                    }
                    for item in family.get("part3", [])
                ],
            }
        )
    return {
        "version": data.get("version"),
        "prep_sec": data.get("prep_sec", 60),
        "speak_sec": data.get("speak_sec", 120),
        "scope": user.get("scope") or [],
        "families": families,
    }


@router.get("/topics/{family_key}")
async def topic_detail(family_key: str, _: dict = Depends(require_active_user)):
    """单个话题族详情，含完整 cue card 与 Part 1/3 问题。"""
    data = load_topics()
    for family in data.get("families", []):
        if family["key"] == family_key:
            return {
                "prep_sec": data.get("prep_sec", 60),
                "speak_sec": data.get("speak_sec", 120),
                **family,
            }
    raise HTTPException(status_code=404, detail="话题族不存在")


_vocab_cache: dict | None = None


def load_vocab() -> dict:
    """场景词汇表。67KB，一次读进内存，改词表后重启即可生效。"""
    global _vocab_cache
    if _vocab_cache is None:
        path = ielts_service.DATA_DIR / "ielts_vocab.json"
        if not path.exists():
            raise HTTPException(status_code=503, detail="词汇库文件缺失")
        import json

        try:
            _vocab_cache = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise HTTPException(status_code=503, detail=f"词汇库文件格式错误：{exc}") from exc
    return _vocab_cache


@router.get("/vocab")
async def vocab(_: dict = Depends(require_active_user)):
    """场景词汇：租房 / 旅游 / 校园 / 图书馆 等场景的主题词。

    一次全给（856 条 / 67KB）：前端本地搜索比每敲一个字打一次接口更顺，
    而且这份数据是静态内容资产，不存在越权问题——激活闸只是防止未付费看内容。
    """
    data = load_vocab()
    scenes = data.get("scenes") or []
    total = sum(len(theme.get("items") or []) for scene in scenes for theme in scene.get("themes") or [])
    return {"version": data.get("version"), "total": total, "scenes": scenes}


def _rotate(items: list[dict], *, key: str, round_no: int) -> dict:
    """同一族里的 Part 1 / Part 3 也按轮次轮换。

    以前这里写死 `[0]`，模考的 P1 和 P3 永远是同一组，练三次模考等于同一场考三遍。
    """
    if not items:
        return {}
    start = random.Random(key).randrange(len(items))
    return items[(start + max(0, round_no)) % len(items)]


def _pick_card(
    topics: dict,
    mode: str,
    weak: str | None,
    family_key: str | None,
    rng: random.Random,
    round_no: int = 0,
) -> dict:
    """按 mode + 弱点挑一张卡。

    「同一天刷新拿到同一张」这条不能丢：题面在练习中途被换掉是最难受的体验。
    但只按日期播种会让**同一天练 N 次拿到 N 次同一道题**，刷题这件事直接不成立。
    所以种子给「当天的起点」，再用 `round_no`（今天已出成绩的次数）往后走格子：
    第 1 次是当天起点，第 2 次是下一张，走满一圈才回到起点。
    """
    families = topics.get("families", [])
    if family_key:
        families = [f for f in families if f["key"] == family_key] or families
    if not families:
        raise HTTPException(status_code=503, detail="题库为空")

    if mode in ("drill_p2", "mock"):
        candidates = [
            {**card, "family_key": f["key"], "family_cn": f["name_cn"]}
            for f in families
            for card in f.get("part2", [])
        ]
    elif mode == "drill_p1":
        candidates = [
            {**item, "family_key": f["key"], "family_cn": f["name_cn"]}
            for f in families
            for item in f.get("part1", [])
        ]
    else:  # drill_p3
        candidates = [
            {**item, "family_key": f["key"], "family_cn": f["name_cn"]}
            for f in families
            for item in f.get("part3", [])
        ]
    if not candidates:
        raise HTTPException(status_code=503, detail="该模式下没有可用题目")

    # 优先挑「压弱点维度」的题：练 fc 就给需要连贯展开的卡，练 lr 就给需要描述细节的卡。
    if weak:
        weighted = [card for card in candidates if weak in (card.get("challenge") or [])]
        if weighted:
            candidates = weighted
    # 按 id 排序再走格子：顺序必须稳定，否则「第 2 次拿下一张」会变成随机。
    candidates.sort(key=lambda card: str(card.get("id")))
    start = rng.randrange(len(candidates))
    return candidates[(start + max(0, round_no)) % len(candidates)]


@router.get("/scripts")
async def scripts(
    mode: str = Query(default="drill_p2", pattern="^(mock|drill_p1|drill_p2|drill_p3)$"),
    family: str | None = Query(default=None, max_length=40),
    # 机经导入的题号最长 48 字符（Describe 句子转 slug），40 会把新题全部挡成 422
    script_id: str | None = Query(default=None, max_length=64),
    user: dict = Depends(require_active_user),
):
    """下发练习脚本。

    题面必须由后端给（IA §13.12）：前端写死的题面在换题、按弱点推荐、
    A/B 测试时都要重新发版，而小程序发版要审核。
    """
    ensure_mode(user, mode)
    data = load_topics()

    # weak 只在「没指定题目」时才去算（要查记录库），但下面每个返回分支都要带上它。
    # 之前只在 else 里赋值，带 script_id 进入时走到 return 就 UnboundLocalError → 500。
    weak: str | None = None
    round_no = 0

    if script_id:
        card = _find_script(data, script_id, mode)
        if not card:
            raise HTTPException(status_code=404, detail="题目不存在")
    else:
        weak = await run_in_threadpool(ielts_service.weak_dimension, user["id"])
        rng = random.Random(f"{user['id']}-{ielts_service._now()[:10]}-{mode}-{family or ''}")
        # 今天已经出过几次成绩 → 用来在同一天的题目上往后走格子，避免练 5 次拿到 5 次同一道题
        round_no = await run_in_threadpool(ielts_service.count_today, user["id"], mode)
        card = _pick_card(data, mode, weak, family, rng, round_no)

    prep_sec = int(data.get("prep_sec", 60))
    speak_sec = int(data.get("speak_sec", 120))

    if mode == "drill_p1":
        return {
            "script_id": card["id"],
            "mode": mode,
            "topic": card.get("topic") or "",
            "questions": card.get("questions") or [],
            "prep_sec": 0,
            "speak_sec": 20,
            "family_key": card["family_key"],
            "family_cn": card["family_cn"],
            "weak_dimension": weak,
        }
    if mode == "drill_p3":
        return {
            "script_id": card["id"],
            "mode": mode,
            "topic": (card.get("asks") or [""])[0],
            "questions": card.get("asks") or [],
            "prep_sec": 0,
            "speak_sec": 60,
            "family_key": card["family_key"],
            "family_cn": card["family_cn"],
            "weak_dimension": weak,
        }

    payload = {
        "script_id": card["id"],
        "mode": mode,
        "title": card.get("title") or "",
        "cue_card": card.get("cue_card") or [],
        "topic": card.get("title") or "",
        "prep_sec": prep_sec,
        "speak_sec": speak_sec,
        "family_key": card["family_key"],
        "family_cn": card["family_cn"],
        "weak_dimension": weak,
    }
    if mode == "mock":
        # 模考要一整场：同族里挑 Part 1 与 Part 3 拼上，避免三个部分话题风马牛不相及。
        family_data = next(
            (f for f in data.get("families", []) if f["key"] == card["family_key"]), None
        )
        if family_data:
            # 起点只由「用户 + 日期 + 族」决定，轮次只负责在这一天里往后走格子；
            # 把轮次也塞进种子会让起点和步长一起变，轮换退化成随机。
            day_key = f"{user['id']}-{ielts_service._now()[:10]}-{card['family_key']}"
            part1 = _rotate(family_data.get("part1") or [], key=day_key + "-p1", round_no=round_no)
            part3 = _rotate(family_data.get("part3") or [], key=day_key + "-p3", round_no=round_no)
            if part1:
                payload["part1"] = part1
            if part3:
                payload["part3"] = part3
    return payload


# ---------------------------------------------------------------- 识别（英文模型）
#
# 这里必须是 asr_en_service 而不是 asr_cn_service。
# 用中文模型识别英文会得到一串同音汉字，用户看到「I want to talk」变成「爱玩图托克」，
# 报告再准也没人信。这个 bug 在本地用中文测试完全发现不了。

class SessionCreateRequest(BaseModel):
    pass


@router.post("/asr/session")
async def create_asr_session(user: dict = Depends(require_active_user)):
    if not await run_in_threadpool(asr_en_service.resolve_model_dir().exists):
        raise HTTPException(
            status_code=503,
            detail="英文识别模型未安装，雅思口语暂不可用（本功能依赖 vosk-model-small-en-us）",
        )
    try:
        session_id = await asr_en_service.run_vosk(asr_en_service.create_session)
        asr_en_service.cleanup_sessions()
        return {"session_id": session_id, "sample_rate": asr_en_service.SAMPLE_RATE}
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc))


class ChunkRequest(BaseModel):
    pcm_base64: str = Field(min_length=16, max_length=140_000)


@router.post("/asr/session/{session_id}/chunk")
async def feed_chunk(session_id: str, request: ChunkRequest, user: dict = Depends(require_active_user)):
    session = asr_en_service.get_session(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="识别会话不存在或已过期")
    try:
        pcm = base64.b64decode(request.pcm_base64, validate=True)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=400, detail=f"音频数据无法解码：{exc}")
    try:
        partial = await asr_en_service.run_vosk(session.feed, pcm)
    except ValueError as exc:
        raise HTTPException(status_code=413, detail=str(exc)) from exc
    return {
        "partial": partial,
        "duration_sec": round(session.duration_sec, 2),
        "words": len(session.words),
    }


@router.post("/asr/session/{session_id}/finish")
async def finish_session(session_id: str, user: dict = Depends(require_active_user)):
    session = asr_en_service.get_session(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="识别会话不存在或已过期")
    result = await asr_en_service.run_vosk(session.finish)
    # 音频 URL 改指本模块的归属校验路由。asr_en_service 内部硬编码成 /reading/audio，
    # 那是朗读模块的路径，走那边会因为「找不到本人朗读记录」而 404。
    result["audio_url"] = (
        f"{settings.api_prefix}/ielts/audio/{session_id}.wav" if session.pcm_chunks else None
    )
    if not result["transcript"]:
        result["hint"] = "没有识别到语音内容，请确认麦克风已授权、且在用英文作答。"
    return result


# ---------------------------------------------------------------- 评分

class SessionPart(BaseModel):
    session_id: str = Field(min_length=8, max_length=64)
    part: int = Field(default=2, ge=1, le=3)


class EvaluateRequest(BaseModel):
    mode: str = Field(default="drill_p2", pattern="^(mock|drill_p1|drill_p2|drill_p3)$")
    topic: str = Field(default="", max_length=500)
    script_id: str | None = Field(default=None, max_length=64)
    question_context: list[Annotated[str, Field(max_length=500)]] = Field(default_factory=list, max_length=40)
    sessions: list[SessionPart] = Field(default_factory=list)
    transcript: str | None = Field(default=None, max_length=20000)
    duration_sec: float = Field(default=0.0, ge=0, le=3600)
    prep_sec_used: float | None = Field(default=None, ge=0, le=600)
    text_mode: bool = False
    save: bool = True


def _merge_sessions(sessions: list[SessionPart]) -> dict:
    """把多个分段会话拼成一条连续时间轴。

    exam 页每答一个 Part 就新开一个会话，如果各自算 wpm 再平均，
    会把三段之间的换气时间当成停顿，语速被低估。拼成一条轴才对。
    """
    merged_words: list[dict] = []
    transcripts: list[str] = []
    offset = 0.0
    part_spans: dict[int, tuple[float, float, list[dict]]] = {}
    total = 0.0

    for item in sessions:
        session = asr_en_service.get_session(item.session_id)
        if not session:
            continue
        span_start = offset
        for word in session.words:
            try:
                start = float(word["start"]) + offset
                end = float(word["end"]) + offset
            except (KeyError, TypeError, ValueError):
                continue
            merged_words.append({**word, "start": start, "end": end})
        duration = session.duration_sec
        transcripts.append(asr_en_service._words_to_text(session.words))
        prev = part_spans.get(item.part)
        part_spans[item.part] = (
            prev[0] if prev else span_start,
            span_start + duration,
            (prev[2] if prev else []) + list(session.words),
        )
        offset += duration
        total += duration

    return {
        "words": merged_words,
        "transcript": " ".join(t for t in transcripts if t).strip(),
        "duration_sec": total,
        "part_spans": part_spans,
    }


@router.post("/evaluate")
async def evaluate(request: EvaluateRequest, user: dict = Depends(require_active_user)):
    """雅思口语评分。

    额度先查后扣：未激活用户 1 次模考 + 2 次快练。用完返回 403 NEED_ACTIVATION，
    前端据此跳激活页——不弹「余额不足」这种站内支付措辞（个人主体不能做站内支付）。
    """
    ensure_mode(user, request.mode)
    activated = await run_in_threadpool(activation_service.is_active_user, user["id"])
    snapshot = await run_in_threadpool(ielts_service.quota, user["id"], activated)
    if not snapshot["unlimited"]:
        if request.mode == "mock" and snapshot["mock_left"] <= 0:
            raise HTTPException(status_code=403, detail="NEED_ACTIVATION")
        if request.mode != "mock" and snapshot["drill_left"] <= 0:
            raise HTTPException(status_code=403, detail="NEED_ACTIVATION")

    merged = _merge_sessions(request.sessions)
    transcript = (request.transcript or "").strip() or merged["transcript"]
    duration = merged["duration_sec"] or request.duration_sec

    if len(transcript) < 20:
        raise HTTPException(
            status_code=400,
            detail="内容太短，无法给出可信的 band 评估。请完整回答 30 秒以上。",
        )

    # 中文出现在英文题里，几乎一定是「用错模型识别」的信号。
    # 直接报错而不是照常评分——用中文转写算出的 band 是假的，比报错更有害。
    if ielts_service.has_cjk(transcript):
        raise HTTPException(
            status_code=422,
            detail="识别结果里出现了中文，说明语音识别链路走错了模型。请重新录音；若反复出现请联系我们。",
        )

    measured = ielts_service.wpm_stats(merged["words"], transcript, duration)
    part2 = None
    if request.mode in ("drill_p2", "mock"):
        span = merged["part_spans"].get(2)
        if span:
            part2 = ielts_service.part2_stats(
                span[2], span[1] - span[0], 120.0, request.prep_sec_used
            )
        elif duration:
            part2 = ielts_service.part2_stats([], duration, 120.0, request.prep_sec_used)

    prefs = await run_in_threadpool(ielts_service.get_prefs, user["id"])
    target_band = prefs.get("target_band")

    # 把被选中的实际题面传给评分模型。题库标题本身只是话题名，
    # 缺少完整题干时，评分和改进建议容易偏离考生实际回答。
    assessment_context = request.topic or ""
    if request.question_context:
        assessment_context += "\n本次实际提问（按考试顺序）：\n" + "\n".join(
            f"{index + 1}. {question[:500]}" for index, question in enumerate(request.question_context)
        )
    if request.script_id:
        selected = _find_script(load_topics(), request.script_id, request.mode)
        if selected:
            if request.mode == "drill_p1":
                allowed = {str(item).strip().casefold() for item in selected.get("questions") or []}
                allowed.update(str(item.get("followUp") or "").strip().casefold() for item in selected.get("questions") or [] if isinstance(item, dict))
                asked = [question.split(": ", 1)[-1].strip() for question in request.question_context]
                asked = [question for question in asked if question.casefold() in allowed]
                assessment_context = f"Part 1 话题：{selected.get('topic') or request.topic}\n本次问题：" + "；".join(asked or selected.get("questions") or [])
            elif request.mode == "drill_p3":
                allowed = {str(item).strip().casefold() for item in selected.get("asks") or []}
                asked = [question.split(": ", 1)[-1].strip() for question in request.question_context]
                asked = [question for question in asked if question.casefold() in allowed]
                assessment_context = f"Part 3 话题：{selected.get('topic') or request.topic}\n本次追问：" + "；".join(asked or selected.get("asks") or [])
            elif request.mode == "drill_p2":
                assessment_context = f"Part 2 Cue Card：{selected.get('title') or request.topic}\n提示：" + "；".join(selected.get("cue_card") or [])
            elif request.mode == "mock" and not request.question_context:
                assessment_context += "\n完整模考按 Part 1、Part 2、Part 3 顺序进行；当前客户端未提供各题题干。"

    try:
        assessed = await ielts_service.assess_dimensions(
            transcript=transcript,
            mode=request.mode,
            topic=assessment_context,
            measured=measured,
        )
    except RuntimeError as exc:
        # 模型失败明确报错，绝不降级成一份「看起来正常」的假报告。
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    # 开放模式（验证期免账号）：不保存录音，避免匿名访客的语音文件留在容器里
    # 却没有记录可归属（报告里也就没有回放地址）。
    audio_url = None
    if request.sessions and not settings.open_mode:
        audio_id = await run_in_threadpool(
            asr_en_service.save_combined_wav,
            [item.session_id for item in request.sessions],
        )
        if audio_id:
            audio_url = f"{settings.api_prefix}/ielts/audio/{audio_id}.wav"

    # 教研范文：机经库给每张 Part 2 卡都配了一篇。只在这一道题被真的练过时才带出来，
    # 练习页/题面接口一律不下发——否则用户开考就看见答案。
    reference_answer = None
    if request.script_id and request.mode in ("drill_p2", "mock"):
        card = _find_script(load_topics(), request.script_id, "drill_p2")
        if card:
            reference_answer = str(card.get("sample_answer") or "").strip() or None

    # 答题骨架：按这次真的问到的那组题判类型。不能拿 request.topic 判——
    # Part 1 的 topic 是话题名（Study / Your home），不是问句，分类会永远落到兜底类。
    answer_frame = None
    if request.mode in answer_frames.SUPPORTED_MODES:
        card = _find_script(load_topics(), request.script_id, request.mode) if request.script_id else None
        if card:
            key = "questions" if request.mode == "drill_p1" else "asks"
            questions = card.get(key) or []
        else:
            # 没有 script_id（旧客户端 / 深链）时退化成用 topic 单句判类，判不出就用兜底类
            questions = [request.topic] if request.topic else []
        answer_frame = answer_frames.build_frame(request.mode, questions)

    report = ielts_service.build_report(
        transcript=transcript,
        assessed=assessed,
        measured=measured,
        mode=request.mode,
        topic=request.topic,
        target_band=target_band,
        audio_url=audio_url,
        part2=part2,
        duration_sec=duration,
        text_mode=request.text_mode,
        # next_task 要能带着「练哪一道题」回前端，所以这次用的 script_id 必须传进去
        script_id=request.script_id,
        reference_answer=reference_answer,
        answer_frame=answer_frame,
    )

    record_id = None
    # 开放模式验证期：评分结果照常返回，但不写训练记录（记录会在容器重启后丢失，
    # 与其让用户看到一份随时会消失的成绩单，不如 1a 明确「不保存记录」）。
    if request.save and not settings.open_mode:
        record_id = await run_in_threadpool(
            ielts_service.save_record,
            user_id=user["id"],
            mode=request.mode,
            topic=request.topic,
            script_id=request.script_id,
            report=report,
            audio_url=audio_url,
        )
        report["id"] = record_id
        report["meta"]["synced"] = True

    return {
        "record_id": record_id,
        "report": report,
        "quota": await run_in_threadpool(ielts_service.quota, user["id"], activated),
    }


# ---------------------------------------------------------------- 记录

@router.get("/stats")
async def stats(user: dict = Depends(require_active_user)):
    return await run_in_threadpool(ielts_service.get_stats, user["id"])


@router.get("/favorites")
async def favorites(user: dict = Depends(require_active_user)):
    return {"items": await run_in_threadpool(ielts_service.list_favorites, user["id"])}


@router.post("/favorites/{mode}/{script_id}")
async def add_favorite(
    mode: str = Path(pattern="^(drill_p1|drill_p2|drill_p3)$"),
    script_id: str = Path(max_length=64),
    user: dict = Depends(require_active_user),
):
    if not _find_script(load_topics(), script_id, mode):
        raise HTTPException(status_code=404, detail="题目不存在")
    await run_in_threadpool(ielts_service.set_favorite, user["id"], mode, script_id, True)
    return {"ok": True, "mode": mode, "script_id": script_id}


@router.delete("/favorites/{mode}/{script_id}")
async def remove_favorite(
    mode: str = Path(pattern="^(drill_p1|drill_p2|drill_p3)$"),
    script_id: str = Path(max_length=64),
    user: dict = Depends(require_active_user),
):
    await run_in_threadpool(ielts_service.set_favorite, user["id"], mode, script_id, False)
    return {"ok": True, "mode": mode, "script_id": script_id}


@router.get("/records")
async def records(
    limit: int = Query(default=30, ge=1, le=100),
    user: dict = Depends(require_active_user),
):
    items = await run_in_threadpool(ielts_service.list_records, user["id"], limit)
    return {"items": items}


@router.get("/records/{record_id}")
async def record_detail(record_id: str, user: dict = Depends(require_active_user)):
    report = await run_in_threadpool(ielts_service.get_record, record_id, user["id"])
    if not report:
        raise HTTPException(status_code=404, detail="记录不存在")
    return {"report": report}


@router.get("/audio/{filename}")
async def audio_file(
    filename: str,
    request: Request,
    token: str | None = Query(default=None),
):
    """录音回放。播放器不带 Authorization 头，所以额外支持 ?token=。"""
    raw = (token or "").strip()
    if not raw:
        auth = request.headers.get("authorization", "")
        if auth.lower().startswith("bearer "):
            raw = auth[7:].strip()
    if not raw:
        if settings.open_mode:
            user_id = auth_service.WEB_GUEST_ID
        elif is_dev_env():
            user_id = "dev-local"
        else:
            raise HTTPException(status_code=401, detail="请先登录")
    else:
        try:
            user_id = auth_service.verify_token(raw)["sub"]
        except ValueError as exc:
            if settings.open_mode:
                user_id = auth_service.WEB_GUEST_ID
            else:
                raise HTTPException(status_code=401, detail=str(exc)) from exc

    if "/" in filename or "\\" in filename or not filename.endswith(".wav"):
        raise HTTPException(status_code=400, detail="文件名不合法")
    # 录音也是训练产物：未激活不给听。这个接口自己解析令牌、不走依赖注入，
    # 所以用 is_active_user 判断（与 practice/reading 的 audio 保持同一口径）。
    if not await run_in_threadpool(activation_service.is_active_user, user_id):
        raise HTTPException(status_code=403, detail="NEED_ACTIVATION")
    path = asr_en_service.AUDIO_DIR / filename
    if not path.exists():
        raise HTTPException(status_code=404, detail="录音不存在")
    if not await run_in_threadpool(ielts_service.has_audio_for_user, filename, user_id):
        raise HTTPException(status_code=404, detail="录音不存在")
    return FileResponse(path, media_type="audio/wav")


# ---------------------------------------------------------------- 偏好与额度

class PrefsRequest(BaseModel):
    exam_date: str | None = Field(default=None, max_length=10)
    target_band: float | None = Field(default=None, ge=1, le=9)


@router.get("/prefs")
async def get_prefs(user: dict = Depends(current_user)):
    return await run_in_threadpool(ielts_service.get_prefs, user["id"])


@router.put("/prefs")
async def put_prefs(request: PrefsRequest, user: dict = Depends(current_user)):
    band = request.target_band
    if band is not None:
        band = ielts_service.normalize_band(band)
        if band is None:
            raise HTTPException(status_code=400, detail="目标分必须是 1–9 之间的 0.5 倍数")
    if request.exam_date and len(request.exam_date) != 10:
        raise HTTPException(status_code=400, detail="考试日期格式应为 YYYY-MM-DD")
    return await run_in_threadpool(
        ielts_service.save_prefs, user["id"], request.exam_date, band
    )


@router.get("/quota")
async def get_quota(user: dict = Depends(current_user)):
    """额度快照 + 可用范围。

    scope 一起下发是因为首页要在“点进去之前”就知道哪张卡能不能进——
    否则用户点了「问答模式」被 403 弹回来，才知道自己没买 Part 1。
    """
    activated = await run_in_threadpool(activation_service.is_active_user, user["id"])
    snapshot = await run_in_threadpool(ielts_service.quota, user["id"], activated)
    status = await run_in_threadpool(activation_service.get_status, user["id"])
    return {**snapshot, "scope": status["scope"], "open_mode": settings.open_mode}


@router.get("/status")
async def status():
    """给前端判断「雅思模块是否可用」，模型没装时页面要能提前告知而不是点了没反应。

    `open_mode` 公开给前端用来识别验证期免账号模式（隐藏会员/记录入口、跳过登录页）。
    """
    return {
        "en_model_ready": asr_en_service.resolve_model_dir().exists(),
        "asr": asr_en_service.asr_status(),
        "rubric_version": "ielts-3dim-v1",
        "topics_version": load_topics().get("version"),
        "open_mode": settings.open_mode,
    }
