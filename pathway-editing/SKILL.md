---
name: weekly-skill
description: Biological mechanism and pathway figure generation, reasoned JSON-spec editing, and source-preserving editing of actual supplied SVG. Supports complementary AF/PD/ER-inspired semantic declarations without claiming SBGN compliance; rank-aware LR/RL/TB/BT layouts and reciprocal/parallel edge routing; high-contrast, editable layered SVG plus real PNG/PDF/DOT exports; optional source-anchor verification and hash-bound visual review that report gaps without blocking normal technical completion; strict evidence policy when requested; dynamic legends and unit-safe data colorbars; and complete output_contract results with honest success/partial/failed/unjudgeable states.
---

# 生物机制与通路图绘制 Skill（5.0）

把真实机制材料或既有 SVG 转换为可复核、可编辑、可重新导出的通路图。模型负责科学阅读与判断；`pathway_workbench.py` 负责确定性的规格检查、绘图、编辑、导出和留痕。**结构、来源匹配、文件可打开或状态为 success 都不等于生物学正确，也不等于 SBGN 合规。**

## 1. 回滚—改进基线

本版先恢复最佳 v3，再比较 v4，保留 v3 的 JSON-spec 编辑与较完整交付路径，有选择地合并 v4 的真实来源锚点、实际 supplied SVG 编辑、原子回滚和真实导出检查。v4 的强制来源/视觉门槛没有原样带回：

- 默认 `source_policy: "advisory"`：来源缺失/不匹配会进入 mapping、manifest、validate 和 uncertainty，但不阻止正常图稿生成或目标化编辑；未核验信息不得表述成已证实。
- 可选 `source_policy: "strict"`：恢复来源、引文和值/单位绑定的硬门槛。
- 视觉复核是可选增强。未提供时可以取得技术完整性 `success`，但不声称看过或科学认可；如果显式提供的复核不完整或哈希过期，则为 `partial`。
- 动态关系图例不再因用户没有重复声明 legend 而失败。重复边、未知端点、非法坐标等结构错误仍然失败。

历史分数和目标只用于回滚决策，不构成新版分数预测。详见 `SUBMISSION.md` 与 `REFERENCES.md`。

## 2. 适用范围

- 生成：信号通路、分子机制、复合物/家族、跨膜与跨区室转运、并行分支、反馈环和观察数据编码。
- JSON-spec 编辑：对实体、关系、数据、区室、图例和布局进行有理由、有 before/after 的修订。
- 实际 SVG 编辑：对实际提供的 SVG 按唯一 XML `id` 修改文本、属性、样式或位置，保留非目标节点。
- 不负责统计推断、实验设计或论文写作，不补造材料中没有的实体、方向、区室、数值或单位。

## 3. 输入、输出与依赖

读取 `/input/case.json`、`/input/task.md` 和实际材料；在 `/app/work` 写中间件，在 `/app/output` 写交付件。

| 文件 | 内容 |
|-|-|
| `result.json` | `case_id`、全部原始 `output_contract` 字段、状态、来源、限制、变更和检查 |
| `pathway.svg` | 新生成的真实文本分层 SVG，或 supplied SVG 的保留式编辑结果 |
| `pathway.png`、`pathway.pdf` | 从当前新图或编辑后实际 SVG 生成的预览与导出 |
| `pathway.dot` | 新生成图的可编辑 Graphviz 拓扑伴随文件；实际 SVG 编辑不伪造 DOT |
| `pathway_spec.json` | 当次生成或编辑规格 |
| `mapping.json`、`source_manifest.json` | 实体/关系/数据/操作绑定及来源状态 |
| `validate.json` | 结构、语义选型、来源、布局和编辑检查 |
| `render_report.json`、`export_checks.json` | 渲染、可访问性、真实文件和导出检查 |
| `changes.json` | 实际变更、old/new、原因和保留结果 |
| `visual_review.json` | 仅在提供复核时写入，绑定当前导出哈希 |

依赖：Python 3.8+、Matplotlib。Pillow 用于 PNG 解码/非空像素检查；`pypdf` 或 Poppler 用于 PDF 解析/字体/栅格检查；PDF 来源提取用 `pypdf` 或 `pdftotext`。既有 SVG 转换依次尝试 CairoSVG、Inkscape、rsvg-convert、ImageMagick。缺少可选深度检查工具时会降低 `inspection_complete`/检查级别并写明，不伪装已完成；核心文件签名与可用解析器检查仍如实记录。

## 4. 规格 scaffold 与证据注册

```bash
python3 scripts/pathway_workbench.py scaffold --mode generate --out /app/work/pathway_spec.json
# 实际 SVG 编辑用 --mode edit
```

推荐把每个来源注册为：

```json
{
  "id": "S1",
  "file": "paper.pdf",
  "quote": "<从实际文件复制的逐字文本>",
  "page": 3,
  "sha256": "<可选；填写则必须等于实际文件 SHA-256>",
  "locator": {"lines": [10, 12]},
  "json_pointer": "/rows/0"
}
```

- `file` 相对于 `--input-root`，绝对路径也必须位于该根目录内。
- text/Markdown/CSV 使用 UTF-8；可用一基行号 `locator.lines` 或 `locator.row`。
- JSON 可用 RFC 6901 风格 `json_pointer`；PDF 使用一基 `page`。
- 引文按空白归一化后做精确子串匹配。文件不存在为 `missing`；哈希、页码、定位或引文不匹配为 `unverified`；实际字节和锚点均通过才是 `verified`。
- 被引用但未注册的 ID 也标 `missing`。advisory 模式不隐藏这些状态，strict 模式则使其成为硬失败。
- 任意标签本身不是证据。若材料不足，取消相应声明、写 uncertainty，或显式 `unjudgeable`，不能利用 advisory 模式编造科学事实。

## 5A. 通路语义：三种互补视图

`map_language` 可取：

- `custom`：一般 pathway 图，不声明 SBGN 语言；
- `activity_flow` / `af`：偏因果与活动流的抽象视图；
- `process_description` / `pd`：偏时序和过程细节的视图；
- `entity_relationship` / `er`：偏实体参与关系、不强调时序的视图。

`language_fit_review` 只提示可能的选型不当，不自动转换科学语义。`semantic_profile` 始终记录 `sbgn_compliance_claimed=false`、`sbgn_validation_performed=false`、`sbgnml_exported=false`。当前没有完整 glyph 库、PD 二分过程约束、ER hyperedge、完整语义验证或 SBGN-ML，所以只能称 **SBGN-inspired**。

## 5B. 生成新通路图

规格字段：

- `entities[]`：`id/label/canonical/aliases/species/kind/compartment/source`，可选 `role/rank/x/y`。`kind` 支持 gene、protein、complex、family、cell_type、small_molecule/metabolite、rna、dna、activity、phenotype、process、other；基因斜体，蛋白不斜体。
- `relations[]`：`from/to/type/direction/evidence_strength/source`。除 activation、inhibition、binding、recruitment、transport、containment、cleavage、degradation 和常见修饰外，支持 necessary_stimulation、catalysis、transcription、translation、translocation、dissociation、state_transition、consumption、production。
- `direction`：forward/backward/bidirectional。反向边、双向边、自反馈与平行边要有明确视觉方向。
- `compartments[]`：`id/label/order/source`，按真实区室顺序声明。跨区室非 transport/translocation 边只列为复核项，不自动改写机制。
- `data_encoding[]`：`entity/metric/value/unit/source`。只导入有限观察值；不同 metric/unit 不混用同一色标。
- `legend[]`：可覆盖显示名；渲染器始终根据实际边补齐，不要求重复声明。
- `layout`：`width/height/dpi/rankdir/splines`。`rankdir=LR|RL|TB|BT`；`splines=curved|polyline|ortho|line`。复杂分支仍可给显式 `rank/x/y`。
- `result_fields`：自动映射无法确定的案例特有 `output_contract` 值，不填造科学结果。

布局使用有向 DAG 部分的稳定最长路径秩；反馈环中的节点保持稳定秩，不反复累积。区室带随主方向旋转。互惠/平行边使用分离弧形通道。polyline/ortho 是 Matplotlib 连接样式，不声称 Graphviz 的完整避障算法；DOT 中保留 Graphviz 对应属性供后续真实 Graphviz 编辑。

### 从 CSV/JSON 导入观察值

```bash
python3 scripts/pathway_workbench.py import-data /input/source.csv \
  --entity-column entity --value-column value --unit-column unit \
  --metric abundance --source TABLE --out /app/work/imported.json
```

也可用 `--unit fold` 指定固定单位。把输出中的 `data_encoding` **和 `sources` 一并合并**进规格。每行生成独立来源 ID、文件哈希和行号/JSON pointer；不完整、非数值或非有限值会失败，不插值。`--entity-map` 只用于显式名称到规格 ID 的映射。

## 5C. v3 兼容的 JSON-spec 留痕编辑

不要直接覆盖原规格。`edits.json` 每项有 `reason`，必要时给新 `source`：

```json
{"operations": [
  {"op": "update_entity", "id": "akt", "fields": {"label": "AKT1"},
   "reason": "Align display with canonical name"},
  {"op": "update_layout", "fields": {"rankdir": "TB", "splines": "ortho"},
   "reason": "Reduce branch crossings"}
]}
```

```bash
python3 scripts/pathway_workbench.py edit /app/work/pathway_spec.json /app/work/edits.json \
  --out /app/work/pathway_edited.json
```

支持 `update_entity`、`add_entity`、`update_relation`、`add_relation`、`remove_relation`、`update_encoding`、`update_compartment`、`update_legend`、`update_layout`。记录 before/after、原因和来源；新增实体/关系仍需来源标签。此模式编辑的是 JSON 规格，**不要与实际 supplied SVG 编辑混称**。

## 5D. 保留式编辑实际 supplied SVG

编辑规格使用 `mode: "edit"`、`source_svg`、`sources` 和 `operations`。可给 `source_svg_sha256` 锁定原文件版本。每项操作必须有唯一 `id`、现有唯一 `target` XML ID 和 `reason`。

```json
{
  "schema_version": "pathway-workbench/5.0",
  "mode": "edit",
  "source_policy": "advisory",
  "source_svg": "supplied.svg",
  "atomic": true,
  "sources": [{"id": "S2", "file": "revision.txt", "quote": "<包含新标签的实际原文>"}],
  "operations": [{"id": "O1", "op": "set_text", "target": "entity_label_a",
                   "expected": "<精确旧文本>", "value": "<新文本>",
                   "reason": "<修改理由>", "source": "S2"}]
}
```

| 操作 | 必要字段与旧值保护 |
|-|-|
| `set_text` | `expected`；目标必须唯一对应一个无嵌套子节点的 text/tspan 叶节点 |
| `set_attribute` | `name/value/expected`；禁止改 `id` 和 href |
| `set_style` | `name/value/expected`；`expected` 是该 CSS 属性的完整旧值 |
| `move` | 有限数值 `dx/dy` 和精确 `expected_transform` |

默认 `atomic: true`：缺少/不匹配 expected、目标不唯一或任一非法操作会全量回滚，不发布半成品 SVG/PNG/PDF，原 supplied SVG 不变。成功后比较 XML tag、属性、文本和 tail，非目标直接节点改变或 ID 丢失会失败。XML 序列化空白/前缀可能变化，不声称输出与原文件字节相同。

advisory 下来源缺失或新值不在引文中会产生 `source_warnings` 和 mapping 状态，但不阻止目标化修改；strict 下这些情况也回滚。**旧值保护和非目标保留不因 advisory 而放松。**

```bash
python3 scripts/pathway_workbench.py edit /app/work/edit_spec.json \
  --input-root /input --out-prefix /app/work/edited/pathway \
  --report /app/work/edited/edit_report.json
```

PNG/PDF 必须从编辑后的实际 SVG 转换，不用规格重新画一张替代。复杂增删节点或重排拓扑若无法由目标化操作完成，应说明限制并改用有依据的生成流程。

## 6. 校验、渲染、真实导出与可访问性

```bash
python3 scripts/pathway_workbench.py validate /app/work/pathway_spec.json \
  --input-root /input --out /app/work/validate.json
python3 scripts/pathway_workbench.py map /app/work/pathway_spec.json \
  --input-root /input --out /app/work/mapping.json
python3 scripts/pathway_workbench.py render /app/work/pathway_spec.json \
  --input-root /input --out-prefix /app/work/rendered/pathway
```

- SVG 检查可解析、ID 唯一、真实文本和语义图层；PDF 使用 TrueType 42，SVG 不轮廓化文字。
- PNG 检查签名、尺寸，并在 Pillow 可用时解码和检查非空像素。
- PDF 记录实际解析器、字体和可用时的首页栅格化结果。无字体资源或工具不全不会被写成“可编辑文本已证明”。核心 `pass` 与 `inspection_complete` 分开。
- `pathway.dot` 是真实写出的可编辑拓扑文件；若运行时存在 `dot`，回归测试还会实际执行 DOT 转 SVG 的语法检查。
- SVG 根元素含 `role="img"`、`aria-labelledby`、真实 `<title>/<desc>`；实体和关系带语义 data 属性。
- 标签按 WCAG 相对亮度选择黑/白较高对比度，关系标签为黑色白底；普通图面文字 5–7 pt，字体优先 Arial/Helvetica。
- 关系含义由颜色、箭头/T 端、标签和线型冗余编码；不确定关系同时用虚线和 `?`。
- 单值色标只显示真实值并标 `single value`；不同指标或单位不会画在同一色标中，排除项进入报告。

仍应实际查看 PNG，并尽可能查看 PDF 栅格预览，核对实体/关系、方向/区室、图例/数值、标签/遮挡。不要只凭 `pass` 代替科学复核。

## 7. 可选的哈希绑定视觉复核

```json
{
  "passed": true,
  "reviewer": "native model",
  "reviewed_png_sha256": "<当前 pathway.png 的实际 SHA-256>",
  "reviewed_svg_sha256": "<可选>",
  "reviewed_pdf_sha256": "<可选>",
  "checks": {
    "entities_and_relations": true,
    "direction_and_compartments": true,
    "legend_and_data": true,
    "labels_and_overlap": true
  },
  "notes": "<实际观察和仍需人工判断的问题>"
}
```

不得自动编造复核记录。哈希只证明复核对应哪一份字节，不证明复核者的科学判断正确。未提供记录时为 `visual_review.status=not_provided`，不阻断技术成功；提供了但失败/过期时，状态至多为 `partial`。

## 8. 一键案例闭环与状态

```bash
python3 scripts/pathway_workbench.py run /app/work/pathway_spec.json \
  --case /input/case.json --task /input/task.md --input-root /input \
  --work-dir /app/work --out-dir /app/output \
  --visual-review /app/work/visual_review.json
```

`--visual-review` 可省略。`run` 自动选择生成或实际 SVG 编辑，执行校验、mapping、导出与检查，写变更记录和 `result.json`。标准契约字段填实际存在的产物；案例特有字段读取 `result_fields`。所有原始字段都保留，未映射字段为 `null` 并明确列出。

- `success`：技术范围完整——结构、核心导出、case_id 和契约字段通过，且无流水线错误；如果显式提供视觉复核也必须有效。来源缺口和未提供复核仍在 uncertainty 中，不声称科学正确或已复核。
- `partial`：有可用 SVG 或部分交付，但存在结构、核心导出、契约或显式复核缺口。
- `failed`：输入/流水线失败，或原子编辑回滚后没有可交付 SVG；仍尽量写契约完整的 `result.json`。
- `unjudgeable`：模型明确判定材料不足或矛盾到无法形成可辩护图稿，并给出理由。

最后重新打开 `result.json` 和当前 PNG，确认状态、来源状态、不确定性、变更、契约覆盖及可选复核哈希对应同一版本。

## 9. 合成回归

```bash
python3 tests/test_pathway_workbench.py
```

测试动态创建临时合成材料，覆盖真实 text/CSV/JSON/PDF 来源、CSV/JSON 导入、四种 rankdir、路由与 DOT、语义类型和非合规声明、动态图例、混合单位、对比度、SVG 可访问性、v3 JSON-spec 编辑、实际 SVG 编辑与原子回滚、advisory/strict 来源策略、可选/过期视觉复核、完整契约及失败结果。它们只验证工具行为，不是正式案例、预置答案、科学结论或平台分数。

## 10. 异常与限制

| 情况 | 处置 |
|-|-|
| 来源缺失/未核验 | 如实标状态；advisory 记录警告并继续，strict 硬失败 |
| 数值/单位与引文不符 | 报告绑定问题；不得表述成已证实数据，必要时取消编码 |
| 旧值保护失败或编辑目标不唯一 | 默认全量回滚，不发布新版本 |
| 非目标 XML 改变或 ID 丢失 | 保留检查失败并回滚 |
| 转换器/深度检查工具缺失 | 保留真实文件和检查级别；不声称完整检查 |
| 未提供视觉复核 | 可技术成功，但明确 `not_provided`，不声称已复核 |
| 提供的视觉复核过期/不完整 | `partial` |
| 区室、方向、同名基因/蛋白歧义 | 保留限定语并写 uncertainty，由模型/人工判断 |
| 密集分支、复杂增删或路径化文字 | 显式布局、拆图或说明限制，不静默重画 |
| 声称 SBGN | 只能说 SBGN-inspired；本工具没有完整合规实现 |
