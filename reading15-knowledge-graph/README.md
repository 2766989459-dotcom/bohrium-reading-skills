# weekly-skill：文献知识图谱构建 Skill

围绕「阅读15｜文献知识图谱构建」开发的、可被 Agent 调用的多论文知识图谱 Skill。它把段落文本转成**带证据、可查询、回得去**的节点与边，并对跨论文的实体对齐与合并做治理，实现「抽得准、连得对、对得齐、查得到回得去」。

**本题材料是文本 JSON（corpus-manifest.json + primary/secondary-material.json），不是 PDF。**

---

## 1. 文件与作用

| 文件 | 作用 |
|-|-|
| `SKILL.md` | Skill 本体：输入输出铁律、八步流程、受控词表、合并治理、查询、最小示例 |
| `scripts/kg_workbench.py` | `load` 语料规范化、`scaffold` schema、`validate` 校验、`query` 查询、`export` 导出 |
| `README.md` | 本说明：方法、依赖、限制、自查 |

---

## 2. 方法概述

1. **抽得准 + 连得对**——受控词表约束实体类型（研究者/材料/方法/任务/指标/结论）与关系类型（使用/比较/优于/支持/矛盾/相关）；每条节点与边强制带 `source_id + JATS paragraph_id + 原文短引`。
2. **对得齐**——`merges[]` 记录跨篇同名实体的「合并或不得合并」依据；`validate` 的 `cross_paper_merge_decision` 找出未决同名对，`no_illegal_value_merge` 拦截把两篇数值/条件合成一个结论的非法合并。
3. **查得到回得去**——`query` 内置四类查询（按实体类型、节点邻居、跨论文关系、按关系类型）并带回证据；`export` 输出可读 Mermaid / N-Triples 图谱文件。

---

## 3. 依赖

- Python 3.8+，无第三方依赖（输入为文本 JSON，无需 PDF/OCR）。
- 本地自测：无需安装额外包。

---

## 4. 调用方式

```bash
# 1) 规范语料（papers + paragraphs）
python3 scripts/kg_workbench.py load /input --out corpus.json

# 2) schema + 受控词表 + 查询模板
python3 scripts/kg_workbench.py scaffold --out kgscaffold.json

# 3) 模型填写 graph.json 后，校验
python3 scripts/kg_workbench.py validate graph.json --corpus corpus.json --out validate.json

# 4) 执行内置查询
python3 scripts/kg_workbench.py query graph.json --out query-results.json

# 5) 导出可读图谱（mmd / nt）
python3 scripts/kg_workbench.py export graph.json --out graph.mmd --fmt mmd
```

完整运行时流程见 `SKILL.md` 第 4 节。

---

## 5. 最小调用示例（示意）

> 以下为**示意输入输出，非正式案例结果**。

示意 `corpus.json`（节选）：

```json
{"papers": [{"source_id": "P1", "title": "Paper One", "doi": "10.0001/aaa"}],
 "paragraphs": [{"source_id": "P1", "rid": "p1-s1", "text": "We propose Method A…"}]}
```

示意 `graph.json`（节选）：

```json
{"nodes": [
  {"id": "n1", "label": "Method A", "type": "method",
   "mentions": [{"source_id": "P1", "paragraph_id": "p1-s1", "quote": "We propose Method A"}]}
 ],
 "edges": [
  {"id": "e1", "source": "n1", "target": "n3", "relation": "uses",
   "evidence": [{"source_id": "P1", "paragraph_id": "p1-s1", "quote": "Method A for reading order"}]}
 ],
 "merges": [{"nodes": ["n1", "n2"], "same_as": false, "basis": "不同论文不同实例"}]}
```

示意 `query-results.json`（节选）：

```json
{"results": {"entities_by_type": {"method": {"count": 2, "nodes": ["n1","n2"]}},
             "cross_paper": {"count": 0, "edges": []}}}
```

---

## 6. 限制与自查清单

**已知限制（诚实声明）**

- 实体/关系抽取与方向判断由模型完成，脚本只做结构与证据校验。
- `no_illegal_value_merge` 为启发式（跨篇节点含数字且无 `same_as=true`），用于提示而非替代语义判断。
- 语料加载对字段名做防御性发现，组织方 schema 若有差异以 `load` 输出为准。
- 只读文本 JSON；不读取图像像素、补充附件或未提供的底层数据。

**提交前自查**

1. `result.json` 是否含 `case_id` 与 `output_contract` 全部字段；
2. 每节点/边是否 `source_id + paragraph_id + 原文短引`，未自建 PDF 页码；
3. 根 DOI/title/authors 仅属第一篇；跨篇同名是否都有合并/不合并记录；
4. 是否至少 3 个实际执行查询并带证据（`query-results.json`）；
5. 未编造正式案例答案、测试成绩或运行日志。