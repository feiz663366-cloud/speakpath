"""把《剑10–剑20 听力/阅读同义替换词》解析成结构化词对。

这两份 PDF 是五列表格：来源 / 题号 / 题目词汇 / 原文词汇 / 翻译。
单元格会换行，所以**不能按文本行读**——按 span 的 x 坐标分列，
再用第一列（来源）的 y 作为行锚点，把同一行的高度区间归属给这一行。

产出 backend/data/ielts_synonyms.json。原始 PDF 不进仓库。
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pymupdf

ROOT = Path(__file__).resolve().parents[2]
SRC = {
    "listening": ROOT / "资料" / "听力" / "剑10-剑20听力同义替换词.pdf",
    "reading": ROOT / "资料" / "阅读" / "剑10-剑20阅读同义替换词.pdf",
}
OUT = ROOT / "backend" / "data" / "ielts_synonyms.json"

HEADERS = ("来源", "题号", "题目词汇（短语）", "原文词汇（短语）", "翻译")
CJK = re.compile(r"[\u4e00-\u9fff]")
LATIN_WORD = re.compile(r"^[A-Za-z][A-Za-z'’\-,.()\/ ]*$")


def page_rows(page) -> list[dict]:
    """以「题号」列为行锚点，把每个 span 归给纵向最近的那一行。

    find_tables() 在这两份 PDF 上会丢数据：来源与翻译是**纵向合并单元格**，
    合并组的第二行起整格为空，「improve / refurbish」那两行的中文翻译直接被吞掉。
    按坐标归并反而更完整：题号几乎每行都有，行距 28pt，
    给每个 span 找最近的锚点（±25pt）即可，跨行折行的长短语也能归对。
    """
    COL = {"ref": (0, 80), "no": (80, 105), "a": (105, 245), "b": (245, 395), "zh": (395, 10_000)}

    spans = []
    header_y = None
    for block in page.get_text("dict")["blocks"]:
        if block["type"] != 0:
            continue
        for line in block["lines"]:
            for sp in line["spans"]:
                text = sp["text"].strip()
                if not text:
                    continue
                spans.append({"x": sp["bbox"][0], "y": sp["bbox"][1], "t": text})
    heads = [s for s in spans if s["t"] in HEADERS]
    if len({s["t"] for s in heads}) < 5:
        return []
    header_y = min(s["y"] for s in heads)

    data = [s for s in spans if s["y"] > header_y + 6 and s["t"] not in HEADERS]

    def col_of(x: float) -> str:
        for name, (lo, hi) in COL.items():
            if lo <= x < hi:
                return name
        return ""

    anchors = sorted({round(s["y"], 1) for s in data if col_of(s["x"]) == "no" and s["t"].isdigit()})
    if not anchors:
        return []
    rows = [{"ref": [], "no": [], "a": [], "b": [], "zh": []} for _ in anchors]
    for sp in data:
        col = col_of(sp["x"])
        if not col:
            continue
        best = min(range(len(anchors)), key=lambda i: abs(sp["y"] - anchors[i]))
        if abs(sp["y"] - anchors[best]) > 25:
            continue
        rows[best][col].append(sp)

    out = []
    last_ref = ""
    for row in rows:
        def join(name: str) -> str:
            # 按 8pt 分桶再按 x 排：同一行的中文与逗号 y 差 1.2pt，
            # 精确排序会把逗号甩到句尾（"改善翻新整修,,"）；分桶后按 x 就是正常语序。
            items = sorted(row[name], key=lambda s: (round(s["y"] / 8), s["x"]))
            sep = "" if name == "zh" else " "
            return re.sub(r"\s+", " ", sep.join(s["t"] for s in items)).strip()

        ref = join("ref") or last_ref
        last_ref = ref
        a, b, zh = join("a"), join("b"), join("zh")
        if a and b:
            out.append({"ref": ref, "a": a, "b": b, "zh": zh})
    return out


def clean_term(text: str) -> str:
    text = re.sub(r"\s+", " ", text or "").strip(" .;,")
    return text


def acceptable(term: str) -> bool:
    """能进「口语替换建议」的词对必须短、纯英文、不带括号注释。"""
    if not term or len(term) > 40:
        return False
    if CJK.search(term):
        return False
    if not LATIN_WORD.match(term):
        return False
    words = term.split()
    if not (1 <= len(words) <= 4):
        return False
    # 纯数字 / 单个标点不算词
    return any(ch.isalpha() for ch in term)


def main() -> None:
    pairs = []
    stats = {}
    for src, path in SRC.items():
        doc = pymupdf.open(path)
        book = ""
        n_rows = 0
        for page in doc:
            text = page.get_text()
            m = re.search(r"Cambridge (\d+)", text)
            if m:
                book = f"C{m.group(1)}"
            for row in page_rows(page):
                n_rows += 1
                a = clean_term(row.get("a", ""))
                b = clean_term(row.get("b", ""))
                zh = re.sub(r"\s*,\s*", "，", row.get("zh", ""))
                zh = re.sub(r"\s+", " ", zh).strip("，,; .")
                if not (acceptable(a) and acceptable(b)):
                    continue
                if a.lower() == b.lower():
                    continue
                pairs.append(
                    {
                        "a": a,
                        "b": b,
                        "zh": zh[:40],
                        "src": src,
                        "book": book,
                        "ref": row.get("ref", "") + ("" if not row.get("no") else " " + row["no"]),
                    }
                )
        stats[src] = n_rows

    # 去重：同一对词在剑 10–20 里会重复出现多次，只留第一次（顺带留出处）
    seen = set()
    unique = []
    for p in pairs:
        key = (p["a"].lower(), p["b"].lower())
        rkey = (p["b"].lower(), p["a"].lower())
        if key in seen or rkey in seen:
            continue
        seen.add(key)
        unique.append(p)

    payload = {
        "version": "cambridge-10-20",
        "total": len(unique),
        "pairs": unique,
    }
    OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
    print("原始行数", stats)
    print("词对数", len(unique), "| 文件", OUT.stat().st_size // 1024, "KB")
    for p in unique[:5]:
        print("  ", p["a"], "=", p["b"], "|", p["zh"], "|", p["src"], p["book"], p["ref"])


if __name__ == "__main__":
    main()
