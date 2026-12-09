---
name: weekly-skill
description: Academic PPT template and format adaptation. Profiles the supplied PPTX master, layouts, placeholders, theme fonts and colors; fills or edits the actual starting deck while preserving template hashes; fits original or data-bound figures proportionally; audits layout inheritance, slide geometry, font floors, overflow risk and image aspect ratios; and renders PDF/PNG previews with per-slide evidence and speaker-note records. Use when paper content must be placed into a real academic template without broken masters, distorted figures, missing fonts or inconsistent pages.
---

# 学术 PPT 模板与格式适配 Skill

把论文或研究材料套入**真实指定的 PPT 模板**，交付可编辑、可放映、可逐页复核的演示稿。重点是模板继承、版式约束、字体颜色、图表比例和整册一致性，而不是单纯生成一份新 PPT。

本 Skill 使用两个确定性脚本：

- `template_workbench.py`：模板 profile、格式审计、图片等比适配；
- `ppt_workbench.py`：PPTX 文本/备注/图片局部编辑、证据结构校验、渲染和版本 diff。

模型负责读取论文、判断内容与模板槽位的对应关系；脚本负责结构操作与可复核检查。**提供起始 deck 时必须在其上编辑；只有模板而没有起始 deck 时，不能用普通新建骨架冒充已套模板。**

## 1. 适用与不适用

**适用**：论文/研究材料到指定学术模板的整稿适配、占位符填充、字体与配色统一、图表插入、批量版式修复和导出验收。

**不适用**：论文精读、科研绘图算法、统计方法选择、PPT 软件开发。

## 2. 输入与输出（运行时契约）

| 路径 | 含义 |
|-|-|
| `/input/case.json` | `case_id`、`output_contract`、论文/材料、模板 PPTX、起始 deck、页数和导出约束 |
| `/input/task.md` | 模板套用/局部修改指令、目标受众和版式要求 |
| `/input/*.pptx` | 实际模板或起始演示稿 |
| `/input/*.pdf/.md/.txt/.csv/.json` | 论文、图表说明和源数据 |
| `/app/work` | 模板 profile、编辑操作、图片处理、审计和 diff |
| `/app/output` | 最终 PPTX、PDF/PNG 预览、证据映射和 `result.json` |

最终交付至少包括：

- `/app/output/result.json`：`case_id`、`output_contract` 全部原字段，以及 `status`、`sources`、`uncertainty`、`changes`；
- `/app/output/deck.pptx`：可编辑文件，保留指定模板的真实母版、版式和主题；
- `/app/output/deck.pdf`、`deck-*.png`：真实导出预览；
- `/app/output/template_profile.json`、`template_audit.json`：模板结构与适配检查；
- `/app/output/mapping.json`、`manifest.json`、`diff.json`：页级证据、渲染结构与版本差异。

提交包只放 Skill 文本资源；PPTX/PDF/PNG 是运行固定案例时生成的结果，不预放入提交包。

## 3. 依赖

- 两个脚本均只用 Python 标准库；`template_workbench.py` 调用同目录 `ppt_workbench.py` 的包结构辅助函数。
- LibreOffice (`soffice`) 与 `pdftoppm`：真实 PDF/PNG 预览。
- `pdf-text-tool`、`ocr-tool`、`pdf-render-tool`：论文文字、扫描件和原图；`font-discovery`：字体核查与回退。
- 图片插入/适配支持真实 PNG/JPEG；SVG/PDF 先渲染，不能把占位图或伪造曲线当作原图。

## 4. 执行步骤

### 第 0 步：读取真实输入与模板

```bash
cat /input/case.json && cat /input/task.md && ls /input
python3 scripts/template_workbench.py profile /input/template.pptx --out /app/work/template_profile.json
```

读取实际论文和模板，不依据文件名推断内容。确认模板版本、画布尺寸、母版、版式、占位符、主题字体、主题色、页脚/页码规则和导出要求。

### 第 1 步：建立内容与版式映射（模型判断）

写 `/app/work/deck_spec.json` 和 `/app/work/edits.json`：

- 每页有 `section`、单一页主张、短要点、`evidence`（图/表/章节/页码/数据）和独立 `speaker_notes`；
- 按 profile 中的版式与占位符名称指定写入位置，保留主题字体、字号层级和主题色；
- 原图、重绘图、示意图分开记录：原图给出来源，重绘必须有数据列/行，示意图不得作为实验测量；
- 记录长标题、多图并排、表格和公式的版式约束，不靠无限缩小字号解决溢出。

### 第 2 步：在真实起始 deck 上编辑

先记录原稿：

```bash
python3 scripts/ppt_workbench.py inspect /input/starting.pptx --out /app/work/base_manifest.json
```

将 `base_manifest.json` 的 `template_hashes` 填入 `edits.json` 的 `expected_template_hashes`，然后：

```bash
python3 scripts/ppt_workbench.py edit /input/starting.pptx /app/work/edits.json --out /app/output/deck.pptx
```

支持 `replace_text`、`set_notes`、`insert_image`。替换要求原文精确且唯一匹配；编辑后母版、版式、主题哈希和页数必须保持不变。模板哈希不符时停止，避免覆盖错误版本。

若只有模板、没有起始 deck：使用可用 Office 自动化按其实际版式创建 deck，并再次执行 profile/audit；**不要用 `ppt_workbench.py build` 代替模板套用**。只有题面明确不要求模板时，才可使用该最简骨架。

### 第 3 步：图表等比适配

写 `/app/work/fit_rules.json`，为指定图片给出目标容器（英寸）：

```json
{
  "operations": [
    {"slide": 3, "picture": "Fig 3A", "left": 1.0, "top": 1.5, "width": 5.0, "height": 3.0}
  ]
}
```

执行：

```bash
python3 scripts/template_workbench.py fit-images /app/output/deck.pptx /app/work/fit_rules.json --out /app/output/deck_fitted.pptx
```

工具读取原始 PNG/JPEG 像素宽高，在容器内等比缩放并居中，保留源图坐标轴和图例；不拉伸、不改变母版。图片越界或来源关系缺失会失败。

### 第 4 步：整册格式审计与真实渲染

```bash
python3 scripts/template_workbench.py audit /app/output/deck_fitted.pptx --template /input/template.pptx --out /app/output/template_audit.json
python3 scripts/ppt_workbench.py inspect /app/output/deck_fitted.pptx --out /app/output/manifest.json
python3 scripts/ppt_workbench.py render /app/output/deck_fitted.pptx --out-prefix /app/output/deck
```

审计项：

- **硬检查**：模板哈希继承、每页实际 layout 链接、页面边界、图片宽高比；
- **需预览复核**：字号下限、文本溢出风险、占位符覆盖、主题字体/颜色、页脚与跨页一致性。

`pass` 只表示硬检查通过，不等于科学内容或视觉质量合格。逐页查看 PDF/PNG，核对乱码、字体替换、图片裁切、图号、单位和备注错位；不能用“文件能打开”代替渲染验收。

### 第 5 步：版本记录与结构化结果

保留模板版本、原始 deck、编辑操作、适配后 deck、profile、audit、manifest 和预览。对修改前后执行：

```bash
python3 scripts/ppt_workbench.py diff /input/starting.pptx /app/output/deck_fitted.pptx --out /app/output/diff.json
```

`result.json` 字段名以 `output_contract` 为准，至少包含：

```json
{
  "case_id": "<来自 case.json>",
  "<output_contract 每个字段>": "...",
  "status": "success | partial | failed | unjudgeable",
  "sources": ["第3页 Fig 3A ← paper p8；模板 layout2 / body 占位符"],
  "uncertainty": ["模板未提供该页所需的表格版式，已保留原表并标注替代版式"],
  "changes": ["全册统一标题层级；Fig 3A 等比缩放；模板哈希未变；导出 PDF/PNG 已复核"]
}
```

## 5. 异常处理

| 情况 | 处置 |
|-|-|
| 模板缺版式/占位符 | 在 `template_profile` 标出；使用可核验替代版式或 `partial`，不伪造继承关系 |
| 只有模板、没有起始 deck | 用 Office 自动化基于实际版式创建；禁止以普通新建骨架冒充模板 |
| 文本框溢出/标题过长 | 先改写、换行或调整容器；不得压到不可读字号；保留审计与预览证据 |
| 字体缺失或中英文回退 | 用 `font-discovery` 检查，选择可用字体并记录替换；渲染复核 |
| 图片比例失真/越界/源文件失效 | `fit-images` 等比修复；关系缺失则失败并保留源文件 |
| 多页格式不一致 | 按模板规则批量检查标题、页脚、字号、留白和图号，逐页审计 |
| 导出失败或 PDF 未生成 | `partial/failed`，保留 PPTX 和审计记录，不报告虚假成功 |

## 6. 最小调用示例（示意）

> 以下为接口示意，不是正式案例、白板或成绩。

```bash
python3 scripts/template_workbench.py profile template.pptx --out template_profile.json
python3 scripts/ppt_workbench.py inspect starting.pptx --out base_manifest.json
python3 scripts/ppt_workbench.py edit starting.pptx edits.json --out deck.pptx
python3 scripts/template_workbench.py fit-images deck.pptx fit_rules.json --out deck_fitted.pptx
python3 scripts/template_workbench.py audit deck_fitted.pptx --template template.pptx --out template_audit.json
python3 scripts/ppt_workbench.py render deck_fitted.pptx --out-prefix deck
python3 scripts/ppt_workbench.py diff starting.pptx deck_fitted.pptx --out diff.json
```

示意 `fit_rules.json`：

```json
{"operations": [{"slide": 3, "picture": "Fig 3A", "left": 1.0, "top": 1.5, "width": 5.0, "height": 3.0}]}
```

示意审计输出包括：`template_inheritance`、`layout_links`、`geometry_bounds`、`image_aspect_ratio`，以及需渲染复核的字体、溢出和占位符检查。

## 7. 已知限制

- 模板 profile/audit 只分析 OOXML 结构，不能判断论文内容是否正确；科学判断由模型依据真实材料完成。
- 局部编辑覆盖普通文本形状、备注和 PNG/JPEG 图片；SmartArt、嵌入图表、复杂组合对象、增删页和母版改写需专用 Office 工具。
- `fit-images` 只做等比缩放与居中，不自动裁剪或修复原图内部的可读性。
- 模板哈希一致证明指定模板部件未被改写，不等于渲染无问题；最终仍需逐页 PDF/PNG 复核。
- 新建最简骨架不具备指定模板继承关系，不能用于要求真实模板的案例。