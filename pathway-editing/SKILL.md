---
name: weekly-skill
description: Source-bound biological mechanism and pathway figure generation and source-preserving editing of actual supplied SVG files. Resolves text, CSV, JSON and PDF evidence with verbatim quotes, locators and SHA-256; distinguishes verified, unverified and missing bindings; imports observed values; renders layered editable SVG/PNG/PDF with dynamic relation legends and unit-bearing data colorbars; applies guarded atomic SVG edits with non-target preservation checks and genuine re-export; requires hash-bound visual review for success; and writes every output_contract field plus honest partial or failed results.
---

# 生物机制与通路图绘制 Skill（4.0）

把真实机制材料或既有 SVG 转换为可复核、可编辑、可重新导出的通路图。模型负责科学阅读与判断；`pathway_workbench.py` 负责确定性的来源核验、结构检查、SVG 编辑、渲染、导出检查和留痕。**来源匹配、结构通过或文件可打开都不等于生物学正确。**

## 1. 适用范围

- 生成：信号通路、分子机制、复合物/家族、跨膜与跨区室转运、并行分支、反馈环和源数据编码。
- 编辑：对实际提供的 SVG 按唯一 XML `id` 修改文本、属性、样式或位置，同时保留非目标 XML 内容。
- 不负责统计推断、实验设计、论文写作，也不补造材料中没有的实体、方向、区室、数值或单位。

## 2. 运行时路径与交付

读取 `/input/case.json`、`/input/task.md` 和实际材料；在 `/app/work` 写规格与中间件，在 `/app/output` 写交付件。

| 文件 | 内容 |
|-|-|
| `result.json` | `case_id`、全部原始 `output_contract` 字段、状态、来源、限制、变更和检查 |
| `pathway.svg` | 新生成的分层 SVG，或实际 supplied SVG 的保留式编辑结果 |
| `pathway.png`、`pathway.pdf` | 从当前 SVG 实际渲染/转换的预览与导出 |
| `pathway_spec.json` | 当次生成或编辑规格 |
| `mapping.json` | 每个实体、关系、区室、编码或编辑操作的实际来源绑定 |
| `validate.json` | 结构、来源、数值、编辑执行和非目标保留检查 |
| `render_report.json`、`export_checks.json` | 渲染/转换记录及真实 SVG/PNG/PDF 检查 |
| `source_manifest.json` | 来源文件、哈希、定位、状态和注册错误 |
| `changes.json` | 实际变更、逐项 old/new、原因、来源绑定及保留结果 |
| `visual_review.json` | 提供复核记录时保存；绑定当前导出哈希 |

## 3. 依赖与命令

- Python 3.8+、matplotlib；PNG 像素检查使用 Pillow。
- PDF 来源提取使用 `pypdf` 或 `pdftotext`；PDF 检查使用 `pdfinfo`、`pdffonts`、`pdftoppm`。
- 既有 SVG 的 PNG/PDF 转换依次尝试 CairoSVG、Inkscape、rsvg-convert、ImageMagick。不可用或失败会写入尝试记录，不伪装成功。
- 命令：`scaffold/render/validate/map/edit/import-data/check-exports/run`。

## 4. 先读实际材料，再注册来源

```bash
python3 scripts/pathway_workbench.py scaffold --mode generate --out /app/work/pathway_spec.json
# 编辑既有 SVG 时改用 --mode edit
```

`source` 只能是 `sources[]` 中注册的 ID，不能再用 `figure03`、`table1` 等任意标签冒充证据。每个来源记录包含：

```json
{
  "id": "S1",
  "file": "paper.pdf",
  "quote": "<从实际文件复制的逐字文本>",
  "page": 3,
  "sha256": "<可选；若填写必须等于实际文件 SHA-256>",
  "version": "<可选的来源版本标签>",
  "locator": {"lines": [10, 12]},
  "json_pointer": "/rows/0"
}
```

- `file` 相对于 `--input-root`，绝对路径也必须位于该根目录内。
- text/Markdown/CSV 使用 UTF-8；可用一基行号 `locator.lines` 或 `locator.row` 限定范围。
- JSON 可用 RFC 6901 风格 `json_pointer`；PDF 使用一基 `page`。未给 PDF 页码时会报告实际匹配页。
- 引文按空白归一化后做精确子串匹配。文件不存在为 `missing`；哈希、页码、定位或引文不匹配为 `unverified`；只有实际字节和锚点均通过才是 `verified`。
- 被引用但未注册的 ID 也是 `missing`。任一使用的来源缺失或未核验，整体校验不能通过。

## 5A. 生成新通路图

在规格中填写：

- `entities[]`：`id/label/canonical/aliases/species/kind/compartment/source`，可选 `role/rank/x/y`。`kind` 为 gene、protein、complex、family、cell_type 或 other；基因斜体，蛋白不斜体。
- `relations[]`：`from/to/type/direction/evidence_strength/source`。类型包括 activation、inhibition、phosphorylation、dephosphorylation、ubiquitination、acetylation、methylation、binding、recruitment、transport、containment、cleavage、degradation。
- `compartments[]`：`id/label/order/source`，按真实区室顺序声明。跨区室非 transport 边和受体/转录因子位置仅列为复核项，不自动改写科学语义。
- `data_encoding[]`：`entity/metric/value/unit/source`。显示值与单位必须出现在该编码自己的已核验引文中。
- `legend[]`：覆盖实际使用的关系类型；渲染器同时按实际关系动态生成完整图例。
- `layout`：画布和 dpi；复杂分支提供显式坐标。
- `result_fields`：自动映射无法确定的案例特有 `output_contract` 值。不要填造不存在的科学结果。

反向边、双向边和反馈弧具有明确方向；抑制为 T 端，结合为无向线，修饰带短标签，不确定关系降低透明度并显示 `?`。数值色阶使用带单位的色标。

### 从 CSV/JSON 导入观察值

```bash
python3 scripts/pathway_workbench.py import-data /input/source.csv \
  --entity-column entity --value-column value --unit-column unit \
  --metric abundance --source TABLE --out /app/work/imported.json
```

也可用 `--unit fold` 指定固定单位，但该单位仍须能在相应引文中核验。把输出中的 `data_encoding` **和 `sources` 一并合并**进规格。每一行生成独立来源 ID、文件哈希和行号/JSON pointer；不完整、非数值或非有限值会失败，不插值。`--entity-map` 只用于显式名称到规格 ID 的映射。

## 5B. 保留式编辑实际 supplied SVG

编辑规格使用 `mode: "edit"`、`source_svg`、`sources` 和 `operations`。可给 `source_svg_sha256` 锁定原文件版本。每项操作必须有唯一 `id`、现有唯一 `target` XML ID、`reason` 和已核验 `source`。

```json
{
  "schema_version": "pathway-workbench/4.0",
  "mode": "edit",
  "source_svg": "supplied.svg",
  "source_svg_sha256": "<actual supplied SVG hash>",
  "atomic": true,
  "sources": [{"id": "S2", "file": "revision.txt", "quote": "<包含新标签的实际原文>",
               "locator": {"lines": [4, 4]}}],
  "operations": [{"id": "O1", "op": "set_text", "target": "entity_label_a",
                   "expected": "<精确旧文本>", "value": "<原文支持的新文本>",
                   "reason": "<修改理由>", "source": "S2"}]
}
```

支持：

| 操作 | 必要字段与旧值保护 |
|-|-|
| `set_text` | `expected`；目标必须唯一对应一个无嵌套子节点的 text/tspan 叶节点 |
| `set_attribute` | `name/value/expected`；禁止改 `id` 和 href |
| `set_style` | `name/value/expected`；`expected` 是该 CSS 属性的完整旧值 |
| `move` | 有限数值 `dx/dy` 和精确 `expected_transform` |

新文本、属性值或样式值必须出现在该操作的已核验引文中。缺少 `expected`、旧值不匹配、目标不唯一、来源未核验或任一操作非法时，默认 `atomic: true` 全量回滚：**不发布编辑后的 SVG，也不生成貌似新版本的 PNG/PDF，原 supplied SVG 字节不变**。成功后逐节点比较 XML tag、属性、文本和 tail；除显式目标外任何直接节点变化都会失败，所有 XML ID 必须保留。XML 序列化空白/前缀可能变化，因此保留检查是结构化语义比较，不声称输出与原文件字节相同。

单独执行：

```bash
python3 scripts/pathway_workbench.py edit /app/work/pathway_spec.json \
  --input-root /input --out-prefix /app/work/edited/pathway \
  --report /app/work/edited/edit_report.json
```

PNG/PDF 必须从这个编辑后的 SVG 转换，不得用规格重新画一张替代。复杂增删节点或重排拓扑若无法由目标化操作完成，应说明限制并改用有完整来源的生成流程，不能称为保留式编辑。

## 6. 校验、渲染和真实导出检查

```bash
python3 scripts/pathway_workbench.py validate /app/work/pathway_spec.json \
  --input-root /input --out /app/work/validate.json
python3 scripts/pathway_workbench.py map /app/work/pathway_spec.json \
  --input-root /input --out /app/work/mapping.json
# 新生成图可单独渲染；编辑使用上面的 edit 命令
python3 scripts/pathway_workbench.py render /app/work/pathway_spec.json \
  --input-root /input --out-prefix /app/work/rendered/pathway
```

检查 SVG 可解析、ID 唯一和真实文本；PNG 检查签名、解码、尺寸和非空像素；PDF 检查实际打开、字体及首页栅格化后的非空像素。无字体资源的 PDF 会明确标为可能 raster/path-only，不声称其中有可编辑文本。工具缺失或任何检查不完整均不能当作已通过。

必须实际查看 PNG，并尽可能栅格化查看 PDF。核对实体/关系、方向/区室、图例/数值、标签/遮挡。不要只凭 `pass` 代替科学复核。

## 7. 哈希绑定的视觉复核

复核当前预览后，写 `/app/work/visual_review.json`：

```json
{
  "passed": true,
  "reviewer": "native model",
  "reviewed_png_sha256": "<当前 pathway.png 的实际 SHA-256>",
  "reviewed_svg_sha256": "<可选；填写则必须匹配当前 SVG>",
  "reviewed_pdf_sha256": "<可选；填写则必须匹配当前 PDF>",
  "checks": {
    "entities_and_relations": true,
    "direction_and_compartments": true,
    "legend_and_data": true,
    "labels_and_overlap": true
  },
  "notes": "<实际观察和仍需人工判断的问题>"
}
```

PNG 哈希和四个复核项是 `success` 的必要条件。哈希不匹配表示复核已过期，状态降为 `partial`。哈希只证明复核对应哪一份字节，不证明复核者的科学判断正确；不得自动编造此记录。

## 8. 一键案例闭环

```bash
python3 scripts/pathway_workbench.py run /app/work/pathway_spec.json \
  --case /input/case.json --task /input/task.md --input-root /input \
  --work-dir /app/work --out-dir /app/output \
  --visual-review /app/work/visual_review.json
```

`run` 根据规格自动选择生成或实际 SVG 编辑，执行来源绑定、校验、mapping、导出与检查，写变更记录和 `result.json`。标准契约字段填实际存在的产物；案例特有字段读取 `result_fields`。所有原始字段都保留，未映射字段为 `null` 并明确列出。

状态含义：

- `success`：结构、来源、导出、契约字段和哈希绑定视觉复核均通过；仍不声称科学正确性已被脚本证明。
- `partial`：有可用 SVG 或部分交付，但存在来源、导出、契约或复核缺口；`uncertainty/errors` 说明具体限制。
- `failed`：输入/流水线失败，或原子编辑回滚后没有可交付 SVG；仍尽量写契约完整的 `result.json`。
- `unjudgeable`：模型明确判定材料不足或矛盾到无法形成可辩护图稿，并给出理由。

最后重新打开 `/app/output/result.json` 和当前 PNG，确认状态、来源状态、不确定性、变更、契约覆盖和复核哈希均对应同一版本。

## 9. 最小接口示例（合成示意）

> 以下仅说明接口，不是正式案例、预置答案或实测记录。

```bash
python3 scripts/pathway_workbench.py scaffold --mode generate --out spec.json
python3 scripts/pathway_workbench.py import-data values.csv --entity-column entity \
  --value-column value --unit-column unit --metric abundance --source TABLE --out imported.json
python3 scripts/pathway_workbench.py validate spec.json --input-root input --out validate.json
python3 scripts/pathway_workbench.py render spec.json --input-root input --out-prefix work/pathway
# 实际查看 work/pathway.png 后写 visual_review.json
python3 scripts/pathway_workbench.py run spec.json --case case.json --input-root input \
  --out-dir output --visual-review visual_review.json
```

## 10. 异常与限制

| 情况 | 处置 |
|-|-|
| 来源是任意标签、文件缺失、引文不符 | 分别标 `missing/unverified`，整体校验失败，不以结构通过替代证据 |
| 数值或单位不在自己的已核验引文中 | `data_value_binding` 失败，不显示为已证实数据 |
| 旧值保护不匹配或编辑目标不唯一 | 默认全量回滚，不发布新版本 |
| 非目标 XML 内容改变或 ID 丢失 | 保留检查失败并回滚 |
| SVG 转换器/PDF 检查工具缺失 | 保留真实 SVG 和尝试记录，状态至多为 `partial` |
| 视觉复核缺失或哈希过期 | 状态至多为 `partial` |
| 区室、方向、同名基因/蛋白存在歧义 | 保留限定语并写 `uncertainty`，由模型/人工判断 |
| 密集分支、复杂增删或路径化文字 | 提供显式布局、拆图或说明无法保留式编辑；不静默重画 |

运行合成回归：`python3 tests/test_pathway_workbench.py`。测试覆盖真实来源、CSV/JSON/PDF、SVG 编辑与回滚、PNG/PDF 导出、契约保留和视觉复核门控；它只验证工具行为，不验证固定案例或科学结论。
