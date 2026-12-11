"""把机经解析结果转成题库格式，写到 backend/data/ielts_topics_2026q1.json。

为什么不直接改动原题库 ielts_topics.json：
  原文件是人工维护的「最小可用集」，机经是机构季更资料。两者生命周期不同，
  合并进一个文件后，下次季更 diff 会淹没人工修订。分成两个文件、加载时合并，
  季更只要替换这一个文件。
"""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "资料" / "_extract" / "parsed_bank.json"
OUT = ROOT / "backend" / "data" / "ielts_topics_2026q1.json"

data = json.loads(SRC.read_text(encoding="utf-8"))

# Part 1 话题 → 现有话题族。映射只影响「压弱点时给哪一类题」，不影响能不能练。
P1_FAMILY = {
    "Study": "study", "Work": "study", "Doing something well": "study",
    "Typing": "tech",
    "Hometown": "places", "Accommodation": "places", "The area you live in": "places",
    "Public places": "places", "Crowded places": "places", "Buildings": "places",
    "Scenery": "places", "Museums": "places", "Going out": "places",
    "Days off": "events", "Dreams": "events", "Walking": "events",
    "Morning routines": "events", "Childhood activities": "events",
    "Growing vegetables": "events", "Food": "events", "Hobbies": "events",
    "Taking a break": "events", "Sharing": "events",
    "Keys": "objects", "Gifts": "objects", "Shoes": "objects", "Plants": "objects",
    "Reading": "media", "Advertising": "media", "Chatting": "media",
    "Friends": "people", "Sports teams": "people", "Staying with old people": "people",
    "Rules": "society", "Pets and Animals": "society",
}

# Part 2 卡按原文顺序分段：People 13 / Object 15 / Place 5 / Event 25
P2_RANGES = [
    (0, 13, "people"),
    (13, 28, "objects"),
    (28, 33, "places"),
    (33, 58, "events"),
]


def slug(text: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return re.sub(r"-{2,}", "-", s)[:48]


def chunk(seq, size):
    return [seq[i:i + size] for i in range(0, len(seq), size)]


families: dict[str, dict] = {}


def fam(key: str) -> dict:
    return families.setdefault(key, {"key": key, "part1": [], "part2": [], "part3": []})


# ---- Part 1：每 4 题一组
for topic in data["part1"]:
    key = P1_FAMILY.get(topic["topic"])
    if not key:
        print("UNMAPPED topic:", topic["topic"])
        continue
    for n, group in enumerate(chunk(topic["questions"], 4)):
        if len(group) < 2:
            continue
        suffix = f"-{n + 1}" if n else ""
        fam(key)["part1"].append({
            "id": f"p1-q1-{slug(topic['topic'])}{suffix}",
            "topic": topic["topic"],
            "questions": [q["q"] for q in group],
            "challenge": [],
        })

# ---- Part 2：卡 + 范文；每条提示统一成程序里的写法
p2_items = data["part2"]
assert len(p2_items) == 58, len(p2_items)


def family_of_card(idx: int) -> str:
    for lo, hi, key in P2_RANGES:
        if lo <= idx < hi:
            return key
    raise AssertionError(idx)


for idx, card in enumerate(p2_items):
    bullets = list(card["cue_card"])
    assert len(bullets) == 4, (idx, bullets)
    # 最后一条不一定是 "And explain ..."（官方卡也有 "And what you ..."），
    # 统一成小写 and 开头：题面是列表，大写 A 会像另起一行标题
    if bullets[-1][:4].lower() == "and ":
        bullets[-1] = "and " + bullets[-1][4:]
    entry = {
        "id": f"p2-q1-{slug(card['title'].replace('Describe ', ''))}",
        "title": card["title"],
        "cue_card": bullets,
        "challenge": [],
        # 教研范文：283 词均值，报告里作为「参考范例」给学员对照
        "sample_answer": card["sample_answer"],
    }
    fam(family_of_card(idx))["part2"].append(entry)

    # ---- Part 3：紧跟这张卡的追问，每 3 问一组
    asks = [q["q"] for q in card["part3"] if q["q"].endswith("?")]
    for n, group in enumerate(chunk(asks, 3)):
        if len(group) < 2:
            continue
        suffix = f"-{n + 1}" if n else ""
        fam(family_of_card(idx))["part3"].append({
            "id": f"p3-q1-{slug(card['title'].replace('Describe ', ''))}{suffix}",
            "asks": group,
            "challenge": [],
        })

out = {
    "_comment": (
        "2026 Q1 口语机经（新东方在线教研版）导入。由 _verify/build_bank.py 生成，"
        "不要手改；季更时重新生成并整体替换。part2 的 sample_answer 是教研范文，"
        "只在报告里作为「参考范例」出现，练习中不下发。"
    ),
    "version": "2026q1",
    "families": list(families.values()),
}
OUT.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")

p1n = sum(len(f["part1"]) for f in families.values())
p2n = sum(len(f["part2"]) for f in families.values())
p3n = sum(len(f["part3"]) for f in families.values())
print(f"families {len(families)} | p1 {p1n} | p2 {p2n} | p3 {p3n}")
print("size", round(OUT.stat().st_size / 1024), "KB")
for k, f in families.items():
    print(f"  {k:<8} p1 {len(f['part1']):3d}  p2 {len(f['part2']):3d}  p3 {len(f['part3']):3d}")
