---
name: weekly-skill
description: 学术 PPT 生成与编辑。将真实论文组织为唯一句式页主张及来源证据，区分原图/数据重绘/示意图；在原 PPTX 上保留母版、版式、主题并编辑文本、图片替代描述、OOXML 阅读顺序代理和独立演讲备注；执行标题、图片 alt、阅读顺序与 WCAG 纯色对比度审计，生成真实 LibreOffice PDF/PNG、逐页 diff、完整 output_contract/result.json。适用于可编辑、可核验、可复跑的学术演示创建与模板约束修订。
---

# 学术 PPT 生成与编辑 Skill

目标是把论文或研究材料转成**可讲、可核验、可编辑、可导出**的演示稿。模型负责科学阅读、页级断言、证据核对和逐页视觉复核；`scripts/ppt_workbench.py` 负责确定性的 OOXML 操作、结构检查、可访问性代理审计、真实渲染与结果收尾。不得从文件名或领域标签补造论文内容。

**若提供起始 deck 或模板，必须在原文件包上编辑，不得用新建文件替代模板。** 本版保留 v2 的局部编辑与证据工作流，只增加低风险的断言、可访问性、渲染和结果契约能力；不再把所有正常任务强制成 `partial`。

## 1. 输入、输出与状态

读取 `/input/case.json`、`/input/task.md` 和实际材料；中间文件放 `/app/work`，最终文件放 `/app/output`。提交资源只有文本，PPTX/PDF/PNG 均在运行时生成。

| 路径 | 含义 |
|-|-|
| `/input/case.json` | `case_id`、原始 `output_contract`、材料、起始 deck 与约束 |
| `/input/task.md` | 实际生成/编辑指令 |
| `/app/work/deck_spec.json` | 页级断言、证据、视觉、备注与变更 |
| `/app/work/edits.json` | 对起始包或新建骨架的显式局部操作 |
| `/app/output` | 最终 deck、真实预览、映射、审计、diff 和结果 |

最终交付：

- `deck.pptx`：真实文本框、实际 PNG/JPEG、独立备注；编辑模式保留 master/layout/theme；
- `deck.pdf`、每页 `deck-N.png`：本次 PPTX 的真实 LibreOffice/Poppler 渲染，页数一致；
- `mapping.json`：页级 claims/evidence/visuals/speaker_notes/uncertainty；
- `manifest.json`、`diff.json`：页序、标题、形状、图片 alt、layout/master、备注、模板哈希与版本差异；
- `validation.json`、`accessibility.json`、`render.json`、`run_report.json`；
- `result.json`：正确 `case_id`、原样 `output_contract`、**合同声明的每个顶层字段**，以及 `status/sources/uncertainty/changes/artifacts/missing_output_fields`。

状态规则：

- `success`：PPTX 和真实 PDF/PNG 完整，结构性验证无错误，且合同字段均有实际值；普通提示和视觉复核提醒**不会**自动降级。
- `partial`：已有 deck 或部分产物，但缺真实渲染、关键证据/标题/备注、指定严格可访问性检查或合同值。
- `failed`：无法生成 deck；仍写完整字段 shell 和错误，不伪造路径或预览。
- 默认可访问性发现是明确警告；任务要求必须全部通过时使用 `--strict-accessibility`。无论何种状态，都应实际逐页查看 PNG；脚本不把几何/文本检查冒充视觉复核。

## 2. 依赖

```bash
WB=/skills/weekly-skill/scripts/ppt_workbench.py
python3 "$WB" --help
```

- PPTX 读取/生成/局部编辑：Python 3 标准库，无第三方 Python 包。
- 真实渲染：`soffice`/LibreOffice、`pdfinfo`、`pdftoppm`；可用时以 `pdftotext` 记录 PDF 文本。
- 论文正文、OCR、原图裁剪分别使用运行时 PDF 文本/OCR/渲染工具。图片插入只接受真实 PNG/JPEG；PDF/SVG 先渲染，不得用占位图或臆造曲线。

## 3. 从实际材料写 deck_spec.json

```bash
python3 "$WB" scaffold --out /app/work/deck.schema.json
```

将 scaffold 复制为 `deck_spec.json`，不要把尖括号示例当内容。每页填写：

- `id/section/title/bullets`：覆盖 `question/method/result/conclusion`，必要时加 `limitation`；内容页标题是**唯一、句式、单一断言**，不是 “Methods” 之类主题标签；要点短且只支持该断言；
- `claims[]`：可选的精确断言绑定，`evidence_ids` 必须来自同页；省略时 `map` 将标题绑定到本页全部证据，不强迫每页增加重复结构；
- `evidence[]`：至少有 `type/ref/source`，建议加 `id/locator/quote`。定位实际图、表、页码、章节、公式或数据；数字、单位、图号逐字核对；
- `visuals[]`：`original` 用真实原图，`redraw` 必须有 `data_source`，`schematic` 明确不是实测；`alt_text` 描述图中对象、比较或趋势，不只写文件名/引用；
- `speaker_notes`：写过渡、强调、限制和备查 locator，不重复可见文字；
- `uncertainty`：记录 OCR/位图不可读、材料缺失和推断；第二轮起记录 `changes[]`。

句式标题检查是语言启发式 **warning**，不是科学正确性检查；缺证据、显式 claim 错绑、空/重复标题、缺备注是无效结构。设计依据及其边界见 `REFERENCES.md`。

## 4. 编辑起始 deck：保留真实模板

先检查实际槽位、备注、图片、layout/master 与版本：

```bash
python3 "$WB" inspect /input/starting.pptx --out /app/work/base_manifest.json
```

写 `/app/work/edits.json`，复制 inspect 的 `sha256` 和 `template_hashes` 防覆盖新版本：

```json
{
  "expected_sha256": "<base_manifest 的实际 sha256>",
  "expected_template_hashes": {"<逐项复制>": "<sha256>"},
  "operations": [
    {"op": "set_text", "slide": 3, "shape": "Title", "text": "Treatment reduces the primary readout"},
    {"op": "replace_text", "slide": 3, "shape": "Body", "old": "<唯一原文>", "new": "<新要点>"},
    {"op": "set_notes", "slide": 3, "text": "先解释比较方向；被问数值时回到 paper p8 Fig 3B。"},
    {"op": "insert_image", "slide": 3, "path": "/app/work/fig3b.png", "source": "paper p8 Fig 3B", "alt": "Fig 3B 中处理组曲线低于对照组，误差棒与单位保持原图。", "left": 6.0, "top": 1.5, "width": 5.5, "height": 3.1},
    {"op": "set_alt_text", "slide": 4, "shape": "Picture 2", "alt": "<既有图片的实际视觉描述>"},
    {"op": "set_reading_order", "slide": 3, "order": ["Title", "Body", "fig3b.png", "Evidence"]}
  ]
}
```

执行：

```bash
python3 "$WB" edit /input/starting.pptx /app/work/edits.json --out /app/output/deck.pptx
python3 "$WB" diff /input/starting.pptx /app/output/deck.pptx --out /app/output/diff.json
```

- `replace_text` 要求原文精确且唯一；`set_text` 要求 shape 名称/ID 唯一。
- `insert_image` 检查真实 PNG/JPEG 和英寸几何；`alt` 写入 `p:cNvPr@descr`，`source` 保留在图片 title/变更记录。旧操作没有 `alt` 时仍以 `source` 兼容填充，审计要求另行改善描述。
- `set_alt_text` 修改既有图片；`set_reading_order` 必须按名称/ID 选中该页全部直接内容对象各一次。shape-tree 顺序也可能影响叠放层次，重排后必须重新渲染检查遮挡。
- 局部编辑固定页数；master/layout/theme 哈希前后必须一致。哈希不变不证明排版质量，仍需渲染复核。
- 表格、SmartArt、嵌入图表、复杂组合对象、增删页或改母版超出安全局部编辑范围时，不静默重建；使用可核验 Office 自动化或明确限制。

## 5. 新建骨架与图片编辑

仅在无起始 deck 时：

```bash
python3 "$WB" build /app/work/deck_spec.json --out /app/work/deck_base.pptx
python3 "$WB" edit /app/work/deck_base.pptx /app/work/edits.json --out /app/output/deck.pptx
```

`build` 创建最简 16:9 可编辑骨架、独立 Title/Body/Evidence 形状和备注。真实图表仍通过 `edit/insert_image` 插入；有 `starting_deck` 时 `build` 拒绝执行，防止绕过模板。

## 6. 确定性审计与真实渲染

```bash
python3 "$WB" validate /app/work/deck_spec.json --out /app/output/validation.json
python3 "$WB" map /app/work/deck_spec.json --out /app/output/mapping.json
python3 "$WB" inspect /app/output/deck.pptx --out /app/output/manifest.json
python3 "$WB" audit /app/output/deck.pptx --out /app/output/accessibility.json
python3 "$WB" render /app/output/deck.pptx --out-prefix /app/output/deck --out /app/output/render.json
```

`audit` 检查：

1. 实际 PPTX 的空/重复标题；
2. 图片 `descr` 替代描述；
3. 直接 `p:spTree` 内容顺序代理及标题位置；
4. 可解析 solid sRGB/theme 前景/背景的 WCAG 对比度：普通文本 4.5:1，大文本 3:1。

这些是有限代理，不是完整 Accessibility Checker 或 WCAG 合规认证。必须在 PowerPoint Reading Order pane 中核对真实顺序；图片/渐变/透明度/复杂继承、图像内文字和屏幕阅读器体验仍需人工/Office 检查。确切来源应用和 **search-text-only limitation** 见 `REFERENCES.md`。

`render` 先验证 PPTX zip，使用隔离 LibreOffice profile 转 PDF，验证 PDF magic、`pdfinfo` 页数与 PPTX 页数一致，再生成每页真实 PNG 并验证签名/尺寸。失败前清理同前缀旧预览，不能把 stale PDF/PNG 当成功结果。

逐页打开 PNG 检查文本溢出/缺字、图像拉伸/裁切、遮挡、来源标签、模板字体和页面边界；发现问题就修改 spec/edits 并重新审计、渲染。视觉复核强烈建议记录，但不再作为所有正常运行 `success` 的强制机器门禁。

## 7. 一条命令完成案例与完整 result.json

新建（spec 含 visuals 时必须给 `--edits` 插入真实图片）：

```bash
python3 "$WB" case --case /input/case.json --task /input/task.md \
  --spec /app/work/deck_spec.json --edits /app/work/edits.json \
  --values /app/work/output_values.json --work /app/work --out /app/output
```

编辑模式追加 `--base /input/starting.pptx`；若 case/spec 已声明起始 PPTX 也可自动选择。`--strict-accessibility` 将审计发现转为状态错误。`output_values.json` 只提供路径无法推断的案例特定字段，例如：

```json
{"summary": "依据实际交付填写；不要编造未知内容"}
```

常见字段自动映射：`editable_pptx/deck`、`evidence_mapping`、`rendered_pdf`、`preview_pngs`、`accessibility_report`、`sources`、`uncertainty`、`changes`、`manifest/diff/validation/run_log`。`result.json` 在耗时操作前先写 `partial`，随后原子更新；缺字段会列入 `missing_output_fields`。已有输出值不被默认值覆盖。

## 8. 异常处理

| 情况 | 处置 |
|-|-|
| PDF 加密、OCR 不可读、位图无法取数 | 尽量渲染/OCR；不能确认则写 `uncertainty`，不编造 |
| 重绘缺数据列/映射 | 不生成伪数据；改原图或标出限制 |
| 起始文件或模板 hash 不符 | 停止，重新 inspect，不覆盖新版本 |
| 文本/shape 不唯一、图片越界 | 定位页和 shape，调整显式操作 |
| 可访问性代理发现标题/alt/对比度问题 | 修复并重跑；默认警告，严格要求时 partial |
| LibreOffice/pdfinfo/pdftoppm 缺失或失败 | 保留 PPTX 和 partial；无真实 PDF/PNG 不得 success |
| 复杂对象无法安全编辑 | 保留原对象并说明，或经真实 Office 自动化后复核 |

## 9. 合成回归测试

```bash
python3 /skills/weekly-skill/tests/test_workbench.py
```

测试仅用运行时临时合成输入，覆盖：断言/唯一标题/claim 证据绑定，原包编辑与 optimistic lock，备注、图片 alt、layout/master 保留、阅读顺序重排，重复标题/缺 alt/低对比度检测，失败结果完整合同，stale preview 防护，以及工具可用时的真实 PDF/PNG 和正常 `success`。这些不是正式案例、成绩或对照结果。
