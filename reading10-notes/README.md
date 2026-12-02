# weekly-skill：文献总结与结构化笔记 Skill

围绕「阅读10｜文献总结与结构化笔记」开发的、可被 Agent 调用的科研论文笔记 Skill。它把一篇论文整理成**对得上、留得住、找得回、用得上**的结构化笔记：章节骨架与原文结构一致，统一字段覆盖研究问题/方法/数据/发现/局限，每条笔记带来源锚点与原文摘录，并通过机械校验保证结构可靠。

---

## 1. 文件与作用

| 文件 | 作用 |
|-|-|
| `SKILL.md` | Skill 本体：运行时 I/O、七步流程、字段约定、异常处理、最小示例 |
| `scripts/parse_pdf.py` | 源文结构化解析（章节/区块/表格/公式/参考文献/页级证据） |
| `scripts/notes_workbench.py` | 笔记工作台：`sections` 章节骨架+锚点、`scaffold` 卡片脚手架、`validate` 校验 |
| `README.md` | 本说明：方法、依赖、限制、自查 |

---

## 2. 方法概述

聚焦三件事：

1. **对得上**——`sections` 命令按论文自身章节顺序产出 `sec-1/sec-2/…` 骨架与锚点索引，并把每个正文块归属到章节，避免套用通用摘要模板。
2. **留得住 + 用得上**——`scaffold` 命令给出统一「论文卡片」字段（研究问题/假设/数据/方法/主要发现/局限/术语/关键词）与「笔记条目」schema，便于单篇整理与跨论文并排比较。
3. **找得回**——每条笔记强制携带 `section/page/bbox` 锚点与 `source_quote` 原文摘录；`validate` 命令机械检查字段完整性、锚点可解析性、来源摘录、字段覆盖与同名去重提示。

---

## 3. 依赖

- Python 3.8+；`pdfplumber → pymupdf → pypdf` 自动回退。
- 扫描页 OCR：`pdf-render-tool` + `ocr-tool`。
- 本地自测安装：

```bash
pip install pdfplumber pypdf     # 可选 pip install pymupdf
```

---

## 4. 调用方式

```bash
# 1) 源文结构化解析
python3 scripts/parse_pdf.py input.pdf --out parse.json

# 2) 章节骨架 + 锚点索引
python3 scripts/notes_workbench.py sections parse.json --out sections.json

# 3) 论文卡片脚手架
python3 scripts/notes_workbench.py scaffold parse.json --out scaffold.json

# 4) 模型填写 notes.json 后，机械校验
python3 scripts/notes_workbench.py validate notes.json --sections sections.json --out validate.json
```

完整运行时流程见 `SKILL.md` 第 4 节。

---

## 5. 最小调用示例（示意）

> 以下为**示意输入输出，非正式案例结果**。

示意 `sections.json`（节选）：

```json
{"meta": {"page_count": 2, "section_count": 3},
 "sections": [{"no": 1, "heading": "Introduction", "page": 1, "anchor": "sec-1"}],
 "anchors": [{"id": "sec-1", "kind": "section", "label": "Introduction", "page": 1}]}
```

示意 `notes.json`（节选）：

```json
{"paper_card": {"research_question": "如何确定双栏 PDF 的正确阅读顺序？", "method": "布局感知解析"},
 "notes": [
   {"note_id": "N01", "kind": "research_question", "heading": "阅读顺序",
    "content": "双栏论文正文常被交错排列，需按列与纵坐标还原顺序。",
    "section": "sec-1", "page": 1, "bbox": [72, 311, 539, 323],
    "source_quote": "Multi-column scientific papers interleave columns…",
    "confidence": "high", "needs_review": false}
 ]}
```

示意 `validate.json`（节选）：

```json
{"pass": true, "entries": 1,
 "checks": [{"name": "note_fields", "pass": true},
            {"name": "anchor_validity", "pass": true},
            {"name": "source_quote", "pass": true},
            {"name": "kind_coverage", "pass": true}]}
```

---

## 6. 限制与自查清单

**已知限制（诚实声明）**

- 章节归属按页面/纵坐标近似，极少数跨页标题需人工确认。
- `validate` 只查结构与锚点，不判断"内容是否正确"；数值与论断的准确性由模型对照原文负责。
- 术语消歧与同义归并只给提示（`related`），最终合并由模型/人工决定。

**提交前自查**

1. `result.json` 是否含 `case_id` 与 `output_contract` 全部字段；
2. `notes.json` 的每条是否都有 `section/page/bbox` 与 `source_quote`；
3. 论文卡片的研究问题/方法/数据/发现/局限是否齐全；
4. 骨架是否与论文章节一致（非通用模板）；不确定项是否标注；
5. 未编造正式案例答案、测试成绩或运行日志。