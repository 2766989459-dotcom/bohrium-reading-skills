---
name: weekly-skill
description: Structure-aligned literature summarization and structured notes for scientific PDFs. Builds an ordered chapter skeleton and anchor index from the paper's own sections, scaffolds a unified paper-card with research question, method, data, findings, limitations and terms, then fills per-note entries that carry section, page, bbox and a verbatim source quote, and runs a mechanical validator for field completeness, anchor validity, kind coverage and duplicate hints. Use when a paper must be turned into verifiable, reusable, searchable structured notes rather than a flat summary.
---

# 文献总结与结构化笔记 Skill（阅读10）

把一篇科研论文整理成**对得上、留得住、找得回、用得上**的结构化笔记，而不是压成一段通读摘要。四个硬约束：

- **对得上**：笔记骨架按论文自身的章节与论证顺序整理，不套通用摘要模板；
- **留得住**：研究问题、方法条件、数据、主要发现、局限都被记录，尤其保留让结论成立的前提；
- **找得回**：每条关键笔记指回原文的具体章节/段落/页码/表格，并附原文摘录；
- **用得上**：统一字段（论文卡片 + 笔记条目），可检索、可跨论文比较、可由后续写作直接引用。

本 Skill 采用「确定性脚本建骨架与校验 + 模型填写内容」两层。

---

## 1. 适用与不适用

**适用**：科研论文的章节总结、论文卡片、知识点/术语条目提取、带来源回链的笔记、可跨论文比较的字段化整理。

**不适用**：不产出脱离原文的通读摘要；不把"未报告/无法判断/材料冲突"写成事实；不把术语不一致的条目直接合并；不做文学改写。

---

## 2. 输入与输出（运行时契约）

| 路径 | 含义 |
|-|-|
| `/input/case.json` | `case_id`、`output_contract`、材料（PDF）路径、任务范围 |
| `/input/task.md` | 完成标准、需要抽取的字段或维度 |
| `/app/work` | 中间产物 |
| `/app/output` | 最终交付 |

最终交付：

- `/app/output/result.json`：`case_id` + `output_contract` **全部字段** + `status`、`sources`、`uncertainty`、`changes`；
- `/app/output/notes.json`：结构化笔记（`paper_card` + `notes[]`）；
- `/app/output/notes.md`：可读的笔记（章节骨架 + 条目，含锚点回链）；
- 若任务要求可编辑 Office/slide/diagram，须附真实渲染的 PDF/PNG 预览。

---

## 3. 依赖

- Python 3.8+；解析后端 `pdfplumber → pymupdf → pypdf` 自动回退。
- 扫描页：`pdf-render-tool` + `ocr-tool`。
- 自带脚本：`scripts/parse_pdf.py`、`scripts/notes_workbench.py`。无其他自定义依赖。

---

## 4. 执行步骤

### 第 0 步：读输入

```bash
cat /input/case.json   # case_id、output_contract、pdf、提取字段
cat /input/task.md     # 完成标准
```

### 第 1 步：解析源文

```bash
mkdir -p /app/work
python3 scripts/parse_pdf.py <原文.pdf> --out /app/work/parse.json
```

`verification.scanned_or_image_only_pages` 非空则先渲染+OCR 补齐；OCR 失败页标 `unreadable`。

### 第 2 步：章节骨架 + 锚点索引（对得上）

```bash
python3 scripts/notes_workbench.py sections /app/work/parse.json --out /app/work/sections.json
```

得到：论文自身章节顺序（`sec-1/sec-2/…`）、整页统计、可引用的锚点（`sec-*`、`tab-*`、`eq-*`、`fig-*`、`ref-*`），以及每个正文块的章节归属。

### 第 3 步：论文卡片脚手架（留得住 + 用得上）

```bash
python3 scripts/notes_workbench.py scaffold /app/work/parse.json --out /app/work/scaffold.json
```

得到统一字段模板。模型按此填写 `paper_card`：`research_question`、`hypothesis`、`data`、`method`、`main_findings`、`limitations`、`terms`（术语/缩写表）、`keywords`、`field`。

### 第 4 步：按章节逐条填笔记

产出 `/app/work/notes.json`，格式 `{"paper_id":…, "paper_card":{…}, "notes":[…]}`，每条：

```json
{"note_id": "N01", "kind": "research_question|hypothesis|data|method|finding|limitation|term|concept|conclusion",
 "heading": "短标题", "content": "该要点（沿用原文措辞）",
 "section": "sec-2", "page": 1, "bbox": [x0,y0,x1,y1],
 "source_quote": "原文摘录", "confidence": "high|medium|low",
 "needs_review": false, "related": ["N03"]}
```

填写规则：

- 按 `sections.json` 的章节顺序走，逐节提炼，保留章节承接关系；
- **数值/变量/方法条件照抄**，不得悄然改写或四舍五入；
- 每条必含 `source_quote`（找得回）；`section/page/bbox` 用 `sections.json` 里的锚点；
- 术语与缩写全篇统一；同义条目用 `related` 关联去重，不硬合并；
- 机器无法判定的点设 `needs_review=true`、`confidence=low` 并说明。

### 第 5 步：机械校验并修正

```bash
python3 scripts/notes_workbench.py validate /app/work/notes.json \
  --sections /app/work/sections.json --out /app/work/validate.json
```

逐条处理：`note_fields`（缺字段）、`anchor_validity`（锚点不可解析）、`source_quote`（缺原文）、`kind_coverage`（研究问题/方法/数据/发现/局限缺项）、`duplicate_hints`（同名条目需归并）；`human_review` 清单逐项自查。

### 第 6 步：组装交付

`result.json` 骨架（字段名以 `output_contract` 为准，下面示意）：

```json
{
  "case_id": "<来自 case.json>",
  "<output_contract 每个字段>": "...",
  "status": "success | partial | failed | unjudgeable",
  "sources": ["N01 sec-1 p1", "N07 tab-1 p3"],
  "uncertainty": ["N12 方法条件原文未明示", "第 4 页 OCR 低置信"],
  "changes": ["术语 training→训练 全篇统一", "N03/N05 归并"]
}
```

把 `notes.json`、`notes.md`、以及需要的渲染预览写入 `/app/output/`。

### 第 7 步：自查

1. 骨架是否与论文章节一一对应，而非通用模板；
2. 每类字段（研究问题/数据/方法/发现/局限）是否都有记录；
3. 每条笔记能否按 `section/page/bbox` 回到原文并附摘录；
4. 不确定项是否标注，而非写成事实；预算内先写诚实部分结果再增量完善。

---

## 5. 异常处理

| 情况 | 处置 |
|-|-|
| 扫描件 / 文字层缺失 | 渲染+OCR 后继续；失败页标 `unreadable`，降级 partial |
| 加密 / 权限受限 | 说明并尝试合法可得的文本；无法处理则 `failed` + 原因 |
| 双栏错序 | 依赖 parse 的多栏阅读序，异常页记录到 `changes` |
| 表格/公式为图片 | 保留锚点，标注"图片，未能抽取"，不臆造内容 |
| 超长文 | 按章节分批，先写 `paper_card` 再逐节补 `notes`，尽早落盘 |
| 非中文论文 | 原文照录 `source_quote`，笔记按任务语言撰写 |

---

## 6. 最小调用示例（示意）

> 以下为**示意输入输出，非正式案例结果**。

```bash
python3 scripts/parse_pdf.py /input/material/paper.pdf --out /app/work/parse.json
python3 scripts/notes_workbench.py sections /app/work/parse.json --out /app/work/sections.json
python3 scripts/notes_workbench.py scaffold /app/work/parse.json --out /app/work/scaffold.json
python3 scripts/notes_workbench.py validate /app/work/notes.json --sections /app/work/sections.json --out /app/work/validate.json
```

示意 `notes.json`（节选）：

```json
{"paper_id": "SYN-NOTES",
 "paper_card": {"research_question": "如何确定双栏 PDF 的正确阅读顺序？", "method": "布局感知解析", "data": "合成双栏样例", "main_findings": ["0.94"], "limitations": ["样本规模有限"]},
 "notes": [
   {"note_id": "N01", "kind": "research_question", "heading": "阅读顺序",
    "content": "双栏论文正文常被交错排列，需按列与纵坐标还原顺序。",
    "section": "sec-1", "page": 1, "bbox": [72, 311, 539, 323],
    "source_quote": "Multi-column scientific papers interleave columns…",
    "confidence": "high", "needs_review": false, "related": []}
 ]}
```

示意 `result.json`：

```json
{"case_id": "SYN-NOTES", "status": "success",
 "summary": "已按 3 个章节输出 12 条笔记，含锚点与原文摘录",
 "evidence": ["N01 sec-1 p1", "N07 sec-2 p1"], "uncertainty": []}
```

---

## 7. 自述局限（诚实边界）

- 章节归属由确定性脚本按页面/纵坐标近似，极少数跨页标题需人工确认；
- `validate` 只能查结构与锚点，不能判断"内容是否正确"；数值与论断的正确性由模型对照原文负责，`human_review` 清单不替代人工核验；
- 术语消歧、同义归并给提示（`related`），最终合并由模型/人工决定，脚本不擅自合并。