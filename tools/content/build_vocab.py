"""《雅思听力场景词汇》→ 结构化词表（按版面坐标还原，不靠文字顺序）。

为什么必须用坐标：这本册子是双栏，且每个大场景里又纵向切成 2–3 个小节，
纯文本顺序会把「旅游景点」的词塞进「租房」。
版面规律（实测一页）：
  · 两栏：英文 x≈75 / 中文 x≈190；右栏 英文 x≈302 / 中文 x≈465
  · 标题字号 ≥13（大场景 19、小节 14），标题以下、下一个标题以上的词条都归它，
    左右两栏共用这条纵向分区
  · 一个词条 = 同一行（y 差 <3）的英文 span + 右侧最近的中文 span；
    折行英文（water/gas/electricity/ + phone bill）没有同行中文，缓冲到下一次配对
"""
import json
import re
from pathlib import Path

import pymupdf

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "资料" / "听力" / "雅思听力场景词汇.pdf"
OUT = ROOT / "backend" / "data" / "ielts_vocab.json"

CJK = re.compile(r"[\u4e00-\u9fff]")
DROP = re.compile(r"koolearn|新东方|APP|www\.|http", re.I)


def slug(s: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")
    return (s or "item")[:40]


def split_head(text: str) -> tuple[str, str]:
    """`HOUSE-RENTING 租房` → ('HOUSE-RENTING', '租房')"""
    m = re.match(r"^(.*?)([\u4e00-\u9fff].*)$", text)
    if not m:
        return text.strip(), ""
    return m.group(1).strip(" -"), m.group(2).strip()


doc = pymupdf.open(SRC)
scenes: list[dict] = []
scene = None
theme = None
pending = {0: "", 1: ""}

for page in doc:
    spans = []
    for block in page.get_text("dict")["blocks"]:
        if block["type"] != 0:
            continue
        for line in block["lines"]:
            for sp in line["spans"]:
                t = sp["text"].strip()
                if not t or DROP.search(t) or re.fullmatch(r"\d{1,3}", t):
                    continue
                spans.append({"y": round(sp["bbox"][1], 1), "x": round(sp["bbox"][0], 1),
                              "s": round(sp["size"], 1), "t": t})
    spans.sort(key=lambda d: (d["y"], d["x"]))

    # 按 y 聚成行
    rows: list[dict] = []
    for sp in spans:
        if rows and abs(rows[-1]["y"] - sp["y"]) < 3:
            rows[-1]["spans"].append(sp)
        else:
            rows.append({"y": sp["y"], "spans": [sp]})

    for row in rows:
        parts = sorted(row["spans"], key=lambda d: d["x"])
        head = [d for d in parts if d["s"] >= 13]
        if head:
            text = " ".join(d["t"] for d in head)
            # 页眉/页码
            if len(text) <= 3 or "新东方" in text:
                continue
            name_en, name_cn = split_head(text)
            size = max(d["s"] for d in head)
            if size >= 18 or scene is None:
                scene = {"key": slug(name_en or name_cn), "name_en": name_en,
                         "name_cn": name_cn or "通用", "themes": []}
                scenes.append(scene)
                theme = None
            if size < 18 or theme is None:
                theme = {"key": slug(name_en or name_cn), "name_en": name_en,
                         "name_cn": name_cn, "items": []}
                scene["themes"].append(theme)
            pending = {0: "", 1: ""}
            continue

        if theme is None:
            continue

        en_spans = [d for d in parts if not CJK.search(d["t"])]
        zh_spans = [d for d in parts if CJK.search(d["t"])]
        for en in en_spans:
            col = 0 if en["x"] < 260 else 1
            match = next((z for z in zh_spans
                          if (0 if z["x"] < 260 else 1) == col and z["x"] > en["x"]), None)
            text = (pending[col] + " " + en["t"]).strip()
            if match:
                theme["items"].append({"en": re.sub(r"\s+", " ", text), "zh": match["t"]})
                pending[col] = ""
            else:
                pending[col] = text

clean = []
for sc in scenes:
    themes = []
    for th in sc["themes"]:
        seen, items = set(), []
        for it in th["items"]:
            en, zh = it["en"].strip(" /"), it["zh"].strip()
            if not en or not zh or en.lower() in seen:
                continue
            if len(en.split()) > 8 or not re.search(r"[A-Za-z]", en):
                continue
            seen.add(en.lower())
            items.append({"en": en, "zh": zh})
        if len(items) >= 3:
            themes.append({**th, "items": items})
    if themes:
        clean.append({**sc, "themes": themes})

data = {
    "_comment": "雅思听力场景词汇（新东方在线教研）按版面还原生成，脚本 _verify/build_vocab.py，勿手改。",
    "version": "2026q1",
    "scenes": clean,
}
OUT.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")

print("scenes", len(clean), "| themes", sum(len(s["themes"]) for s in clean),
      "| words", sum(len(t["items"]) for s in clean for t in s["themes"]))
for sc in clean:
    print(f"\n[{sc['name_en']} {sc['name_cn']}] {len(sc['themes'])} 小节")
    for th in sc["themes"]:
        print(f"   {th['name_en']} {th['name_cn']}: {len(th['items'])} 条 ->",
              ", ".join(i["en"] for i in th["items"][:4]))
print("\nsize", round(OUT.stat().st_size / 1024), "KB")
