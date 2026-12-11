"""《2026 Q1 口语机经库（答案版）》→ 结构化题库 JSON。

清洗：去页眉（雅思教研中心 / 页码 / 雅思研发中心）与分页标记。
Part 1：话题行（下一行是「1  …?」）→ 若干编号题目 → 每题一段「示例回答」。
Part 2&3：以单独一行的 Describe … 为卡起点，取 You should say 四条提示、
示例回答范文、以及紧随的 Part 3 追问与回答。

只做结构化，不改写原文。
"""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "资料" / "_extract" / "口语补充--2._2026年第一季度雅思口语机经库-答案版.txt"
OUT = ROOT / "资料" / "_extract" / "parsed_bank.json"

DROP_TAGS = {"保留旧题", "当季新题", "本季新题"}


def clean_lines(raw: str) -> list[str]:
    out = []
    for ln in raw.split("\n"):
        s = ln.strip()
        if re.fullmatch(r"--- page \d+ ---", s):
            out.append("")
            continue
        if s in ("雅思教研中心", "雅思研发中心"):
            continue
        if re.fullmatch(r"\d{1,3}", s):
            continue
        out.append(re.sub(r"[ \t]+", " ", ln.rstrip()))
    return out


def squash(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip()


raw = SRC.read_text(encoding="utf-8")
lines = clean_lines(raw)
joined = "\n".join(lines)
joined = re.sub(r"\n{2,}", "\n", joined)

chunks = re.split(r"(?m)^Topic Pool——(.+)$", joined)
sections: dict[str, str] = {}
for i in range(1, len(chunks), 2):
    sections[chunks[i].strip()] = chunks[i + 1]
print("sections:", list(sections))

# ------------------------------------------------ Part 1
p1: list[dict] = []
body = [x.strip() for x in sections.get("Part 1", "").split("\n")]


def is_topic_line(idx: int) -> bool:
    s = body[idx]
    if not s or s[0].isdigit() or "?" in s or len(s) > 40:
        return False
    nxt = next((x for x in body[idx + 1:] if x), "")
    return bool(re.match(r"^1\s+\S", nxt))


i = 0
while i < len(body):
    if not is_topic_line(i):
        i += 1
        continue
    topic = {"topic": body[i], "questions": []}
    i += 1
    cur = None
    buf: list[str] = []
    while i < len(body) and not is_topic_line(i):
        s = body[i]
        m = re.match(r"^(\d{1,2})\s+(.+\?)\s*$", s)
        if m:
            if cur:
                cur["answer"] = squash(" ".join(buf))
                topic["questions"].append(cur)
            cur, buf = {"q": m.group(2).strip(), "answer": ""}, []
        elif s == "示例回答":
            pass
        elif cur and s and s not in DROP_TAGS:
            buf.append(s)
        i += 1
    if cur:
        cur["answer"] = squash(" ".join(buf))
        topic["questions"].append(cur)
    if topic["questions"]:
        p1.append(topic)

print(f"Part 1: {len(p1)} 话题 / {sum(len(t['questions']) for t in p1)} 题")

# ------------------------------------------------ Part 2 & 3
p23 = sections.get("Part 2&3", "")
starts = [m.start() for m in re.finditer(r"(?m)^Describe .+$", p23)]
cards = []
for k, st in enumerate(starts):
    end = starts[k + 1] if k + 1 < len(starts) else len(p23)
    blk = [x.strip() for x in p23[st:end].split("\n") if x.strip()]
    title = blk[0].rstrip(".") + "."

    bullets: list[str] = []
    try:
        j = next(idx for idx, x in enumerate(blk) if x.lower().startswith("you should say"))
        for x in blk[j + 1:]:
            if x.startswith("示例回答") or x in DROP_TAGS or x == "本季新题":
                break
            bullets.append(x)
    except StopIteration:
        pass

    essay = ""
    try:
        j = next(idx for idx, x in enumerate(blk) if x.startswith("示例回答"))
        tail = []
        for x in blk[j + 1:]:
            if re.match(r"^Part 3$", x):
                break
            tail.append(x)
        essay = squash(" ".join(tail))
    except StopIteration:
        pass

    p3: list[dict] = []
    if "Part 3" in blk:
        seg = blk[blk.index("Part 3") + 1:]
        q, ans, in_ans = None, [], False
        for x in seg:
            m = re.match(r"^(\d{1,2})\s+(.+\?)\s*$", x)
            if m:
                if q:
                    p3.append({"q": q, "answer": squash(" ".join(ans))})
                q, ans, in_ans = m.group(2).strip(), [], False
            elif x.startswith("示例回答"):
                in_ans = True
            elif in_ans and q and x not in DROP_TAGS:
                ans.append(x)
        if q:
            p3.append({"q": q, "answer": squash(" ".join(ans))})

    cards.append({"title": title, "cue_card": bullets, "sample_answer": essay, "part3": p3})

print(f"Part 2: {len(cards)} 卡 / 四提示 {sum(1 for c in cards if len(c['cue_card']) == 4)}"
      f" / 有范文 {sum(1 for c in cards if len(c['sample_answer'].split()) > 60)}"
      f" / 有 P3 {sum(1 for c in cards if c['part3'])}")
print("P3 题数合计:", sum(len(c["part3"]) for c in cards))
print("范文平均词数:", round(sum(len(c["sample_answer"].split()) for c in cards) / max(1, len(cards))))

OUT.write_text(json.dumps({"part1": p1, "part2": cards}, ensure_ascii=False, indent=1), encoding="utf-8")
print("wrote", OUT)
