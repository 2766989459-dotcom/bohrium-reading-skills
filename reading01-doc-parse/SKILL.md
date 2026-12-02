---
name: weekly-skill
description: Deterministic, evidence-mapped parsing of scientific PDFs then assembling /app/output/result.json per the task's output_contract. Handles multi-column reading order, tables, section hierarchy, formula/special-character fidelity and scanned pages, and maps every conclusion back to a page and region. Use when a scientific PDF must be read, parsed, translated, queried or structurally organised with verifiable source locations.
---

# 文献文档解析 Skill（阅读01）

把一份科研 PDF 解析成**可复核的结构化结果**，而不是一段"看起来像全文"的文本。核心是四个要求：**提得全、排得对、拆得清、核得回**。

本 Skill 采用「确定性脚本 + 模型核验」的双层流程：

1. 确定性脚本 `scripts/parse_pdf.py` 先产出带**页码与 bbox（区块坐标）**的结构化草稿；
2. 模型按 `/input/task.md` 的要求，在草稿上完成问答/翻译/知识结构化，并**逐条标注证据**；
3. 结果写回 `/app/output/result.json`，遵守 `output_contract` 的全部字段。

这样既避免了纯模型「凭印象取整、串栏、拼错句子」，也避免了脚本对任务意图的误判。

---

## 1. 适用与不适用

**适用**：科研论文 PDF 的文字提取、多栏阅读顺序还原、复杂表格解析、章节层级识别、公式与特殊字符保真、扫描版 OCR，以及基于这些解析结果的问答、翻译、提取、核验与知识结构化。

**不适用**：不对图表与公式做科学含义理解（只做结构元素识别）；不负责论文精读综述之外的主观写作；不保证加密且无授权文件的读取。

---

## 2. 输入与输出（运行时契约）

运行时固定路径（以下路径不可改写）：

| 路径 | 含义 |
|-|-|
| `/input/case.json` | 案例：`case_id`、`output_contract`（result.json 必须包含的字段列表）、输入材料位置（如 PDF 路径）、任务约束 |
| `/input/task.md` | 任务说明（要回答什么、要提取什么、完成标准） |
| 材料文件 | 按 `case.json` 指向，通常就是原 PDF（**没有预提好的答案层，必须读真实文件**） |
| `/app/work` | 中间产物工作目录 |
| `/app/output` | 最终交付目录 |

最终交付物：

- `/app/output/result.json`：包含 `output_contract` **全部字段** + `case_id`，以及 `status`、`sources`、`uncertainty`、`changes`（变更记录）。
- 若任务要求可编辑 Office/幻灯片/图表副本，须同时给出**真实渲染的 PDF/PNG 预览**供检查。

**关键规则**：`result.json` 的字段名必须与 `/input/case.json` 里 `output_contract` 给定的一致，不要自己改名；没有把握的字段要如实标注，禁止把"未报告 / 无法判断"写成事实。

---

## 3. 依赖与准备

- Python 3.8+。
- 解析后端按优先级尝试，缺哪个自动退化，**不要求全部存在**：
  1. `pdfplumber`（版面文字 + 表格，首选）
  2. `pymupdf`（`fitz`：版面文字 + 图像信息）
  3. `pypdf`（纯文本，无坐标；退化为单栏 + 无表格定位）
- 扫描页 OCR：使用平台工具 `pdf-render-tool`（渲染成图）+ `ocr-tool`（识别）；若工具名不可用，则用环境中任何「PDF 渲染为图像 + OCR」能力替代。
- 本 Skill 只依赖自身携带的 `scripts/parse_pdf.py`，**不依赖作者未说明的个人文件**。

---

## 4. 执行步骤

### 第 0 步：读取并锁定输入

```bash
cat /input/case.json       # case_id、output_contract、材料路径
cat /input/task.md         # 具体任务与完成标准
```

记录三件事：`case_id`、`output_contract` 的字段列表、材料（PDF）的真实路径。**以真实文件为准，不依据文件名或标签猜内容。**

### 第 1 步：运行确定性解析

```bash
mkdir -p /app/work
python3 scripts/parse_pdf.py <原文.pdf> --out /app/work/parse.json
cat /app/work/parse.json
```

`parse.json` 结构（`schema_version: reading-parse/1.0`）：

```text
input         {pdf_path, page_count}
document      {title, abstract, sections[], blocks[], tables[], formulas[], figures[], references[]}
page_meta     [{page, width, height, header, footer, text_length}]
verification  {total_pages, pages_with_text, scanned_or_image_only_pages, backend, warnings}
```

每个 `block` 都带 `page / bbox / role / column / reading_order / source / confidence`；每张表带 `markdown / rows`；参考文献合并了换行。

### 第 2 步：处理扫描页与无文字层页面

读 `verification.scanned_or_image_only_pages`：

- 若为**空** → 文字层完整，继续第 3 步。
- 若**非空** → 对这些页用 `pdf-render-tool` 渲染为 300 dpi 图像，再 `ocr-tool` 识别；把识别结果按页补进 `parse.json`（或单独 `/app/work/ocr.json`），并在 `changes` 里记录「第 N 页来自 OCR」。
- OCR 失败的页，在结果里标注 `unreadable`（页号 + 原因），**不猜测**。

### 第 3 步：按任务完成解析/问答

读 `/input/task.md` 的具体要求，常见类型：

- **全文/段落提取**：按 `blocks` 的 `reading_order` 输出，跳过 `role∈{header,footer}` ；多栏顺序直接取自 `column` 与 `reading_order`。
- **问答/核验**：答案必须带证据位置，如 `(page 3, bbox [x0,top,x1,bottom])` 或 `(第 3 页右栏，第 2 段)`。
- **表格**：优先用 `tables[].markdown`；对行数异常的表格，用 `blocks` 中同页附近的文字核对行列归属。
- **公式/特殊字符**：用 `formulas[]` 定位；希腊字母、上下标优先保留 Unicode 原文并附 LaTeX 形式（标为推断）。
- **章节层级**：用 `sections[]`（含 `level`），编号可从相邻数字块回填。
- **翻译/结构化**：以解析结果为唯一原文依据，保留证据。

### 第 4 步：组装并写出 result.json

```bash
python3 - <<'PY'
import json
# 此处按 case.json 的 output_contract 逐字段填充；示例见第 6 节
PY
```

`result.json` 必备骨架（字段名以 `output_contract` 为准，下面仅示意）：

```json
{
  "case_id": "<来自 case.json>",
  "<output_contract 的每个字段>": "...",
  "status": "success | partial | failed | unjudgeable",
  "sources": ["page 3 bbox [..]", "第 3 页右栏第 2 段", "table 1 page 4"],
  "uncertainty": ["第 6 页扫描件 OCR，置信度中", "公式 (3) 符号按 Unicode 推断"],
  "changes": ["第 2 页由渲染+OCR 补充", "表 2 行合并经人工核对修正"]
}
```

随后把所有最终交付文件写入 `/app/output/`：

```bash
cp result.json /app/output/result.json
# 如需可编辑副本：可编辑文件 + 渲染出的 PDF/PNG 预览一并放入 /app/output/
```

### 第 5 步：自查（提交前必做）

1. `result.json` 是否包含 `case_id` 与 `output_contract` **全部**字段？
2. 每个关键结论是否都能回到页码/区块？找不到依据的结论是否已标注？
3. `status` 是否如实（成功/部分/失败/无法判断）？材料缺失、读不出、冲突是否分开说明？
4. 预算意识：单次运行 64 次模型请求 / 900 秒。中期先写「诚实的部分结果」，再增量改进，**不要为了完整牺牲诚实**。

---

## 5. 异常处理

| 情况 | 处置 |
|-|-|
| 加密 PDF / 无法打开 | 脚本会失败并输出 `{"ok": false, "error": ...}`；在 result 中标注 `failed` + 原因，不要强解 |
| 无文字层（扫描件） | 走第 2 步渲染+OCR；OCR 不可用则标注 `partial` 并写清哪些页缺失 |
| 图片型表格（无文字层） | 标为 `figure/table 无文字层`，给出页码与 bbox，交给 OCR 或标注不可读 |
| 乱码字体 / 特殊字符 | 保留 Unicode 原文抄录 + 标注置信度，禁止按印象修正 |
| 页码错乱 / 双页扫描 | 以 `page_meta` 的实际页码元数据为准，发现异常记入 `changes` |
| 依赖缺失（pdfplumber/fitz/pypdf 都不可用） | 改用平台 `pdf-text-tool` 逐页取文字，手工列 `blocks` 并标注「无坐标，证据退化为页码」 |

---

## 6. 最小调用示例（示意）

> 以下为**示意输入输出，非正式案例结果**，用于说明接口与流程。

输入 `/input/case.json`（示意）：

```json
{"case_id": "SYN-READ", "pdf": "/input/material/article.pdf",
 "output_contract": ["case_id", "status", "parsed_summary", "extracted_tables", "evidence", "uncertainty"]}
```

调用：

```bash
python3 scripts/parse_pdf.py /input/material/article.pdf --out /app/work/parse.json
```

示意输出（`/app/work/parse.json` 节选）：

```json
{
  "document": {
    "sections": [{"level": 1, "heading": "Introduction", "page": 1, "bbox": [60.0, 120.0, 260.0, 132.0]}],
    "tables": [{"page": 3, "bbox": [351.0, 414.8, 498.8, 451.5],
                "markdown": "| Method | Accuracy |\n|---|---|\n| Naive | 0.72 |"}]
  },
  "verification": {"scanned_or_image_only_pages": [], "backend": "pdfplumber"}
}
```

示意 `result.json`：

```json
{
  "case_id": "SYN-READ",
  "status": "success",
  "parsed_summary": "全文 6 节、8 段、1 表，已按双栏顺序还原",
  "extracted_tables": ["table page 3: Method/Accuracy"],
  "evidence": ["page 1 bbox [60,120,260,132]", "table page 3 bbox [351,415,499,452]"],
  "uncertainty": []
}
```

---

## 7. 自述的局限（诚实边界）

- 确定性脚本的「粗体」判定在 pdfplumber/pypdf 后端为**不可得**（不猜）；标题层级以字号与编号规则为准，模型可在此基础上微调。
- 跨栏顺序对「栏中嵌入的整宽表格/图」按近似顺序处理，已在脚本注释与 `warnings` 中说明。
- 参考文献仅对带编号 `[n]` 或位于 References 节后的条目合并；作者-年份制无编号文献需模型二次分组。
- 图表与公式只做结构定位，不做语义理解。