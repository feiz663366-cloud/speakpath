# 教研内容重建

正常运行项目直接使用已入库的 `backend/data/ielts_*.json`，不需要原始 PDF。这里的脚本只在更新教研内容时运行，会覆盖对应 JSON；运行前保存已有改动，生成后审阅 diff 并运行后端测试。

原始资料由有使用权限的维护者自行放到项目 `资料/`，不能上传仓库。缺原文件时不能从派生数据还原版权 PDF。

| 产物 | 输入约定 | 从项目根目录执行 |
|---|---|---|
| `ielts_topics_2026q1.json` | `资料/_extract/口语补充--2._2026年第一季度雅思口语机经库-答案版.txt`（原 PDF 逐页抽取文本，不使用 OCR 或打乱列顺序） | 先 `python tools/content/parse_kaojing2.py` 生成 `parsed_bank.json`，再 `python tools/content/build_bank.py` |
| `ielts_topics_2026q3.json` | 用户提供的 `【题目和解析】2026年09月-12口语抢先题库 20260907.pdf`（PDF 留在本机 Downloads，不提交源文件） | `backend/.venv/Scripts/python.exe tools/content/build_bank_2026q3.py "D:\Downloads\【题目和解析】2026年09月-12口语抢先题库 20260907.pdf"` |
| `ielts_vocab.json` | `资料/听力/雅思听力场景词汇.pdf` | `python tools/content/build_vocab.py` |
| `ielts_synonyms.json` | `资料/听力/剑10-剑20听力同义替换词.pdf` 与 `资料/阅读/剑10-剑20阅读同义替换词.pdf` | `python tools/content/build_synonyms.py` |

Python 使用项目虚拟环境 `backend/.venv/Scripts/python.exe`，后两个脚本另需 `pip install PyMuPDF`。脚本根据自身位置定位项目根目录，不依赖启动目录。文本中间产物所在 `_extract` 目录应先创建。不同版本 PDF 版式可能不兼容，不能只看脚本退出码。

词汇和同义替换脚本按 span 坐标恢复双栏/合并单元格；请保留定位逻辑。生成后执行 `cd backend` → `.venv/Scripts/python.exe -m pytest tests/ -q`，重点检查 landlord→people、deposit→fees 和词对方向。原文件版本不同，产物数量可能变化，须人工审阅差异。

`ielts_topics_supplement.json` 是独立维护的原创练习题，不依赖 PDF，不是 2026Q1 真题，不带伪造范文；勿让季更导入覆盖它。加载优先级为人工基础集、季更机经、原创补充，同 id 优先保留先加载内容。
