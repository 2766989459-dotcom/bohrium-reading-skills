# weekly-skill：Nanopublication 抽取 Skill

围绕「阅读14｜Nanopublication」开发的、可被 Agent 调用的科研断言抽取 Skill。它把论文关键结论拆成**原子断言**，绑定**最小证据片段与原文位置**，记录**来源元数据**，并导出**机器可读的 TriG**（每条 nanopublication 四个命名图），实现「拆得细、对得上、追得回、读得懂」。

---

## 1. 文件与作用

| 文件 | 作用 |
|-|-|
| `SKILL.md` | Skill 本体：运行时 I/O、八步流程、字段与关系词表、异常处理、最小示例 |
| `scripts/parse_pdf.py` | 源文结构化解析（章节/区块/表格/公式/参考文献/页级证据） |
| `scripts/nanopub_workbench.py` | `scaffold` 脚手架、`validate` 校验、`export` TriG 导出 |
| `README.md` | 本说明：方法、依赖、限制、自查 |

---

## 2. 方法概述

聚焦三件事：

1. **拆得细 + 读得懂**——`scaffold` 给出四组份记录模板与受控关系词表；`export` 把每条记录序列化为四命名图 TriG（`head/assertion/provenance/pubinfo`），用 `np`/`prov`/`dcterms`/`oa`/`xsd` 标准词表，下游 RDF 解析器可直接读取。
2. **对得上**——每条断言强制携带 `source_quote`（最小原文摘录）+ `section/page/bbox` + `evidence_kind`（direct/indirect）。
3. **追得回**——`validate` 机械检查：断言主谓宾齐全、原子性提示、证据锚点可解析、关系词表合规、来源链（标题/作者/源文件）完整。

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

# 2) 脚手架（记录模板 + 关系词表）
python3 scripts/nanopub_workbench.py scaffold parse.json --out nanoscaffold.json

# 3) 模型填写 nanopubs.json 后，校验
python3 scripts/nanopub_workbench.py validate nanopubs.json --parse parse.json --out validate.json

# 4) 导出 TriG
python3 scripts/nanopub_workbench.py export nanopubs.json --out nanopubs.trig
```

完整运行时流程见 `SKILL.md` 第 4 节。

---

## 5. 最小调用示例（示意）

> 以下为**示意输入输出，非正式案例结果**。

示意 `nanopubs.json`（节选）：

```json
{"nanopublications": [
  {"id": "np-1",
   "assertion": {"subject": "Layout parser", "predicate": "reportsFinding",
                 "object": "0.94", "object_type": "xsd:decimal", "condition": "Table 1"},
   "evidence": {"source_quote": "Layout | 0.94 | 4.9", "section": "sec-3", "page": 1,
                "bbox": [351, 414, 498, 451], "evidence_kind": "direct"},
   "provenance": {"paper_title": "A Realistic Two-Column Study", "authors": ["Alice Zhang"],
                  "year": 2026, "doi": "10.0000/xxx", "version": "v1", "source_file": "paper.pdf"},
   "confidence": "high", "needs_review": false}
]}
```

示意 `nanopubs.trig`（节选）：

```trig
<urn:nanopub:SYN:np-1#assertion> {
  <urn:nanopub:SYN:np-1:subject:Layout_par> npr:reportsFinding "0.94"^^xsd:decimal .
}
<urn:nanopub:SYN:np-1#provenance> {
  <urn:nanopub:SYN:np-1#assertion> prov:wasDerivedFrom <urn:nanopub:SYN:np-1:source> .
  <urn:nanopub:SYN:np-1:source> dcterms:title "A Realistic Two-Column Study" ;
     dcterms:identifier "10.0000/xxx" ; npr:evidenceLocation "sec-3 p1" .
}
```

---

## 6. 限制与自查清单

**已知限制（诚实声明）**

- 断言拆分与关系类型由模型判断，脚本只做结构校验与原子性提示（连词/长度），不替代语义判断。
- 证据"最小充分性"由模型给出；脚本只查摘录非空与锚点可解析。
- 导出 IRI 用 `urn:nanopub:<case>` 占位，生产环境可替换为 trusty HTTP IRI。
- DOI/作者/年份以原文为准，脚本不杜撰。

**提交前自查**

1. `result.json` 是否含 `case_id` 与 `output_contract` 全部字段；
2. 每条断言是否原子（无 `and/but/which` 混装）；主谓宾齐全；
3. 每条是否绑定最小原文摘录 + `section/page/bbox` + 证据类型；
4. 来源链（标题/作者/年份/DOI/版本/源文件）是否完整、未编造；
5. `nanopubs.trig` 是否能被 rdflib 等解析（已验证）。