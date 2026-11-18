import json
import httpx
from app.core.config import settings

LEVEL_GUIDE = {
    "beginner": "入门：使用非常短的句子和高频词汇；每次只问一个简单问题；必要时给出句型开头。",
    "elementary": "初级：使用常见日常词汇和简单复合句；语速感受应轻松；一次只推进一个话题。",
    "intermediate": "中级：使用自然的日常表达和适度复杂句；追问原因、细节和例子。",
    "advanced": "高级：使用自然、地道且有挑战性的表达；可讨论抽象观点、商务沟通和细微语气。",
}

TOPIC_GUIDE = {
    "daily": "日常交流",
    "travel": "旅行出行",
    "work": "职场沟通",
    "interview": "求职面试",
    "business": "商务交流",
    "campus": "校园学习",
}

MODE_GUIDE = {
    "scene": "情景对话。你要扮演场景中的真实对话对象，保持角色身份，围绕一个具体任务进行多轮交流。",
    "free": "自由口语。你是英语口语教练，围绕主题与用户自然交流，帮助用户持续表达，不要把交流变成考试盘问。",
}

async def _deepseek_json(system_prompt: str, user_prompt: str) -> dict:
    if not settings.deepseek_api_key:
        raise RuntimeError("尚未配置 DEEPSEEK_API_KEY。请先在 backend/.env 中填写密钥。")
    headers = {
        "Authorization": f"Bearer {settings.deepseek_api_key}",
        "Content-Type": "application/json",
    }
    payload = {
        "model": settings.deepseek_model,
        "temperature": 0.55,
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
    }
    async with httpx.AsyncClient(timeout=75) as client:
        response = await client.post(
            f"{settings.deepseek_base_url.rstrip('/')}/chat/completions",
            headers=headers,
            json=payload,
        )
        response.raise_for_status()
        data = response.json()
    content = data["choices"][0]["message"]["content"]
    return json.loads(content)


async def english_chat(request) -> dict:
    level = LEVEL_GUIDE[request.level]
    topic = TOPIC_GUIDE.get(request.topic, request.topic)
    mode = MODE_GUIDE[request.mode]
    system = f"""You are a warm, patient, skilled English conversation partner and speaking coach for Chinese learners.
Your task is to keep a natural spoken-English conversation going, not to lecture.
Learner level: {level}
Topic: {topic}
Mode: {mode}
Rules:
- Your reply must primarily be natural English and suitable for the learner's level.
- Keep each reply concise: usually 1-3 short sentences, then ask at most ONE relevant follow-up question.
- Stay in character during scene practice. Do not abruptly change topic.
- Do not fabricate what the learner said. Never shame or over-correct.
- Return Chinese translation of your English reply, concise and natural.
- If correction_mode is instant and the learner made a meaningful error, give one short correction in Chinese with a better English sentence. If correction_mode is after, leave correction empty.
- helpful_phrases should contain 0-2 short useful English phrases relevant to the turn, each with a brief Chinese meaning.
- When there is no user message and no history, start the selected practice naturally with a greeting/opening line.
Return ONLY JSON with keys: reply, translation, correction, helpful_phrases (array of strings)."""
    history = [{"role": m.role, "content": m.content} for m in request.history[-16:]]
    user_prompt = json.dumps({
        "user_message": request.user_message,
        "recent_conversation": history,
        "correction_mode": request.correction_mode,
        "instruction": "Generate the next conversational turn. If the conversation is empty, start it.",
    }, ensure_ascii=False)
    return await _deepseek_json(system, user_prompt)


async def english_review(request) -> dict:
    level = LEVEL_GUIDE[request.level]
    topic = TOPIC_GUIDE.get(request.topic, request.topic)
    conversation = [{"role": m.role, "content": m.content} for m in request.conversation]
    system = f"""You are an evidence-based English speaking tutor for Chinese learners. The learner is a Chinese native speaker who CANNOT read English commentary, so every explanatory field MUST be written in Simplified Chinese.
Learner level: {level}
Topic: {topic}
Evaluate only what can reasonably be inferred from the conversation text.
Do NOT claim to evaluate pronunciation, accent, intonation, speaking speed, or fluency from text alone.
Use a supportive tone. Do not penalize opinions or invent errors. If the transcript is short, say the assessment is preliminary.

Score these five dimensions, 0-20 each. The "name" field MUST be the Chinese label below, exactly:
- task_completion -> 任务完成度
- grammar -> 语法准确度
- vocabulary -> 词汇丰富度
- naturalness -> 表达自然度
- relevance -> 内容相关性

Language rules (critical):
- overall_comment, level_observation, every dimensions[].comment, every corrections[].reason, every strengths[], every improvements[], next_practice: Simplified Chinese only.
- dimensions[].evidence: copy the learner's exact English words from the transcript, do not translate.
- corrections[].original and corrections[].revised: keep as English sentences.
- useful_phrases: each item formatted as "English phrase —— 中文含义与使用场景", e.g. "I'd like... —— 礼貌点单，比 I want 更自然".

Content rules:
- Every dimension comment must name the specific grammar/vocabulary/naturalness issue found, not generic praise.
- Provide up to 5 useful corrections, up to 5 useful phrases, 1-3 strengths, 1-3 improvements, and one concrete next practice.
Return ONLY a JSON object with keys: total_score, overall_comment, level_observation, dimensions (array of name, score, comment, evidence), corrections (array of original, revised, reason), useful_phrases, strengths, improvements, next_practice."""
    user_prompt = json.dumps({"conversation": conversation}, ensure_ascii=False)
    return await _deepseek_json(system, user_prompt)


# ============================================================================
# 实时通话（全双工）支撑：流式回复 + 句子切分 + 旁路补充信息
# ============================================================================

# 句末标点（英文为主，兼容中文标点防止模型偶发输出）
_SENTENCE_CHARS = set("。！？.!?…")
_CLOSING_CHARS = set("\"'”’)）]】")
# 这些以句点结尾的词不是句子结尾，避免把 "Mr." 切成一句
_ABBREVIATIONS = {
    "mr.", "mrs.", "ms.", "dr.", "prof.", "st.", "vs.", "etc.",
    "e.g.", "i.e.", "a.m.", "p.m.", "u.s.", "u.k.", "no.", "jr.",
}


class SentenceSplitter:
    """把流式 token 增量切成适合 TTS 的句子。

    设计目标：让第一句尽可能早地离开服务端。
    - 遇到句末标点且其后是空白/结尾，立即切分
    - 常见缩写不切分
    - 长时间没有句末标点（超过 soft_limit）时在逗号处兜底切分，避免"憋句子"
    """

    def __init__(self, soft_limit: int = 140) -> None:
        self._buffer = ""
        self._soft_limit = soft_limit

    def feed(self, delta: str) -> list[str]:
        self._buffer += delta
        ready: list[str] = []
        while True:
            cut = self._find_sentence_cut()
            if cut is None:
                break
            sentence = self._buffer[:cut].strip()
            self._buffer = self._buffer[cut:]
            if sentence:
                ready.append(sentence)
        if len(self._buffer) >= self._soft_limit:
            soft = self._find_soft_cut()
            if soft:
                sentence = self._buffer[:soft].strip()
                self._buffer = self._buffer[soft:]
                if sentence:
                    ready.append(sentence)
        return ready

    def _find_sentence_cut(self) -> int | None:
        text = self._buffer
        for index, char in enumerate(text):
            if char not in _SENTENCE_CHARS:
                continue
            if index + 1 < len(text) and not text[index + 1].isspace():
                continue
            end = index + 1
            while end < len(text) and (text[end] in _SENTENCE_CHARS or text[end] in _CLOSING_CHARS):
                end += 1
            candidate = text[:end].strip()
            if candidate.lower() in _ABBREVIATIONS:
                continue
            return end
        return None

    def _find_soft_cut(self) -> int | None:
        text = self._buffer
        for separator in (",", ";", ":", "，", "；", "："):
            position = text.rfind(separator)
            if position > 40:
                return position + 1
        position = text.rfind(" ")
        return position + 1 if position > 40 else None

    def flush(self) -> str:
        remainder = self._buffer.strip()
        self._buffer = ""
        return remainder


def _realtime_system_prompt(level: str, mode: str, topic: str, first_turn: bool) -> str:
    opening = (
        "This is the very first turn: greet the learner naturally and open the scene with one short question."
        if first_turn
        else "The conversation is already running. Do NOT greet again. Respond to what the learner just said and keep it moving."
    )
    return f"""You are a real-time voice conversation partner on a live phone call with a Chinese learner of English. Everything you write will be spoken aloud by a text-to-speech engine, so it must sound natural when HEARD, not when read.

Learner level: {level}
Topic: {topic}
Mode: {mode}
{opening}

Hard rules for your reply:
- Output ONLY the English words you would say out loud. No markdown, no bullet points, no emoji, no stage directions, no Chinese characters, no surrounding quotes.
- Speak like a real person on a call: short sentences, contractions (I'm, let's, that's), natural rhythm.
- Length: 1-2 short sentences, roughly 8-25 words. Never more than 3 sentences. This is a conversation, not a monologue.
- Almost always finish with one short question or an inviting cue so the learner keeps talking.
- Never say you are an AI. Never explain grammar in the reply itself (grammar feedback is handled elsewhere).
- If the learner cut you off mid-sentence, continue the idea briefly instead of starting over.
- Never output JSON, never output a translation, never output your reasoning."""


async def stream_english_chat(
    level: str,
    mode: str,
    topic: str,
    history: list[dict],
    user_message: str,
):
    """流式产出英文回复。

    yield ("delta", 文本增量) 与 ("sentence", 完整句子)，句子用于分段 TTS。
    调用方可通过取消任务来中断（barge-in）。
    """
    if not settings.deepseek_api_key:
        raise RuntimeError("尚未配置 DEEPSEEK_API_KEY。请先在 backend/.env 中填写密钥。")

    first_turn = not any(item.get("role") == "user" for item in history) and not user_message
    system = _realtime_system_prompt(level, mode, topic, first_turn)

    messages: list[dict] = [{"role": "system", "content": system}]
    for item in history[-16:]:
        role = item.get("role")
        content = (item.get("content") or "").strip()
        if role in ("user", "assistant") and content:
            messages.append({"role": role, "content": content})
    if user_message.strip():
        messages.append({"role": "user", "content": user_message.strip()})

    payload = {
        "model": settings.deepseek_model,
        "temperature": 0.7,
        "stream": True,
        "max_tokens": 200,
        "messages": messages,
    }
    headers = {
        "Authorization": f"Bearer {settings.deepseek_api_key}",
        "Content-Type": "application/json",
    }
    splitter = SentenceSplitter()
    timeout = httpx.Timeout(60.0, connect=10.0)

    async with httpx.AsyncClient(timeout=timeout) as client:
        async with client.stream(
            "POST",
            f"{settings.deepseek_base_url.rstrip('/')}/chat/completions",
            headers=headers,
            json=payload,
        ) as response:
            if response.status_code != 200:
                body = (await response.aread()).decode("utf-8", "ignore")[:300]
                raise RuntimeError(f"AI 流式调用失败（{response.status_code}）：{body}")
            async for line in response.aiter_lines():
                if not line or not line.startswith("data:"):
                    continue
                chunk = line[5:].strip()
                if chunk == "[DONE]":
                    break
                try:
                    data = json.loads(chunk)
                except json.JSONDecodeError:
                    continue
                choices = data.get("choices") or []
                if not choices:
                    continue
                delta = (choices[0].get("delta") or {}).get("content") or ""
                if not delta:
                    continue
                yield ("delta", delta)
                for sentence in splitter.feed(delta):
                    yield ("sentence", sentence)

    remainder = splitter.flush()
    if remainder:
        yield ("sentence", remainder)


async def enrich_english_turn(level: str, user_message: str, assistant_reply: str) -> dict:
    """旁路补充：为刚说完的一句生成中文翻译、纠错与句型。

    这条路刻意不参与语音播报，晚到也不影响通话流畅度。
    """
    system = f"""You are a bilingual English coach supporting a Chinese learner during a live voice call.
Learner level: {level}

Given the learner's last utterance and the tutor's spoken reply, return ONE JSON object with:
- translation: natural Simplified Chinese translation of the tutor's reply.
- correction: if the learner's utterance contains a meaningful grammar/vocabulary error, give ONE short Simplified Chinese note plus the better English sentence. If there is no real error, return an empty string. Never invent errors.
- phrases: 0-2 short items, each formatted as "English phrase —— 中文含义", taken from or useful for this turn.

Rules: commentary in Simplified Chinese; example sentences stay in English; keep everything short; return JSON only with keys translation, correction, phrases."""
    user_prompt = json.dumps(
        {"learner_said": user_message, "tutor_replied": assistant_reply},
        ensure_ascii=False,
    )
    result = await _deepseek_json(system, user_prompt)
    return {
        "translation": str(result.get("translation") or "").strip(),
        "correction": str(result.get("correction") or "").strip(),
        "phrases": [str(item).strip() for item in (result.get("phrases") or []) if str(item).strip()][:2],
    }
