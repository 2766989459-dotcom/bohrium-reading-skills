# weekly-skill：文献翻译 Skill

围绕「阅读03｜文献翻译」开发的、可被 Agent 调用的科研文献翻译 Skill。它把一份科研 PDF 翻译成**带页码与区块证据的双语对照结果**，并以**术语表锁定**保证全篇译名一致，以**机械核验**保证数字、单位、公式与引文编号不丢。

---

## 1. 完成的功能与位置

| 文件 | 作用 |
|-|-|
| `SKILL.md` | Skill 本体：运行时 I/O、八步流程、保护规则、异常处理、最小示例 |
| `scripts/parse_pdf.py` | 源文结构化解析（多栏顺序/表格/章节/公式/页级证据） |
| `scripts/translation_workbench.py` | 分段/术语抽取/核验三合一工具（`segments`、`terms`、`check` 子命令） |
| `README.md` | 本说明：方法、依赖、限制、自查 |

---

## 2. 方法概述

聚焦三个可验证的翻译难点：

1. **术语稳**——确定性抽取高频术语候选，模型锁定译名后全篇回填；同一术语在标题、摘要、正文、图注、结论只用同一译名。
2. **段落全 + 可核验**——源文先解析成带 `page/bbox` 的稳定分段 `S001…`，逐段翻译，段号与原文一一对应；每段译文可回溯原文位置与译法依据。
3. **关系准**——数字/单位/公式/引文编号设为"保护"规则照抄；`check` 命令机械核对段覆盖、数字、引文编号与术语一致性，并给出指代/否定/因果的待人工确认清单。

---

## 3. 依赖

- Python 3.8+；`pdfplumber → pymupdf → pypdf` 自动回退。
- 扫描页 OCR：`pdf-render-tool` + `ocr-tool`（或环境等价能力）。
- 本地自测安装：

```bash
pip install pdfplumber pypdf     # 可选 pip install pymupdf
```

---

## 4. 调用方式

```bash
# 1) 源文结构化解析
python3 scripts/parse_pdf.py input.pdf --out parse.json

# 2) 生成翻译分段（稳定段号 + 页级证据）
python3 scripts/translation_workbench.py segments parse.json --out segments.json

# 3) 抽取术语候选（供模型锁定译名）
python3 scripts/translation_workbench.py terms segments.json --out glossary.json

# 4) 模型翻译 -> bilingual.json 后，机械核验
python3 scripts/translation_workbench.py check bilingual.json --glossary glossary.json --out check.json
```

完整运行时流程见 `SKILL.md` 第 4 节。

---

## 5. 最小调用示例（示意）

> 以下为**示意输入输出，非正式案例结果**。

示意 `segments.json`（节选）：

```json
{"segments": [
  {"id": "S001", "kind": "sentence", "text": "Reading order correction is crucial.",
   "page": 1, "bbox": [60.0, 120.0, 260.0, 132.0]}
]}
```

示意 `bilingual.json`（节选）：

```json
{"items": [
  {"segment_id": "S001", "source": "Reading order correction is crucial.",
   "target": "阅读顺序修正是关键。", "page": 1, "bbox": [60.0, 120.0, 260.0, 132.0],
   "rationale": "Reading order→阅读顺序（术语表）", "uncertain": false}
]}
```

示意 `check.json`（节选）：

```json
{"pass": true, "entries": 1, "reviewed": 1,
 "checks": [{"name": "alignment_coverage", "pass": true},
            {"name": "number_preservation", "pass": true},
            {"name": "citation_formula_protection", "pass": true},
            {"name": "terminology_consistency", "pass": true}]}
```

---

## 6. 限制与自查清单

**已知限制（诚实声明）**

- 术语抽取为启发式（英文大写短语/缩写、频次≥2），非学科词典，需模型补全锁定。
- `check` 是保守检查：标签词翻译（`Fig.`→`图`）会被列为待确认，需人工确认编号未丢。
- LaTeX 紧密排版下段落边界按句子/区块近似；段号仍与原文一一对应。
- 指代、否定、因果关系由模型判断留痕，脚本不替代语义判断。

**提交前自查**

1. `result.json` 是否含 `case_id` 与 `output_contract` 全部字段；
2. `bilingual.json` 段号是否与 `segments.json` 一一对应、无漏无重；
3. 术语表是否真正执行（全篇一致），而非只写在说明里；
4. 数字/单位/公式/引文编号是否保留；不确定项是否标注；
5. 未编造正式案例答案、测试成绩或运行日志。