# weekly-skill：文献文档解析 Skill

围绕「阅读01｜文献文档解析」开发的、可被 Agent 调用的 PDF 解析 Skill。它把一份科研 PDF 解析成带**页码与区块坐标证据**的结构化结果，供问答、翻译、提取、核验与知识结构化使用；不生产"看起来像全文"的拼接文本。

---

## 1. 完成的功能与位置

| 文件 | 作用 |
|-|-|
| `SKILL.md` | Skill 本体：用途、适用条件、运行时 I/O 路径、完整调用步骤、异常处理与最小示例 |
| `scripts/parse_pdf.py` | 确定性解析器（单文件、零自定义依赖之外的可选库） |
| `README.md` | 本说明：方法、依赖、限制、自查方式 |

---

## 2. 方法概述

采用「确定性脚本 + 模型核验」双层结构：

1. **确定性脚本** `parse_pdf.py` 负责几何与版式相关、可验证的部分：
   - 多栏阅读顺序：按词坐标分栏、按 `(column, top)` 排序，整宽元素（标题/通栏图）单独归位；
   - 页眉/页脚/页码：按上下页边带分离，不混入正文；
   - 章节层级：字号 + 编号/关键词规则；
   - 表格：pdfplumber 多策略 + 横线规则回退，输出 Markdown；
   - 公式/特殊字符：符号密度启发式定位，保留 Unicode 与原文对照；
   - 页级证据：每条 block/table/formula/figure 都带 `page` 与 `bbox`。
2. **模型核验** 负责任务意图相关的部分：按 `task.md` 问答、翻译、结构化，并把每个结论追溯到脚本产出的 `page/bbox` 证据；对脚本的粗判（如粗体、无编号参考文献）做二次修正。

设计原则：脚本能确定的部分不让模型自由发挥，模型能理解的部分不给脚本写死规则；读不出的地方如实标注，不用猜补齐。

---

## 3. 依赖

- Python 3.8+。
- 解析后端（按序回退，缺哪个自动跳过）：`pdfplumber`（首选）→ `pymupdf` → `pypdf`。
- 扫描页：`pdf-render-tool` + `ocr-tool`（或环境中等价能力）。
- 无其他自定义依赖；所有运行资源随本目录携带。

本地安装（用于自测，非提交必需）：

```bash
pip install pdfplumber pypdf
# 可选：pip install pymupdf
```

---

## 4. 调用方式

```bash
# 单文件解析
python3 scripts/parse_pdf.py input.pdf --out parse.json

# 输出到标准输出（不写文件）
python3 scripts/parse_pdf.py input.pdf
```

返回 JSON 顶层 `document`（`sections/blocks/tables/formulas/figures/references`）与 `verification`（`scanned_or_image_only_pages`、`backend`、`warnings`）。完整运行时流程见 `SKILL.md` 第 4 节。

---

## 5. 最小调用示例（示意）

> 以下为**示意输入输出，非正式案例结果**。

输入 `case.json`（示意）：

```json
{"case_id": "SYN-READ", "pdf": "/input/material/article.pdf",
 "output_contract": ["case_id", "status", "parsed_summary", "extracted_tables", "evidence", "uncertainty"]}
```

调用：

```bash
python3 scripts/parse_pdf.py /input/material/article.pdf --out /app/work/parse.json
```

示意 `parse.json` 节选：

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

## 6. 限制与自查清单

**已知限制（诚实声明）**

- pdfplumber/pypdf 后端不携带粗体权重，`bold` 恒为 `False`（不猜）；标题层级以字号+编号/关键词规则为主。
- 栏中嵌入的整宽表格/图，其相对栏内正文的精确位置按近似规则归位。
- 无编号（作者-年份制）参考文献需模型二次分组。
- 图表与公式只做结构定位，不做语义理解。
- `find_tables` 仅启用保守策略（要求存在横线），避免把双栏正文误判成表格。

**提交前自查**

1. `result.json` 是否含 `case_id` 与 `output_contract` 全部字段；
2. 每个关键结论是否可回溯源页/区块；无法判断项是否已显式标注；
3. `status` 是否如实；材料缺失、读不出、冲突是否分开说明；
4. 未编造正式案例答案、测试成绩或运行日志（正式案例与白板由平台提供）。