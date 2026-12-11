"""Import the Sep-Dec 2026 IELTS speaking PDF into the seasonal bank.

The source PDF stays outside the repository. This script extracts the English
sample answers verbatim and keeps the original topic/category order.
"""
from __future__ import annotations

import argparse
import json
import re
import unicodedata
from pathlib import Path

import pymupdf

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "backend" / "data" / "ielts_topics_2026q3.json"
DEFAULT_SOURCE = Path(r"D:\Downloads\【题目和解析】2026年09月-12口语抢先题库 20260907.pdf")
P1_FAMILY = {
    "Travelling": "places", "Computers or tablets": "tech", "Collecting things": "objects",
    "Street market": "places", "Lost and found": "society", "Rubbish and recycling": "society",
    "Politeness": "people", "Shoes": "objects", "Tiredness": "events", "Paper": "objects",
    "Fruit and vegetables": "events", "Advertisement": "media", "Secondary school": "study",
    "Name": "people", "Tidiness": "objects", "Mirrors": "objects", "Teachers": "people",
    "Social media": "media", "Dream and ambition": "events", "Music": "media", "Science": "study",
    "Watch": "objects", "Websites": "media", "Cars": "objects", "Shopping": "events",
    "Clothing": "objects", "Headphones": "objects", "Jokes and Comedies": "media",
    "Outer space and stars": "study", "Singing": "events", "Evening time": "events",
    "Films or cinemas": "media", "History": "study", "Old buildings": "places",
    "Public gardens and parks": "places", "Sports programs": "media", "Morning routines": "events",
    "Art": "media",
}
CATEGORY_NAMES = {
    "people": ("People", "人物"), "places": ("Places", "地点与空间"),
    "objects": ("Objects", "物品与所有物"), "events": ("Events", "事件与经历"),
    "media": ("Media", "媒体与娱乐"), "study": ("Study", "学习与工作"),
    "society": ("Society", "社会与观点"), "tech": ("Technology", "科技与变化"),
}
CATEGORY_RE = re.compile(r"^(People|Event|Place|Object)【([^】]+)】$")
QUESTION_RE = re.compile(r"^Question\s+(\d+)\s*:\s*(.*)$", re.I)
SAMPLE_RE = re.compile(r"^Sample\s+Answer\s*:\s*(.*)$", re.I)
CJK_RE = re.compile(r"[\u3400-\u9fff]")


def clean_lines(text: str) -> list[str]:
    result = []
    for raw in text.splitlines():
        line = re.sub(r"\s+", " ", raw).strip()
        if not line or re.fullmatch(r"\d{1,3}", line):
            continue
        if "2026 年09-12 月Part" in line and "抢先题库和解析" in line:
            if "保留题目" in line:
                result.append("【保留题目】")
            elif "当季新题" in line:
                result.append("【当季新题】")
            continue
        if line in {"Part 1", "Part 2&3"}:
            continue
        result.append(line)
    return result


def source_status(lines: list[str], index: int) -> str:
    status = "current"
    for line in lines[:index + 1]:
        if "保留题目" in line:
            status = "retained"
        elif "当季新题" in line:
            status = "current"
    return status


def squash(lines: list[str]) -> str:
    return re.sub(r"\s+", " ", " ".join(lines)).strip()


def english_answer(lines: list[str]) -> str:
    # Chinese analysis and bilingual phrase tables are outside the sample-answer
    # blocks, but this guard prevents any layout spill from entering the answer.
    return squash([line for line in lines if not CJK_RE.search(line)])


def slug(value: str) -> str:
    value = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode().lower()
    value = re.sub(r"[^a-z0-9]+", "-", value).strip("-")
    return (value[:40].rstrip("-") or "topic")


def extract_p1(lines: list[str], pages: list[int]) -> list[dict]:
    starts = [i for i, line in enumerate(lines) if QUESTION_RE.match(line) and QUESTION_RE.match(line).group(1) == "1"]
    records = []
    for pos, start in enumerate(starts):
        end = starts[pos + 1] if pos + 1 < len(starts) else len(lines)
        block = lines[start:end]
        topic = lines[start - 1]
        questions, answers = [], []
        q = None
        answer_lines = []
        in_answer = False
        for line in block:
            qm = QUESTION_RE.match(line)
            am = SAMPLE_RE.match(line)
            if qm:
                if q is not None:
                    questions.append(q)
                    answers.append(english_answer(answer_lines))
                q = ""
                answer_lines = []
                in_answer = False
                if qm.group(2):
                    q = qm.group(2).strip()
            elif am:
                in_answer = True
                if am.group(1):
                    answer_lines.append(am.group(1))
            elif in_answer:
                if not CJK_RE.search(line) and not line.startswith("Useful phrases:"):
                    answer_lines.append(line)
            elif q is not None and line != "Useful phrases:":
                # The prompt follows the Question N label and ends at Useful phrases.
                if not CJK_RE.search(line):
                    q = squash([q, line]) if q else line
        if q is not None:
            questions.append(q)
            answers.append(english_answer(answer_lines))
        if not questions:
            continue
        page = pages[start]
        records.append({
            "topic": topic,
            "questions": questions,
            "answers": answers,
            "source_status": source_status(lines, start),
            "source_page": page,
        })
    return records


def extract_p23(lines: list[str], pages: list[int]) -> tuple[list[dict], list[dict]]:
    starts = [i for i, line in enumerate(lines) if re.match(r"Describe\s+", line, re.I)]
    p2: list[dict] = []
    p3: list[dict] = []
    category = None
    for start in starts:
        end = next((j for j in starts if j > start), len(lines))
        block = lines[start:end]
        for line in lines[:start]:
            match = CATEGORY_RE.match(line)
            if match:
                category = (match.group(1), match.group(2))
        if category is None:
            raise ValueError(f"No source category before PDF page {pages[start]}: {block[0]}")

        title = block[0].strip()
        try:
            cue_start = next(i for i, line in enumerate(block) if line.lower().startswith("you should say"))
        except StopIteration as exc:
            raise ValueError(f"Missing cue-card prompts: {title}") from exc
        cue_card = []
        for line in block[cue_start + 1:]:
            if line.startswith("教师的解析") or line.startswith("Sample Answer:") or line == "Part 3":
                break
            if not CJK_RE.search(line) and not line.startswith("You should say"):
                cue_card.append(line)
        if len(cue_card) == 3:
            split = re.match(r"^(.*?)\s+and explain\s+(.+)$", cue_card[-1], re.I)
            if split:
                cue_card[-1:] = [split.group(1), "And explain " + split.group(2)]
        if not 3 <= len(cue_card) <= 5:
            raise ValueError(f"Unexpected cue-card prompt count for {title}: {cue_card}")

        p3_marker = next((i for i, line in enumerate(block) if line == "Part 3"), len(block))
        p2_marker = next((i for i, line in enumerate(block[:p3_marker]) if SAMPLE_RE.match(line)), None)
        p2_answer = ""
        if p2_marker is not None:
            marker = SAMPLE_RE.match(block[p2_marker])
            body = ([marker.group(1)] if marker.group(1) else []) + block[p2_marker + 1:p3_marker]
            p2_answer = english_answer(body)
        if not p2_answer:
            raise ValueError(f"Missing Part 2 sample answer: {title}")

        # Keep the PDF's source family label; keys stay stable for APIs and scripts.
        family_key = {"People": "people", "Event": "events", "Place": "places", "Object": "objects"}[category[0]]
        status = source_status(lines, start)
        source_page = pages[start]
        card_no = len(p2) + 1
        p2_id = f"p2-q3-{family_key}-{slug(title.removeprefix('Describe '))}-{card_no:02d}"
        p2.append({
            "family_key": family_key,
            "name_en": category[0],
            "name_cn": category[1],
            "item": {
                "id": p2_id,
                "title": title,
                "cue_card": [*cue_card[:-1],
                             "and " + cue_card[-1][4:] if cue_card[-1][:4].lower() == "and " else cue_card[-1]],
                "challenge": [],
                "sample_answer": p2_answer,
                "source_status": status,
                "source_page": source_page,
            },
        })

        asks: list[str] = []
        answers: list[str] = []
        idx = p3_marker + 1
        while idx < len(block):
            qm = QUESTION_RE.match(block[idx])
            if not qm:
                idx += 1
                continue
            question = qm.group(2).strip()
            idx += 1
            while idx < len(block) and not SAMPLE_RE.match(block[idx]):
                if not CJK_RE.search(block[idx]) and not block[idx].startswith("Part 3"):
                    question = squash([question, block[idx]]) if question else block[idx]
                idx += 1
            if idx >= len(block):
                raise ValueError(f"Missing Part 3 answer for {title}: {question}")
            am = SAMPLE_RE.match(block[idx])
            answer_lines = [am.group(1)] if am.group(1) else []
            idx += 1
            while idx < len(block) and not QUESTION_RE.match(block[idx]):
                if not CJK_RE.search(block[idx]):
                    answer_lines.append(block[idx])
                idx += 1
            answer = english_answer(answer_lines)
            if not question.endswith("?") or not answer:
                raise ValueError(f"Invalid Part 3 pair under {title}: {question!r}")
            asks.append(question)
            answers.append(answer)

        if not asks:
            raise ValueError(f"No Part 3 questions for {title}")
        for offset in range(0, len(asks), 3):
            group_asks = asks[offset:offset + 3]
            group_answers = answers[offset:offset + 3]
            suffix = f"-{offset // 3 + 1}" if offset else ""
            p3.append({
                "family_key": family_key,
                "name_en": category[0],
                "name_cn": category[1],
                "item": {
                    "id": f"p3-q3-{family_key}-{slug(title.removeprefix('Describe '))}-{card_no:02d}{suffix}",
                    "asks": group_asks,
                    "answers": group_answers,
                    "related_part2_id": p2_id,
                    "challenge": [],
                    "source_status": status,
                    "source_page": source_page,
                },
            })
    return p2, p3


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("pdf", nargs="?", type=Path, default=DEFAULT_SOURCE)
    args = parser.parse_args()
    if not args.pdf.is_file():
        raise SystemExit(f"Source PDF not found: {args.pdf}")
    doc = pymupdf.open(args.pdf)
    if len(doc) != 193:
        raise ValueError(f"Expected the reviewed 193-page source; got {len(doc)} pages")
    raw_pages = [clean_lines(page.get_text(sort=True)) for page in doc]
    # The PDF's table of contents occupies pages 1-4. Part 1 is pp. 6-43;
    # Part 2/3 is pp. 44-193. Retain source page numbers for review.
    p1_lines = []
    p1_pages = []
    for page_no in range(6, 44):
        p1_lines.extend(raw_pages[page_no - 1])
        p1_pages.extend([page_no] * len(raw_pages[page_no - 1]))
    p23_lines = []
    p23_pages = []
    for page_no in range(44, 194):
        p23_lines.extend(raw_pages[page_no - 1])
        p23_pages.extend([page_no] * len(raw_pages[page_no - 1]))

    p1 = extract_p1(p1_lines, p1_pages)
    p2, p3 = extract_p23(p23_lines, p23_pages)
    families: dict[str, dict] = {}
    for index, item in enumerate(p1, 1):
        family_key = P1_FAMILY.get(item["topic"])
        if not family_key:
            raise ValueError(f"Unmapped Part 1 topic: {item['topic']}")
        family_names = CATEGORY_NAMES[family_key]
        fam = families.setdefault(family_key, {
            "key": family_key, "name_en": family_names[0], "name_cn": family_names[1],
            "part1": [], "part2": [], "part3": [],
        })
        item["id"] = f"p1-q3-{slug(item['topic'])}-{index:02d}"
        item["challenge"] = []
        item["source_order"] = index - 1
        fam["part1"].append(item)
    for collection, part in ((p2, "part2"), (p3, "part3")):
        for record in collection:
            key = record["family_key"]
            fam = families.setdefault(key, {
                "key": key, "name_en": record["name_en"], "name_cn": record["name_cn"],
                "part1": [], "part2": [], "part3": [],
            })
            fam[part].append(record["item"])

    data = {
        "_comment": "2026 Sep-Dec IELTS speaking topics imported verbatim from the user-provided PDF. Sample answers are retained as reference content; source_status distinguishes current and retained topics.",
        "version": "2026q3",
        "source_file": args.pdf.name,
        "prep_sec": 60,
        "speak_sec": 120,
        "families": list(families.values()),
    }
    ids = [item["id"] for fam in data["families"] for part in ("part1", "part2", "part3") for item in fam[part]]
    if len(ids) != len(set(ids)):
        raise ValueError(f"Duplicate IDs in generated season bank: {[key for key in set(ids) if ids.count(key) > 1]}")
    if len(p1) != 38 or sum(len(item["questions"]) for item in p1) != 149:
        raise ValueError(f"Unexpected Part 1 coverage: {len(p1)} topics / {sum(len(x['questions']) for x in p1)} questions")
    if len(p2) != 68 or sum(len(x['item']['asks']) for x in p3) != 253:
        raise ValueError(f"Unexpected Part 2/3 coverage: {len(p2)} cards / {sum(len(x['item']['asks']) for x in p3)} follow-ups")
    if any(len(x["questions"]) != len(x["answers"]) or not all(x["answers"]) for x in p1):
        raise ValueError("Part 1 question/answer alignment failed")
    if any(len(x["item"]["asks"]) != len(x["item"]["answers"]) for x in p3):
        raise ValueError("Part 3 question/answer alignment failed")
    OUT.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {OUT}")
    print(f"Part 1: {len(p1)} topic groups / 149 Q&A pairs")
    print(f"Part 2: {len(p2)} cards; Part 3: 253 Q&A pairs")
    print("Part 2 current/retained:", sum(x["item"]["source_status"] == "current" for x in p2), "/", sum(x["item"]["source_status"] == "retained" for x in p2))


if __name__ == "__main__":
    main()
