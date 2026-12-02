---
name: weekly-skill
description: Extract machine-readable Nanopublications from scientific PDFs. Splits paper claims into atomic subject-predicate-object assertions, binds each to a minimal verbatim evidence quote with section, page and bbox, records provenance (paper, authors, year, DOI, version, source file), then exports TriG with four named graphs per nanopublication (head/assertion/provenance/pubinfo). Use when a paper's key conclusions must become verifiable, traceable, parseable knowledge units.
---

# Nanopublication 抽取 Skill（阅读14）

把论文关键结论拆成**可独立判断真假的原子断言**，每条绑定**最小证据片段与原文位置**，并导出**机器可读**的 Nanopublication。四条硬约束：**拆得细、对得上、追得回、读得懂**。

本 Skill 采用「确定性脚本建脚手架/校验/导出 + 模型拆断言」两层。

---

## 1. 适用与不适用

**适用**：论文关键结论 → 结构化断言；断言与证据/来源绑定；四图 Nanopublication（head/assertion/provenance/pubinfo）导出。

**不适用**：不把整段摘要塞进一个"断言"字段；不把无证据的推断写成有直接证据；不编造 DOI/作者/年份；不输出需要人工清洗的混合文本。

---

## 2. 输入与输出（运行时契约）

| 路径 | 含义 |
|-|-|
| `/input/case.json` | `case_id`、`output_contract`、材料 PDF 路径 |
| `/input/task.md` | 完成标准、目标断言范围 |
| `/app/work` | 中间产物 |
| `/app/output` | 最终交付 |

最终交付：

- `/app/output/result.json`：`case_id` + `output_contract` **全部字段** + `status`、`sources`、`uncertainty`、`changes`；
- `/app/output/nanopubs.json`：结构化断言记录（四组份 + 证据 + 置信度）；
- `/app/output/nanopubs.trig`：TriG 序列化（每条 nanopublication 四个命名图）；
- 若任务要求可编辑 Office，须附真实渲染 PDF/PNG 预览。

---

## 3. 依赖

- Python 3.8+；解析后端 `pdfplumber → pymupdf → pypdf` 自动回退；扫描页用 `pdf-render-tool`+`ocr-tool`。
- 自带脚本：`scripts/parse_pdf.py`、`scripts/nanopub_workbench.py`（`scaffold`/`validate`/`export` 三命令）。

---

## 4. 执行步骤

### 第 0 步：读输入

```bash
cat /input/case.json && cat /input/task.md
```

### 第 1 步：解析源文

```bash
mkdir -p /app/work
python3 scripts/parse_pdf.py <原文.pdf> --out /app/work/parse.json
```

### 第 2 步：脚手架（记录模板 + 关系词表 + 命名空间）

```bash
python3 scripts/nanopub_workbench.py scaffold /app/work/parse.json --out /app/work/nanoscaffold.json
```

获得四组份记录模板、受控关系词表（`reports/usesMethod/usesData/supports/contradicts/isA/causes/hasCondition/hasLimitation/…`）与 TriG 命名空间。

### 第 3 步：拆得细 —— 原子断言

把目标结论拆成若干条，每条一个 `subject / predicate / object`，复合句拆开、条件与范围进 `condition`：

```json
{"subject": "布局解析器", "predicate": "reportsFinding",
 "object": "0.94", "object_type": "xsd:decimal", "condition": "Table 1"}
```

规则：一条断言只回答一个主张；`and/but/which` 连接的两个主张要拆成两条；指标范围写进 `condition`。

### 第 4 步：对得上 —— 证据绑定

为每条断言填 `evidence`：`source_quote` 为**最小充分原文摘录**（不是整段），配 `section/page/bbox` 与 `evidence_kind`（`direct` 直接证据 / `indirect` 间接推论）。

### 第 5 步：追得回 —— 来源与发布信息

填 `provenance`（论文标题、作者、年份、DOI、版本、`source_file`、标识符）与 `pubinfo`（创建者、时间、许可）。DOI/年份确无法获得则留空并在 `result.json.uncertainty` 说明，**不编造**。

### 第 6 步：质量校验

```bash
python3 scripts/nanopub_workbench.py validate /app/work/nanopubs.json \
  --parse /app/work/parse.json --out /app/work/validate.json
```

逐条处理 `assertion_completeness`、`atomicity_hint`、`evidence_binding`、`relation_vocabulary`、`provenance_chain` 与 `human_review` 清单。

### 第 7 步：读得懂 —— 导出

```bash
python3 scripts/nanopub_workbench.py export /app/work/nanopubs.json --out /app/output/nanopubs.trig
```

产出四命名图 TriG，可被 rdflib 等直接解析。

### 第 8 步：组装交付

`result.json` 骨架（字段名以 `output_contract` 为准，下面示意）：

```json
{
  "case_id": "<来自 case.json>",
  "<output_contract 每个字段>": "...",
  "status": "success | partial | failed | unjudgeable",
  "sources": ["np-1 sec-3 p1 bbox[351,414,498,451]"],
  "uncertainty": ["np-4 证据为间接推论", "DOI 无法从原文获得"],
  "changes": ["np-2/np-3 合并条件范围", "relation usesData→usesMethod 订正"]
}
```

---

## 5. 异常处理

| 情况 | 处置 |
|-|-|
| 扫描版无文字层 | 渲染+OCR；失败则标 `unreadable`，降级 partial |
| 原文无法访问/加密 | `failed` + 原因，不补造 |
| 证据跨图表 | 标 `evidence_kind=indirect` + 图表锚点 |
| 断言找不到支撑片段 | 不强行成篇，标 `needs_review=true` 并说明 |
| 关系类型拿不准 | 用最保守 `asserts`，并在 `rationale` 说明 |

---

## 6. 最小调用示例（示意）

> 以下为**示意输入输出，非正式案例结果**。

```bash
python3 scripts/parse_pdf.py /input/material/paper.pdf --out /app/work/parse.json
python3 scripts/nanopub_workbench.py scaffold /app/work/parse.json --out /app/work/nanoscaffold.json
python3 scripts/nanopub_workbench.py validate /app/work/nanopubs.json --parse /app/work/parse.json --out /app/work/validate.json
python3 scripts/nanopub_workbench.py export /app/work/nanopubs.json --out /app/output/nanopubs.trig
```

示意 `nanopubs.json`（节选）：

```json
{"namespace": "urn:nanopub:SYN",
 "nanopublications": [
  {"id": "np-1",
   "assertion": {"subject": "Layout parser", "predicate": "reportsFinding",
                 "object": "0.94", "object_type": "xsd:decimal", "condition": "Table 1"},
   "evidence": {"source_quote": "Layout | 0.94 | 4.9", "section": "sec-3",
                "page": 1, "bbox": [351, 414, 498, 451], "evidence_kind": "direct"},
   "provenance": {"paper_title": "A Realistic Two-Column Study", "authors": ["Alice Zhang"],
                  "year": 2026, "doi": "10.0000/xxx", "version": "v1", "source_file": "paper.pdf"},
   "pubinfo": {"creator": "agent", "created": "2026-12-01T00:00:00Z", "license": "CC-BY-4.0"},
   "confidence": "high", "needs_review": false}
 ]}
```

示意 `result.json`：

```json
{"case_id": "SYN-NANOPUB", "status": "success",
 "assertion_count": 1, "export": "nanopubs.trig", "uncertainty": []}
```

---

## 7. 自述局限（诚实边界）

- 断言拆分与关系类型由模型判断，脚本只做结构校验与原子性**提示**（连词/长度启发式），不替代语义判断；
- 最小证据"充分性"由模型给出 `source_quote` 与 `evidence_kind`，脚本只查其非空与锚点可解析；
- 导出的 IRI 用 `urn:nanopub:<case>` 命名空间占位，生产环境可替换为 trusty 服务的 HTTP IRI；
- DOI/作者/年份以原文为准，脚本不杜撰。