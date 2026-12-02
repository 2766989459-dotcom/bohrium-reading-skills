---
name: weekly-skill
description: Evidence-backed literature knowledge graph builder for multi-paper paragraph corpora. Normalizes corpus-manifest.json plus primary/secondary-material.json into papers and JATS paragraphs, scaffolds a node/edge/merge schema with controlled entity and relation vocabularies, then validates node/edge evidence (source_id + paragraph_id + verbatim quote), cross-paper merge governance and value-merge safety, runs built-in queries (by-type, neighbours, cross-paper, by-relation), and exports a readable graph. Use when two or more papers' paragraph text must become a queryable, traceable knowledge graph without inventing page numbers or merging cross-paper results.
---

# 文献知识图谱构建 Skill（阅读15）

把一句句论文段落转成**带证据、可查询、回得去**的知识图谱。四问：**抽得准、连得对、对得齐、查得到回得去**。

**本题材料是两篇论文的段落文本（JSON/JATS），不是 PDF。** 证据位置一律用 `source_id`（哪篇论文）+ `paragraph_id`（组织方 JATS 段落 ID）+ 原文短引；**不得自建 PDF 页码**。

本 Skill 采用「确定性脚本建语料/校验/查询/导出 + 模型抽实体关系」两层。

---

## 1. 适用与不适用

**适用**：从两篇（或更多）论文段落文本抽取实体与关系，绑定证据，跨篇别名归一与合并治理，可查询图谱导出。

**不适用**：不把模型常识补全的概念当实体；不把共现/转述/推测当直接证据；不把两篇论文的条件、样本、数值结果合并成一条结论；不依赖图像像素或未提供的底层数据。

---

## 2. 输入与输出（运行时契约）

| 路径 | 含义 |
|-|-|
| `/input/case.json` | `case_id`、`output_contract`、输入文件清单 |
| `/input/corpus-manifest.json` | 各论文 DOI、作者、来源哈希、许可 |
| `/input/material.json` | 两篇正文段落的汇总索引 |
| `/input/primary-material.json` | 第一篇论文正文段落 |
| `/input/secondary-material.json` | 第二篇论文正文段落 |
| `/input/secondary-publisher.xml` | 原文 XML（核对公式/上下标用） |
| `/app/work` | 中间产物 |
| `/app/output` | 最终交付 |

最终交付：

- `/app/output/result.json`：`case_id` + `output_contract` **全部字段** + `status`、`sources`、`uncertainty`、`changes`；
- `/app/output/graph.json`：节点/边/合并记录（结构化图谱）；
- `/app/output/graph.mmd`（或 GraphML）：可读图谱文件；
- `/app/output/query-results.json`：至少 3 个实际执行查询的结果与证据。

---

## 3. 依赖与铁律

- Python 3.8+，无第三方依赖；输入是文本 JSON，无需 PDF 解析。

**铁律（来自本题输入修订）**

1. 每节点/边证据用 `source_id` + JATS `paragraph_id` + 原文短引；**没有 PDF 页码，不得自建"第 1 页"**；
2. 根 DOI/title/authors 属于**第一篇**论文，不得套到第二篇；
3. 相同通用方法/材料术语 ≠ 同一物理样品/模型实例/数据集/实验条件；**不得把两篇的条件、样本、数值合成一个结论**；
4. 同篇多种文件格式不算跨篇证据；
5. 未报告与源内冲突要明确保留，不臆造。

---

## 4. 执行步骤

### 第 0 步：读输入

```bash
cat /input/case.json && ls /input
```

### 第 1 步：规范语料

```bash
python3 scripts/kg_workbench.py load /input --out /app/work/corpus.json
```

得到：`papers`（各篇 `source_id/doi/title/authors/license`）与 `paragraphs`（`source_id + rid(paragraph_id) + text`）。

### 第 2 步：脚手架（schema + 受控词表 + 查询模板）

```bash
python3 scripts/kg_workbench.py scaffold --out /app/work/kgscaffold.json
```

实体类型 `researcher/material/method/task/metric/conclusion/other`；关系类型 `uses/compares/outperforms/supports/contradicts/related`。

### 第 3 步：抽得准 —— 实体

产出 `/app/work/graph.json` 的 `nodes[]`：`id/label/type` + `mentions[]`（每条 `source_id/paragraph_id/quote/form`）。实体必须真实出现在原文；区分作者自述与他人转述（转述标 `form` 注明）。

### 第 4 步：连得对 —— 关系

`edges[]`：`source/target/relation/condition` + `evidence[]`（`source_id/paragraph_id/quote/strength`）。只建有证据的关系，方向与原文一致；`condition` 写适用条件。

### 第 5 步：对得齐 —— 跨篇合并治理

`merges[]`：`nodes/ same_as / basis / note`。

- 同一对象跨篇 aliases：给出**合并或不得合并**的明确记录与依据；
- `same_as=true` 仅在确为同一物理实例时使用；方式/材料术语相同但实例不同，必须 `same_as=false` 且说明；
- 不给每对同名都写合并。

### 第 6 步：校验

```bash
python3 scripts/kg_workbench.py validate /app/work/graph.json \
  --corpus /app/work/corpus.json --out /app/work/validate.json
```

逐条处理 `node_validity / evidence_binding / edge_validity / cross_paper_merge_decision / no_illegal_value_merge` 与 `human_review` 清单。

### 第 7 步：查得到回得去 —— 至少 3 个真实查询

```bash
python3 scripts/kg_workbench.py query /app/work/graph.json --out /app/output/query-results.json
```

内置查询：按实体类型、节点邻居子图、跨论文关系、按关系类型。把查询结果与支撑证据写进结果。

### 第 8 步：导出与组装

```bash
python3 scripts/kg_workbench.py export /app/work/graph.json --out /app/output/graph.mmd --fmt mmd
```

`result.json` 骨架（字段名以 `output_contract` 为准，下面示意）：

```json
{
  "case_id": "<来自 case.json>",
  "<output_contract 每个字段>": "...",
  "status": "success | partial | failed | unjudgeable",
  "sources": ["P1 p1-s2 \"achieves accuracy 0.94\""],
  "uncertainty": ["P2 作者未报告样本规模", "MethodX 与 Method Y 同名但证据不足无法判定同源"],
  "changes": ["n1/n2 同名不得合并（不同实例）", "关系 reports→reportsFinding 订正"]
}
```

---

## 5. 异常处理

| 情况 | 处置 |
|-|-|
| 输入文件缺失 | `load` 保留现有文件并警告，`failed/partial` 说明缺哪个 |
| 段落文本无法定位 | 该节点/边标缺 `paragraph_id`，`needs_review=true` |
| 同名实体无法判定同源 | 写 `same_as=false` + `basis="证据不足"`，不强行合并 |
| 关系方向/类型拿不准 | 用最保守 `related` 并说明，不虚标 `outperforms` |
| 数值/条件跨篇冲突 | 保留冲突，记入 `uncertainty`，不合并成一个结论 |

---

## 6. 最小调用示例（示意）

> 以下为**示意输入输出，非正式案例结果**。

```bash
python3 scripts/kg_workbench.py load /input --out /app/work/corpus.json
python3 scripts/kg_workbench.py scaffold --out /app/work/kgscaffold.json
python3 scripts/kg_workbench.py validate /app/work/graph.json --corpus /app/work/corpus.json --out /app/work/validate.json
python3 scripts/kg_workbench.py query /app/work/graph.json --out /app/output/query-results.json
python3 scripts/kg_workbench.py export /app/work/graph.json --out /app/output/graph.mmd
```

示意 `graph.json`（节选）：

```json
{"papers": [{"source_id": "P1"}, {"source_id": "P2"}],
 "nodes": [
   {"id": "n1", "label": "Method A", "type": "method",
    "mentions": [{"source_id": "P1", "paragraph_id": "p1-s1",
                  "quote": "We propose Method A", "form": "Method A"}]}
 ],
 "edges": [
   {"id": "e1", "source": "n1", "target": "n3", "relation": "uses",
    "evidence": [{"source_id": "P1", "paragraph_id": "p1-s1",
                  "quote": "Method A for reading order", "strength": "direct"}]}
 ],
 "merges": [{"nodes": ["n1", "n2"], "same_as": false,
              "basis": "同名不同论文、不同实例", "note": "不得合并"}]}
```

示意 `query-results.json`（节选）：

```json
{"results": {"entities_by_type": {"method": {"count": 2, "nodes": ["n1", "n2"]}},
             "cross_paper": {"count": 0, "edges": []}}}
```

---

## 7. 自述局限（诚实边界）

- 实体/关系抽取与方向判断由模型完成，脚本只做结构与证据校验；
- `no_illegal_value_merge` 是启发式（跨篇节点含数字+无 same_as=true），用于提示，不替代对"是否同一实例"的语义判断；
- 语料加载对字段名做了防御性发现，但组织方 schema 若另有字段，以 `load` 实际输出为准，缺字段会在 `corpus.json` 反映；
- 图谱导出为 Mermaid/N-Triples 可读文件，不生成图片渲染。