---
name: weekly-skill
description: Generate or locally edit evidence-traceable academic PPTX decks from actual papers and organizer templates. Builds one-claim-per-slide narratives with claim-to-source locators, verified numbers/units, original/data-bound/schematic visual distinctions, independent speaker notes and uncertainties; preserves supplied masters/layouts/themes while supporting exact slot edits and explicit duplicate/delete/reorder operations; runs a one-command Harbor case pipeline with real LibreOffice PDF/PNG rendering, geometry/title/notes checks, per-page review records, diffs, hashes and complete output_contract/result.json generation. Use for editable academic presentation creation, figure insertion, revision and template-constrained export.
---

# 学术 PPT 生成与编辑

目标是把真实论文/研究材料组织成**可讲、可编辑、可复核、可导出**的演示稿。模型负责科学阅读、内容取舍和视觉复核；`scripts/ppt_workbench.py` 负责确定性的 OOXML 编辑、证据结构、模板保护、真实渲染、版本记录和结果收尾。不得从文件名或领域标签补造论文内容。

## 1. 运行时契约与完成标准

读取 `/input/case.json`、`/input/task.md` 及实际材料；中间文件放 `/app/work`，最终文件放 `/app/output`。正式提交资源只有文本，PPTX/PDF/PNG 均在案例运行时生成。

成功交付必须同时满足：

- `deck.pptx` 可编辑，页数/页序/受众/时长符合指令，含独立演讲备注和真实图片；
- `mapping.json` 逐页记录 claims、evidence、visuals、speaker_notes、uncertainty；
- `deck.pdf` 和每页 `deck-N.png` 是本次 PPTX 的真实渲染，页数一致；
- `manifest.json`、`diff.json`、`validation.json`、`layout.json`、`render.json`、`run_report.json` 完整；
- Agent 实际逐页查看 PNG 后提供 `review.json`；几何检查通过不等于视觉合格；
- `result.json` 含正确 `case_id`、原始 `output_contract` 及**其中声明的每个顶层字段**，并有真实 `status/sources/uncertainty/changes/artifacts`。

只有证据、结构、渲染、逐页视觉复核和合同字段全部通过时才为 `success`。已有部分文件但存在缺图、未核实来源、缺字段、渲染/版面问题时为 `partial`；无法生成演示稿时为 `failed`。失败也保留 `result.json`，不得把旧 PDF/PNG 当成本次结果。

## 2. 依赖与路径

```bash
WB=/skills/weekly-skill/scripts/ppt_workbench.py
python3 "$WB" --help
```

- PPTX 读取/生成/局部编辑：Python 3 标准库，无第三方 Python 包。
- 成功渲染：`soffice`（LibreOffice）、`pdfinfo`、`pdftoppm`；可用时用 `pdftotext` 检查标题是否真实出现在 PDF 中、`pdffonts` 记录字体。
- 论文正文用运行时 PDF 文本工具，扫描件用 OCR，原图用 PDF 页面渲染后裁剪。图片插入只接受真实 PNG/JPEG；PDF/SVG 先渲染。不得使用占位图或臆造曲线。

## 3. 从实际材料写 deck_spec.json

先用工具读论文，不把 scaffold 的尖括号示例当作内容：

```bash
python3 "$WB" scaffold --out /app/work/deck.schema.json
```

复制结构形成 `/app/work/deck_spec.json`。每页填写：

- `id/section/title/bullets`：section 覆盖 `question/method/result/conclusion`，必要时加 `limitation`；每页一个主张，最多 5 条短要点，不搬整段；
- `claims[]`：需要支持的标题/要点及 `evidence_ids`；定量主张标 `quantitative`。省略 claims 时标题和要点自动绑定本页全部证据，但复杂结果页应显式绑定；
- `evidence[]`：`id/type/ref/source/locator/verification/supports`，可附短原文 `quote`。`source` 是实际文件，`locator` 是 PDF 页码/panel/表行/章节段落；只有逐项对照原文后才标 `verified`，否则 `unverified` 或 `missing`；
- `visuals[]`：`original` 必须指向真实论文裁剪图；`redraw` 必须有 `data_source + data_mapping`；`schematic` 必须在 caption 明示示意属性。保留图号、图注、单位；新建网格每页最多两个视觉元素；
- `speaker_notes`：至少 20 字符，写承接、强调、限制和备查 locator，不重复页面文字；
- 页级和 deck 级 `uncertainty`：分别记录材料缺失、OCR/位图不可读、推断和未解决冲突；不要用确定性措辞掩盖；
- 第二轮起填 `changes[]`（version/slide/reason/before/after），保留每版 spec/PPTX/manifest/PNG。

数字、符号、单位、置信区间、图表面板及引用编号逐字核对；不得“按印象取整”。只有原图而无法取数时用原图并写限制，不反推数据。

## 4. 一条命令完成案例流水线

### 4.1 新建模式（无任何起始 deck/模板）

```bash
python3 "$WB" case \
  --case /input/case.json --task /input/task.md \
  --spec /app/work/deck_spec.json \
  --values /app/work/output_values.json \
  --work /app/work --out /app/output
```

`build` 自动创建独立标题/正文/图注/来源页脚，按 PNG/JPEG 实际像素保持纵横比插入图片并写备注。`output_values.json` 只填自动路径无法表达的合同字段，例如：

```json
{"summary": "依据实际交付填写简短摘要；未知内容不要编造"}
```

### 4.2 编辑模式（提供 starting deck 或模板时必须使用）

不得新建文件冒充模板。先查看实际槽位和版本：

```bash
python3 "$WB" inspect /input/starting.pptx --out /app/work/base_manifest.json
```

写 `/app/work/edits.json`，复制 inspect 的 `sha256` 为 `expected_sha256`、`template_hashes` 为 `expected_template_hashes`。操作按顺序执行，页码随结构操作即时更新：

```json
{
  "expected_sha256": "<base_manifest 的实际 sha256>",
  "expected_template_hashes": {"<从 base_manifest 逐项复制>": "<sha256>"},
  "expected_slide_count": 6,
  "operations": [
    {"op": "duplicate_slide", "slide": 2, "position": 3},
    {"op": "set_text", "slide": 3, "shape": "Title 1", "text": "<新的页级主张>"},
    {"op": "replace_text", "slide": 3, "shape": "Body 1", "old": "<唯一原文>", "new": "<短要点>"},
    {"op": "set_notes", "slide": 3, "text": "<独立讲稿与备查来源>"},
    {"op": "insert_image", "slide": 3, "path": "/app/work/fig3a.png", "source": "paper.pdf p8 Fig 3A", "left": 6.0, "top": 1.5, "width": 6.0, "height": 3.4},
    {"op": "move_slide", "slide": 3, "position": 2},
    {"op": "delete_slide", "slide": 6}
  ]
}
```

- `replace_text` 要求原文匹配且唯一；`set_text` 要求 shape 名称/ID 唯一。
- `duplicate_slide` 保留该页布局、形状和媒体关系，但不共享旧备注；必须给新页 `set_notes`。
- `delete_slide` 只移除页面引用，不传递删除共享媒体，避免破坏其他页；`move_slide` 只改页序。
- 所有结构变化必须显式写出。母版、版式、主题哈希前后必须一致；`expected_sha256` 防止覆盖他人新版本。

运行同一流水线，并指定实际 base 和 edits：

```bash
python3 "$WB" case \
  --case /input/case.json --task /input/task.md \
  --spec /app/work/deck_spec.json --base /input/starting.pptx \
  --edits /app/work/edits.json --values /app/work/output_values.json \
  --work /app/work --out /app/output
```

最终 spec 必须描述**编辑后的实际 deck**：标题、备注、页数和视觉数量会与 PPTX 对照，漂移会报错。若 case/spec 已指定唯一起始 PPTX，pipeline 可自动选择，但显式 `--base` 更稳妥。

## 5. 逐页看图、修正并完成成功状态

首次 `case` 已生成真实 PDF/PNG 和 partial `result.json`。Agent 必须打开每张 `/app/output/deck-N.png`，检查：

1. 文本溢出/异常缩小/乱码/字体替换；
2. 图片拉伸、裁切、遮挡及分辨率；
3. 标题与要点可读性、图号/图注/单位/来源标签；
4. 模板字体、配色、页脚和页面边界。

发现问题就改 spec/edits 并重跑。每页实际检查完后写 `/app/work/review.json`；`png_sha256` 必须对应当前最终 PNG，可用 `sha256sum /app/output/deck-*.png` 获取：

```json
{"slides": [{
  "slide": 1, "inspected": true,
  "png": "/app/output/deck-1.png", "png_sha256": "<当前文件实际 sha256>",
  "pass": true, "issues": [],
  "checks": {"text_overflow": true, "figure_cropping": true,
             "font_glyphs": true, "legibility": true, "source_labels": true}
}]}
```

所有页均须记录。未通过时 `pass:false` 并写具体 issues；不要为了成功而全填 true。最后在同一命令追加 `--review /app/work/review.json` 重跑。图片变化后必须重新看图并更新 hash。

## 6. result.json 的确定性收尾

`case` 在耗时操作前先写 partial 结果，之后原子更新。常用合同字段自动映射：`editable_pptx/deck`、`evidence_mapping`、`rendered_pdf`、`preview_pngs`、`sources`、`uncertainty`、`changes`、`manifest/diff/layout/validation/run_log`。案例特有字段由 `--values` 提供；缺值列入 `missing_output_fields` 并保持 partial。

```json
{
  "case_id": "<实际 case_id>",
  "status": "success|partial|failed",
  "output_contract": "<原样保留>",
  "<合同声明的每个字段>": "<实际路径、列表或值>",
  "sources": [{"path": "<实际输入>", "bytes": 0, "sha256": "<实际 hash>"}],
  "uncertainty": ["<实际限制，包括未复核/缺失项>"],
  "changes": ["<实际操作记录>"],
  "artifacts": {"deck": "/app/output/deck.pptx"},
  "missing_output_fields": []
}
```

## 7. 异常处理

| 情况 | 必须处置 |
|-|-|
| PDF 加密、OCR 不可读、缺图、位图无法取数 | 尽量渲染/OCR；不能确认则 `unverified/missing + uncertainty`，标 partial |
| 重绘缺数据列/映射 | 不生成伪数据；改原图或 partial |
| 起始文件 hash/模板 hash 不符 | 停止并重新 inspect，不覆盖新版本 |
| 槽位不足、shape 不唯一、图片越界 | 定位具体页/shape，调整显式操作；不静默重建 |
| 页数需调整 | 用显式 duplicate/delete/move，并在最终 spec、diff 中一致记录 |
| 字体缺失、文字溢出、图被裁 | 改字号/几何/字体后重渲染和重新看图；保留问题记录 |
| LibreOffice/pdfinfo/pdftoppm 缺失或失败 | 保留可编辑 PPTX 和 partial 结果；无真实 PDF/PNG 不得 success |
| SmartArt、嵌入图表、复杂组合/动画无法安全编辑 | 不声称已改；保留原对象并写 partial/uncertainty，或使用真实 Office 自动化后复核 |

## 8. 最小示例与回归测试

以上均为接口示意，不是正式案例答案、白板、对照结果或成绩。提交内的合成回归只生成运行时临时文件：

```bash
python3 /skills/weekly-skill/tests/test_workbench.py
```

覆盖新建 PPTX、真实图片比例、证据/备注校验、模板结构编辑与 hash 防冲突、失败/未核实时的完整 partial/failed result，以及工具可用时的真实 PDF/PNG 和 review gate。科学内容和正式案例仍由平台实际输入决定。
