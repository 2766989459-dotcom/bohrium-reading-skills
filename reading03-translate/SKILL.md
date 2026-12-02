---
name: weekly-skill
description: Terminology-locked, evidence-mapped translation of scientific PDFs into bilingual deliverables. Extracts paragraph/sentence segments with page and bbox evidence, builds and enforces a shared glossary, translates segment by segment while protecting numbers, units, formulas and citation markers, then runs a mechanical self-check and writes result.json plus a bilingual document. Use when a scientific paper or a specified section range must be translated with verifiable source locations and consistent terminology.
---

# 文献翻译 Skill（阅读03）

把一份科研 PDF 翻译成**可复核的双语对照结果**，而不是只给大意或改写。四个核心要求：**术语稳、段落全、关系准、可核验**。

本 Skill 采用「确定性脚本 + 模型翻译 + 机械核验」三层：

1. 脚本先做源文解析、分段、术语候选抽取（带页码与区块证据）；
2. 模型在**锁定术语表 + 上下文 + 保护规则**下逐段翻译；
3. 脚本核验段号覆盖、数字/单位、公式与引文编号、术语一致性，产出待人工确认清单。

---

## 1. 适用与不适用

**适用**：科研论文全文或指定段落区间的翻译；双语对照输出；术语表驱动的全篇统一译名；长文跨页/跨栏/跨章接续翻译；译文自检。

**不适用**：不做文学性再创作；不负责改写原文观点；不对扫描件做（无文字层的）凭空翻译；不把"未报告/无法判断"译成事实。

---

## 2. 输入与输出（运行时契约）

固定路径（不可改写）：

| 路径 | 含义 |
|-|-|
| `/input/case.json` | `case_id`、`output_contract`（result.json 必含字段）、材料（PDF）路径、源语言/目标语言、指定范围 |
| `/input/task.md` | 翻译范围、目标语言、完成标准、术语口径 |
| `/app/work` | 中间产物 |
| `/app/output` | 最终交付 |

最终交付：

- `/app/output/result.json`：`case_id` + `output_contract` **全部字段** + `status`、`sources`、`uncertainty`、`changes`；
- `/app/output/bilingual.json`：段落级原文-译文对齐（含 `segment_id / source / target / page / bbox / rationale / uncertain`）；
- `/app/output/glossary.json`：术语表（`term / locked_translation / count / spans`）；
- `/app/output/translation.md`：可读的双语对照表；
- 若任务要求可编辑 Office，须附真实渲染的 PDF/PNG 预览。

---

## 3. 依赖

- Python 3.8+；解析后端 `pdfplumber → pymupdf → pypdf` 自动回退。
- 扫描页：`pdf-render-tool` + `ocr-tool`（或环境等价能力）。
- 自带脚本：`scripts/parse_pdf.py`、`scripts/translation_workbench.py`。无其他自定义依赖。

---

## 4. 执行步骤

### 第 0 步：读输入

```bash
cat /input/case.json   # case_id、output_contract、pdf 路径、源/目标语言、范围
cat /input/task.md     # 翻译范围与完成标准
```

锁定额外约定：目标语言默认**简体中文**（如 task.md 另有指定以 task.md 为准）；翻不出的部分标注，不要擅自增删数字与编号。

### 第 1 步：解析源文

```bash
mkdir -p /app/work
python3 scripts/parse_pdf.py <原文.pdf> --out /app/work/parse.json
```

若 `verification.scanned_or_image_only_pages` 非空，先对空白页渲染+OCR 补齐，再继续；OCR 失败页标注 `unreadable`。

### 第 2 步：分段（原文单元 + 证据）

```bash
python3 scripts/translation_workbench.py segments /app/work/parse.json --out /app/work/segments.json
```

得到带稳定编号 `S001…` 的单元序列，每段带 `page / bbox / section`；表格、公式、参考文献标记为 `protected`。

### 第 3 步：抽取术语候选

```bash
python3 scripts/translation_workbench.py terms /app/work/segments.json --out /app/work/glossary.json
```

### 第 4 步：锁定术语表（关键，必须真的执行）

- 审阅 `glossary.json`，为每个高频术语填 `locked_translation`，并补充任务指定术语（缩写、专名、方法名）。
- **同一术语全篇只用同一译名**：标题、摘要、正文、图注、表头、结论必须一致；发现"一个术语两种译法"要修正。
- 术语表不是口头承诺：翻译时**逐段对照** `glossary.json` 回填，禁止临场换译名。

### 第 5 步：逐段翻译（按 `S001…` 顺序）

产出 `/app/work/bilingual.json`，格式 `{"items":[...]}`，每项：

```json
{"segment_id": "S001", "source": "...", "target": "...",
 "page": 1, "bbox": [..], "rationale": "术语/译法依据或依据原文位置",
 "uncertain": false}
```

翻译规则（关系准）：

- **数字与单位照抄**：`0.94`、`4.9 s`、`mg·kg⁻¹`、`%`、`°C`、`±`、上下标保留；
- **公式本体不动**：LaTeX/Unicode 原样保留，只译其周围说明文字，公式编号 (1)(2) 不丢；
- **引文与图表编号**：`[12]`、`(3)`、`Fig. 3`、`Table 2`、`Eq. (1)` 的**编号必须保留**，标签词统一译法（Fig.→图、Table→表、Eq.→式）；
- **专名/作者/DOI/arXiv** 不译，原样保留；
- **否定、限定、指代、因果/让步**逐项显式处理：`only / unless / at least / up to`、`it / this / which` 的指代对象；拿不准标注 `uncertain=true` 并在 `rationale` 写明依据。
- 跨页/跨栏段落接续：以 `segments.json` 的 `page/bbox/order` 为准，不漏、不重、不错位。

### 第 6 步：机械核验并修正

```bash
python3 scripts/translation_workbench.py check /app/work/bilingual.json \
  --glossary /app/work/glossary.json --out /app/work/check.json
```

- `alignment_coverage` 缺失、`number_preservation`/`citation_formula_protection`/`terminology_consistency` 标记项 → 逐条核对修正；
- `human_review` 清单（否定/指代/因果/单位/专名）逐条自查。

### 第 7 步：组装交付

`result.json` 必备骨架（字段名以 `output_contract` 为准，下面示意）：

```json
{
  "case_id": "<来自 case.json>",
  "<output_contract 每个字段>": "...",
  "status": "success | partial | failed | unjudgeable",
  "sources": ["S001 page 1 bbox [..]", "table page 3 bbox [..]"],
  "uncertainty": ["S017 否定关系依据不足", "第 4 页 OCR 低置信"],
  "changes": ["Fig.→图 统一", "术语 parsing→解析 全篇回填"]
}
```

随后把 `bilingual.json`、`glossary.json`、`translation.md` 与需要的渲染预览写入 `/app/output/`。

### 第 8 步：自查

1. 段号是否从 `segments.json` 一一对应、无漏无重；
2. 每个译文段是否能指回 `page/bbox`；不确定项是否已标注；
3. 术语表是否真正执行（不是只写在说明里）；
4. `status` 是否如实；预算（64 请求 / 900 秒 / 16384 tokens）内先写诚实的部分结果再增量改进。

---

## 5. 异常处理

| 情况 | 处置 |
|-|-|
| 文字层缺失 / 扫描件 | 渲染+OCR 后翻译；OCR 失败标注 `unreadable` 并降级为 partial |
| 公式/表格为图片 | 标 `protected` + 页码/bbox，不臆造内容 |
| 参考文献无法解析 | 原样保留并标注，不强行翻译作者名与刊名 |
| 原文残缺 / 语言混杂 | 逐段说明，缺失部分留空并标注，不补造 |
| 同一个术语多译法 | 以术语表为准回填，一致性冲突记入 `changes` |

---

## 6. 最小调用示例（示意）

> 以下为**示意输入输出，非正式案例结果**。

解析与分段：

```bash
python3 scripts/parse_pdf.py /input/material/article.pdf --out /app/work/parse.json
python3 scripts/translation_workbench.py segments /app/work/parse.json --out /app/work/segments.json
python3 scripts/translation_workbench.py terms /app/work/segments.json --out /app/work/glossary.json
```

示意 `bilingual.json`（节选）：

```json
{"items": [
  {"segment_id": "S001", "source": "Reading order correction is crucial.", "target": "阅读顺序修正是关键。", "page": 1, "bbox": [60.0, 120.0, 260.0, 132.0], "rationale": "Reading order→阅读顺序（术语表）", "uncertain": false}
]}
```

示意 `result.json`：

```json
{
  "case_id": "SYN-TRANS",
  "status": "success",
  "translation_summary": "全文 20 段、1 表、1 公式已双语对照完成",
  "evidence": ["S001 page 1 bbox [60,120,260,132]", "table S018 page 3"],
  "uncertainty": []
}
```

---

## 7. 自述局限（诚实边界）

- 术语抽取是启发式（英文大写短语/缩写、频次 ≥2），非学科词典；最终术语表以模型补全+锁定为准。
- `check` 是保守机械检查：`Fig.`→`图` 这类标签词翻译会被列为"待确认"，需人工确认编号未丢。
- 段落边界在 LaTeX 紧密排版下按句子/区块近似，段号依旧与原文一一对应，但"段落"粒度以 `segments.json` 为准。
- 指代消解、否定与因果关系由模型判断并留痕，脚本不替代。