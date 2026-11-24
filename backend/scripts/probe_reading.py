"""朗读模块联调探针：真调 AI 生成文章 + 真跑 Vosk 识别 + 真算分。

跑法（在 backend 目录）：
    .venv/Scripts/python.exe scripts/probe_reading.py zh
    .venv/Scripts/python.exe scripts/probe_reading.py en

它不是单元测试（会花 AI token、需要模型与密钥），而是上线前的人工验收工具：
单元测试证明公式对，这个脚本证明链路通。
"""
from __future__ import annotations

import asyncio
import re
import sys
import wave
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.services import asr_cn_service, asr_en_service, reading_service

CN_AUDIO = Path("D:/wb-models/cn_reading.wav")
EN_AUDIO = Path("models/test.wav")


def _pcm(path: Path) -> bytes:
    with wave.open(str(path), "rb") as wf:
        assert wf.getnchannels() == 1 and wf.getframerate() == 16000, "需要 16k 单声道"
        return wf.readframes(wf.getnframes())


def _recognise(service, pcm: bytes) -> dict:
    session_id = service.create_session()
    session = service.get_session(session_id)
    for index in range(0, len(pcm), 8000):
        session.feed(pcm[index : index + 8000])
    return session.finish()


async def main(language: str) -> None:
    service = asr_cn_service if language == "zh" else asr_en_service
    audio = CN_AUDIO if language == "zh" else EN_AUDIO

    print(f"=== 1. AI 生成文章（{language}） ===")
    passage = await reading_service.generate_reading(
        language=language, topic="daily", level="b1", length="short", style="narrative"
    )
    print(f"标题：{passage['title']}")
    print(f"字数：{passage['word_count']}（目标 {passage['target_count']}，单位 {passage['unit']}）")
    print(f"难度：{passage['cefr']} {passage['level_label']}｜风格 {passage['style']}")
    print(f"预计时长：{passage['estimated_duration_sec']}s｜关键词：{passage['keywords']}")
    print(f"难点说明：{passage['difficulty_note']}")
    print(f"正文：{passage['body'][:100]}...")

    body = passage["body"]
    if re.search(r"\d", body):
        print("⚠ 正文含数字，违反生成约束（会拉低识别准确度）")
    target, low, high = reading_service._length_spec(language, "short")
    if not low <= passage["word_count"] <= high:
        print(f"⚠ 字数 {passage['word_count']} 不在 {low}-{high} 区间")

    print(f"\n=== 2. 真实录音识别（{audio.name}） ===")
    pcm = _pcm(audio)
    result = _recognise(service, pcm)
    print(f"时长 {result['duration_sec']}s｜词条 {len(result['words'])} 个")
    print(f"识别文本：{result['transcript'][:120]}")

    print("\n=== 3. 以识别文本为原文评分（验证满分路径） ===")
    report = reading_service.evaluate_reading(
        language, result["transcript"], result["transcript"], result["words"], result["duration_sec"]
    )
    print(f"总分 {report['total']}（{report['grade_label']}）")
    for dim in report["dimensions"]:
        print(f"  {dim['name']:<4} {str(dim['score']):>4}  [{dim['source']}]  {dim['note']}")
    print(f"语速/停顿：{report['stats']}")

    print("\n=== 4. 以生成文章为原文评分（验证低分路径与错读清单） ===")
    report2 = reading_service.evaluate_reading(
        language, body, result["transcript"], result["words"], result["duration_sec"]
    )
    print(f"总分 {report2['total']}（{report2['grade_label']}）")
    print(f"漏读 {report2['alignment']['dropped_count']} / 原文 {report2['alignment']['ref_count']}")
    for item in report2["alignment"]["errors"][:5]:
        print(f"  [{item['type']}] 应为「{item['expected']}」实为「{item['heard']}」")

    print("\n=== 5. AI 点评 ===")
    review = await reading_service.review_reading(report2, passage)
    print(f"可用：{review['available']}")
    print(f"点评：{review['summary']}")
    for fix in review["fixes"]:
        print(f"  - {fix}")
    print(f"重点词：{review['focus_word']}")


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1] if len(sys.argv) > 1 else "zh"))
