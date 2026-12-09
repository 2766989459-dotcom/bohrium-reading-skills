---
name: weekly-skill
description: Paper-to-academic-presentation (PPTX) conversion. Extracts the paper's main line (question, method, result, conclusion, limitation) into a page-level narrative, builds an editable PPTX with real text boxes and per-slide speaker notes using only the Python standard library, renders a PDF/PNG preview via LibreOffice, and validates narrative coverage, slide-count limits, per-slide evidence mapping and speaker-notes presence. Use when a paper or research material must become an editable, evidence-traceable, re-renderable academic deck.
---

# 论文转学术 PPT Skill

把固定论文/研究材料走通「读材料 → 抽主线 → 定页结构与图表引用 → 生成可编辑 PPT + 讲稿/备注 → 渲染预览 → 校验」，产出**主线与论文贡献一致、每页可回溯、可打开可编辑可复跑**的学术汇报。三可检验点：**主线与论文自身贡献一致而非按段落搬运；每页内容能回溯到论文图/表/章节/数据；成品能在目标模板与软件版本中打开、放映、编辑并被他人按记录复跑**。

本 Skill 采用「确定性脚本建 deck/渲染/校验 + 模型做主线与页结构判断」两层。

---

## 1. 适用与不适用

**适用**：论文、研究材料转学术汇报 PPT（组会、答辩、基金、会议）。

**不适用**：论文精读结论的生成、科研绘图本身的图形设计、学术写作润色。

---

## 2. 输入与输出（运行时契约）

| 路径 | 含义 |
|-|-|
| `/input/case.json` | `case_id`、`output_contract`、论文/材料路径、目标模板/听众/时长/页数 |
| `/input/task.md` | 汇报场景、模板要求、导出参数 |
| `/input/*.pdf|.md|.txt` | 论文正文与图表（PDF 用 pdf-text-tool/ocr-tool 取正文） |
| `/app/work` | 中间产物 |
| `/app/output` | 最终交付 |

最终交付：

- `/app/output/result.json`：`case_id` + `output_contract` **全部字段** + `status`、`sources`、`uncertainty`、`changes`；
- `/app/output/deck.pptx`：**可编辑演示文件**（真实文本框 + 每页演讲备注）；
- `/app/output/deck.pdf`、`deck-*.png`：**真实渲染预览**；
- `/app/output/deck_spec.json` 与 `mapping.json`：页级大纲与**每页→图/表/章节/数据映射**。

---

## 3. 依赖

- **建 PPTX**：仅 Python 标准库（`zipfile`+`xml`），零第三方依赖；生成最小 PresentationML，PowerPoint/LibreOffice 可打开、可编辑、含演讲备注。
- **渲染预览**：`soffice`（LibreOffice，运行时 office-renderer）+ `pdftoppm`。
- 自带 `scripts/ppt_workbench.py`（`scaffold/build/render/validate/map` 五命令）。

---

## 4. 执行步骤

### 第 0 步：读输入与论文

```bash
cat /input/case.json && cat /input/task.md && ls /input
```

读实际 PDF/文本，不依据领域标签臆造；图/表编号、数字、单位照抄原文。

### 第 1 步：脚手架（deck schema）

```bash
python3 scripts/ppt_workbench.py scaffold --out /app/work/deck.schema.json
```

### 第 2 步：抽主线、定页结构（科学判断，模型做）

产出 `/app/work/deck_spec.json`：

- `constraints`：听众/时长/`max_slides`；
- `slides[]`：`section` ∈ title|outline|question|method|result|conclusion|limitation，**一页一主张**，`bullets` 为短支撑要点（不塞长句）；
- `evidence[]`：每页 `type/ref/source` 定位图/表/章节/公式/数据，编号与正文引用对得上；
- `speaker_notes`：过渡/强调/备查证据，**不重复页面文字**。

### 第 3 步：生成可编辑 PPTX

```bash
python3 scripts/ppt_workbench.py build /app/work/deck_spec.json --out /app/output/deck.pptx
```

标准库写最小 OOXML（16:9，真实文本框 + notesSlide 演讲备注），无第三方依赖。

### 第 4 步：渲染预览 + 校验 + 映射

```bash
python3 scripts/ppt_workbench.py render /app/output/deck.pptx --out-prefix /app/output/deck
python3 scripts/ppt_workbench.py validate /app/work/deck_spec.json --out /app/work/validate.json
python3 scripts/ppt_workbench.py map /app/work/deck_spec.json --out /app/output/mapping.json
```

处理 `narrative_coverage / slide_count / evidence_mapping / speaker_notes`；PDF/PNG 预览核查溢出、乱码、缺页。

### 第 5 步：组装交付

`result.json` 骨架（字段名以 `output_contract` 为准，下面示意）：

```json
{
  "case_id": "<来自 case.json>",
  "<output_contract 每个字段>": "...",
  "status": "success | partial | failed | unjudgeable",
  "sources": ["s3 结果页「60%」← paper Fig 3B / p8", "s2 方法页 ← paper Methods 2.1 / p5"],
  "uncertainty": ["Fig 2 为示意图，未作为实验数据上图，仅作背景说明"],
  "changes": ["把段落式正文改写为一页一主张；补充 conclusion 页"]
}
```

---

## 5. 异常处理

| 情况 | 处置 |
|-|-|
| PDF 加密 / 图表无法提取 | 标 `uncertainty`，用 ocr-tool 兜底，不编造 |
| 公式为图片 | 保留图片引用，不转写 |
| 模板占位符不足 | 回退内置 16:9 版式，`changes` 记录 |
| 页数超限 / 文字溢出 | `slide_count` 标出，压缩要点或分页 |
| 字体缺失 / 中文变方框 | `font-discovery` 回退，渲染预览核查 |
| 渲染失败（无 soffice） | 保留 `deck.pptx`，`partial` + 原因 |

---

## 6. 最小调用示例（示意）

> 以下为**示意输入输出，非正式案例结果**。

```bash
python3 scripts/ppt_workbench.py scaffold --out deck.schema.json
python3 scripts/ppt_workbench.py build deck_spec.json --out deck.pptx
python3 scripts/ppt_workbench.py render deck.pptx --out-prefix deck
python3 scripts/ppt_workbench.py validate deck_spec.json --out validate.json
python3 scripts/ppt_workbench.py map deck_spec.json --out mapping.json
```

示意 `deck_spec.json`（节选）：

```json
{"slides": [{"id": "s3", "section": "result", "title": "Inhibition reduces tumor growth by 60%",
             "bullets": ["Proliferation down 60%", "p < 0.01"],
             "evidence": [{"type": "figure", "ref": "Fig 3B", "source": "paper p8"}],
             "speaker_notes": "Emphasize the 60% effect size and significance."}]}
```

示意 `build` 输出：`deck.pptx`（可编辑，含演讲备注）；`render` 输出：`deck.pdf` + `deck-*.png`。

---

## 7. 自述局限（诚实边界）

- 主线抽取、页结构与图表引用判断由模型完成，脚本只做确定性 deck 构建、渲染与结构校验；
- 内置为最简 16:9 版式（标题+要点+证据行+备注）；如需套用给定 master/layout 模板，模型按模板占位符改写版式参数；
- 最小 OOXML 保证可打开可编辑，但不含动画/母版主题的复杂样式；
- 渲染预览依赖 LibreOffice 与运行时字体，缺字用 font-discovery 回退。