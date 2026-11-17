import json
import httpx
from app.core.config import settings

SYSTEM_PROMPT = """你是一名严谨、友善的中文表达训练教练。只评价表达质量，不评价观点立场。必须引用用户回答中的具体证据，不得编造用户没有说过的内容。请只返回符合要求的 JSON 对象，不要输出 Markdown。总分 100 分，五个维度各 0-20 分：切题程度、观点清晰度、结构完整度、论据支撑、语言简洁度。若输入信息不足，明确说明分析局限。"""

async def analyze_answer(practice_type: str, prompt: str, transcript: str) -> dict:
    if not settings.deepseek_api_key:
        raise RuntimeError("尚未配置 DEEPSEEK_API_KEY")
    user_content = f"训练类型：{practice_type}\n题目/任务：{prompt}\n用户回答：{transcript}\n\n请返回 JSON，字段：total_score, overall_comment, dimensions（包含 name, score, comment, evidence）, strengths, improvements, suggested_structure, sample_answer, retry_task。"
    headers = {"Authorization": f"Bearer {settings.deepseek_api_key}", "Content-Type": "application/json"}
    payload = {"model": settings.deepseek_model, "temperature": 0.3, "response_format": {"type": "json_object"}, "messages": [{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": user_content}]}
    async with httpx.AsyncClient(timeout=60) as client:
        response = await client.post(f"{settings.deepseek_base_url}/chat/completions", headers=headers, json=payload)
        response.raise_for_status()
        data = response.json()
    content = data["choices"][0]["message"]["content"]
    return json.loads(content)
