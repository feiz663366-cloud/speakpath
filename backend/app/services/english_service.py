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
