---
name: weekly-skill
description: >-
  Source-bound scientific schematic generation and source-preserving SVG editing.
  Use for mechanism, relationship, structure, pathway and process figures that must
  preserve exact biological objects, activation/inhibition direction, containment,
  labels, values and units. Builds a verified evidence registry, layered editable
  SVG, data-driven legends, PNG/PDF exports, geometric and real render checks, and
  a contract-complete result.json. Also performs guarded atomic text/style/move/
  relation-semantics edits without replacing the source SVG.
---

# 科研示意图生成与编辑

把**实际来源材料 → 可复核科学规格 → 分层可编辑 SVG → PNG/PDF → 真实检查 → 结构化结果**走通。脚本负责确定性绑定、绘制、编辑和检查；科研实体选择、谓词含义、方向与层级仍由模型阅读全文后判断，不能用导出通过替代科学判断。

## 1. 何时使用 / 不使用

**使用**：机制图、信号通路、结构/包含关系图、实验或概念流程关系图，以及这些 SVG 图稿的标签、样式、位置、激活/抑制等语义编辑。

**不使用**：统计方法选择或统计量计算、艺术插画、海报/封面、论文写作。不要把机制任务交给文生图；不要只返回 PNG。

## 2. 不可违反的科学约束

1. 先读 `/input` 中实际 `case.json`、`task.md` 和材料；**不能根据文件名、figure03、领域标签或常识补造内容**。
2. 每个实体、关系、分组、注释、数据映射和编辑操作必须引用 `sources` 注册项。注册项必须解析到 `/input` 内真实文件，quote 必须在指定实际页/行/JSON 指针范围内逐字出现（仅规范化空白）。
3. 图中对象名、分组名、关系标签、注释和编辑后的文字，必须在该元素自己的已验证 quote 中出现。标题若非原文逐字内容就省略。数值、单位、类别和显示名也必须逐项绑定，不能只证明“引用了一个真实文件”。
4. `from` 始终是作用者/上游/来源，`to` 始终是被作用者/下游/靶点。激活在靶端画箭头，抑制在靶端画 T 形，binding 无方向。**禁止用 `backward` 掩盖端点不清**；相互调控拆成两条分别有来源的关系。
5. 包含关系只能写 `groups[].contains`，不能画成 activation/flow，也不能与并列关系混用。正向流与反馈环要显式标记 `role:"feedback"`。
6. 不用模糊 `regulation` 替代激活或抑制。材料不能支持确定关系时，记录 `uncertainty`；整体无法判断时用 `unjudgeable`，不要猜。
7. 自动检查证明的是证据锚点、声明结构、几何和文件技术状态，**不证明模型选对了生物学事实**。最终必须逐条对照原文并查看真实 PNG 与 PDF 重渲染图。

## 3. 运行时契约与依赖

| 路径 | 用途 |
|-|-|
| `/input/case.json` | 实际 `case_id`、原始 `output_contract`、案例参数 |
| `/input/task.md` | 实际任务、编辑要求、画布与导出要求 |
| `/input/*` | 正文、PDF、CSV/JSON、已有 SVG 等事实材料 |
| `/app/work/diagram_spec.json` | 模型根据材料编写的科学规格 |
| `/app/work` | 中间文件和 PDF 实际重渲染检查图 |
| `/app/output` | 最终图稿、证据、检查和 `result.json` |

必需：Python 3.9+、Matplotlib、Pillow。PDF 文字抽取使用 `pypdf`，不可用时回退 `pdftotext`。完整 PDF 检查需要 Poppler 的 `pdfinfo`、`pdffonts`、`pdftoppm`。外部 SVG 转换依次尝试 CairoSVG、Inkscape、rsvg-convert、ImageMagick；实际使用者和失败会记录，缺工具时不伪称已验证。

已安装 Skill 的脚本路径为 `/skills/weekly-skill/scripts/diagram_workbench.py`；检出目录中则用 `scripts/diagram_workbench.py`。先查看 `environment/resources.yaml`（若提供）和实际可用工具，不假设软件状态。

## 4. 主流程：每个案例一条执行命令

### 4.1 读材料并尽早保存规格

先列出并阅读实际输入，记录 PDF 的真实页码、表格行列、已有 SVG 的 XML id。PDF 必须读取实际 PDF，不使用假想“预抽取答案层”。扫描图片中的文字若无法由工具复核，明确标为限制，不把 OCR/目视转录伪装成逐字文本匹配。

生成规格脚手架：

```bash
python3 /skills/weekly-skill/scripts/diagram_workbench.py scaffold \
  --mode generate --out /app/work/diagram_spec.json
```

已有 SVG 原位编辑：

```bash
python3 /skills/weekly-skill/scripts/diagram_workbench.py scaffold \
  --mode edit --out /app/work/diagram_spec.json
```

脚手架只是字段模板，不是科学答案；用实际材料替换全部占位内容。

### 4.2 一条命令完成绑定、图稿、检查和结果

```bash
python3 /skills/weekly-skill/scripts/diagram_workbench.py run \
  --case /input/case.json \
  --task /input/task.md \
  --spec /app/work/diagram_spec.json \
  --input-root /input \
  --work-dir /app/work \
  --out-dir /app/output
```

退出码：`0=success`、`3=partial`、`4=unjudgeable`、`2=failed`。非零不是“没有输出”：先读 `/app/output/result.json` 和已保留图稿，再针对原因修规格或工具问题。生成模式即使有来源/布局错误也尽量保留 SVG 供复核，但状态必须为 `partial`。

### 4.3 输出文件

| 文件 | 内容 |
|-|-|
| `figure.svg` | 真实 `<text>`、稳定 XML id、语义图层和关系元数据的可编辑源文件 |
| `figure.png` | 按声明尺寸/DPI 的实际位图 |
| `figure.pdf` | 新生成图为嵌入 TrueType 字体的向量 PDF；外部 SVG 转换结果如实检查 |
| `figure_spec.json` | 本次实际科学规格，不是模板 |
| `mapping.json` | 每个对象/关系/数值/编辑到具体 quote、页码、SHA-256 的映射 |
| `source_manifest.json` | 实际输入清单、字节数、哈希和来源注册结果 |
| `validation.json` | 来源、语义声明、图例、布局、重叠、包含和编辑保留检查 |
| `render_report.json` | 实际坐标、边界、文字像素框、路径采样、字体、导出和编辑记录 |
| `export_checks.json` | SVG XML、PNG 像素/DPI/非空/裁边、PDF 打开/页面/字体/重渲染检查 |
| `changes.json` | 实际操作、原子回滚、源保留情况、人工确认状态 |
| `result.json` | 实际 `case_id`、原始契约全部字段、状态、来源、不确定性、变化与检查 |

## 5. 生成模式规格

### 5.1 来源注册

```json
{
  "id": "paper_p5",
  "file": "paper.pdf",
  "page": 5,
  "quote": "<该页支持本组事实的逐字原文>",
  "version": "<可选；实际文件 SHA-256>"
}
```

文本/CSV 可用 `"locator":{"lines":[start,end]}`；JSON 可用 `json_pointer` 先选实际节点。一个元素可有多个 `source` id，但至少一个自己的已验证 quote 必须包含显示文字/数据。不要用过长 quote 把不相关事实混在一起；让每个关系能独立复核。

### 5.2 对象、关系和层级

```json
{
  "mode": "generate",
  "entities": [
    {"id":"a", "label":"Kinase A", "kind":"protein", "source":"paper_p5"},
    {"id":"b", "label":"Protein B", "kind":"protein", "source":"paper_p5"}
  ],
  "relations": [
    {"id":"r_ab", "from":"a", "to":"b", "type":"activation",
     "direction":"forward", "source":"paper_p5"}
  ],
  "groups": [
    {"id":"cytosol", "label":"Cytosol", "contains":["a","b"],
     "kind":"compartment", "source":"paper_p5"}
  ],
  "annotations": [
    {"id":"panel_a", "text":"a", "role":"panel_label",
     "x":0.25, "y":7.1, "source":"task_source"}
  ]
}
```

受控关系：

| `type` | 图面语义 | 合法方向 |
|-|-|-|
| `activation`, `catalysis`, `phosphorylation`, `dephosphorylation`, `production`, `degradation`, `cleavage`, `temporal` | 从作用者到靶点的箭头；类型决定颜色/线型 | `forward` |
| `inhibition`（输入 `repression` 会规范化） | 从作用者到靶点，靶端 T 形 | `forward` |
| `binding` | 无箭头结合/关联线 | `none` |
| `transport`, `translocation`, `flow` | 方向性移动/流 | `forward`；仅 `transport/flow` 可有来源明确的 `bidirectional` |

对象 `kind`：`gene/protein/complex/process/condition/small_molecule/compartment/other`。关系可选 `label`，但必须逐字来源绑定；`role:"feedback"` 或有限数值 `curve` 可控制回路弯曲，不能改变科学方向。

### 5.3 数据与图例同步

`data_mappings[]` 支持：

- `label`：给实体添加来源值/单位；
- `edge_label`：给关系添加来源值/单位；
- `node_color` / `edge_color`：以来源 `category` 驱动 `#RRGGBB` 配色；
- `stroke_width`：以真实数值和显式 `domain_min/domain_max/min/max` 缩放线宽。

渲染器从**实际使用的关系、对象 kind 和数据映射**生成图例，不另画一套独立图例。可选 `legend[]` 只是预期清单；若与实际类型/类别不一致则失败。同一类别出现冲突颜色也失败。数据更新时修改来源绑定的 spec 并重跑，不手改位图。

### 5.4 布局

`layout` 支持 `width/height/dpi/node_width/node_height/auto_expand` 和：

```json
"positions":{"a":{"x":2.0,"y":5.0},"b":{"x":6.0,"y":5.0}}
```

未指定坐标时按有向拓扑分层；binding、双向流和 feedback 不决定上下游层级。坐标单位为英寸，也可用 `normalized:true`。标签换行不会静默截断。以下问题会进入硬检查：节点越界/重叠、完整标签溢出、文字越界/互相遮挡、组边界未包住成员、关系漏画、边穿过无关节点、非关联边交叉、PNG 边缘裁切。复杂拓扑应给显式坐标或拆成有编号子图，而不是接受重叠。

## 6. 源保留 SVG 编辑

`mode:"edit"` 时必须给 `/input` 内 `source_svg` 和 `operations[]`：

| 操作 | 必要字段与保护 |
|-|-|
| `set_text` | `target` XML id、`expected` 旧文字、`value` 来源绑定的新文字 |
| `set_attribute` | `target/name/value`，可带 `expected`；禁止改 id/href |
| `set_style` | `target/name/value`，可带旧 CSS 值保护 |
| `move` | `target/dx/dy`；只移动现有几何，**不会自动重连入边** |
| `set_relation_type` | `target:"relation--<id>"`、`expected`、`value`、`direction`；仅用于本工具生成的语义关系组 |

默认 `atomic:true`：任一操作失败即回滚全部操作。写出后再次解析 XML，比较源/输出 SHA-256、元素数、id 清单以及所有非目标直接 XML 内容指纹。XML 格式化/命名空间序列化可能变化，不声称字节级不变。

隐藏箭头/T 形会同时设置 SVG 可见性和实际几何 `fill/stroke:none`，避免某些转换器把隐藏箭头重新画出来。编辑后仍要检查真实 PNG 像素。拓扑或数据驱动布局需要重连时，回到生成 spec 重绘；不要用 `move` 制造断开的机制图。

## 7. `output_contract` 与诚实状态

常见字段自动映射到 SVG、PNG/PDF、来源、映射、变化和检查。案例特有字段由模型在 `contract_values` 中填实际内容：

```json
"contract_values":{"scientific_summary":"<仅总结本案例已核实图面>"}
```

无法自动映射且未提供的字段保留为 `null`，列入 `output_contract_coverage.unmapped`，并使结果为 `partial`；不会漏字段或编造内容。`result.json` 始终包含实际 `case_id` 和原始 `output_contract` 的全部顶层字段。

- `success`：技术/结构/导出检查完整且契约均有意义填充；不等于自动证明科学正确。
- `partial`：已交付部分图稿，但来源、结构、布局、契约或导出检查未全部通过；限制写入 `uncertainty`。
- `unjudgeable`：材料缺失、冲突或语义无法支持可辩护图稿；必须给 `unjudgeable_reason`，不硬画。
- `failed`：实际输入/规格不可读或运行失败；仍尽量写契约完整结果。

## 8. 最终人工/模型复核（必须做）

1. 读 `result.json`、`validation.json`、`export_checks.json`，先处理所有硬错误和未映射契约字段。
2. 打开 `/app/output/figure.png`，并打开 `/app/work/figure_pdf_rendercheck.png`（PDF 由 `pdftoppm` 实际重渲染）；不能只检查文件存在。
3. 逐实体核对拼写和类别；逐关系按“quote → from → type/direction → to → 图面箭头/T 形”复核；逐组核对包含与嵌套；逐数值核对数值、单位、类别和图例。
4. 检查标题、子图编号、单位、注释、最小字号、线宽、留白、遮挡、边交叉和 PDF/PNG 是否一致。缺字或字体回退要说明。
5. 若改动科学内容，修改 spec/编辑操作并重跑；把实际科学复核写入 `scientific_review`，把仍不能判断的事项留在 `uncertainty`，不要用成功状态覆盖它们。

## 9. 最小合成示例（非正式案例）

`tests/test_workbench.py` 使用明确标注的合成材料，完整执行真实子进程、SVG/PNG/PDF 和 PDF 重渲染检查：

```bash
python3 -m unittest discover -s weekly-skill/tests -v
```

单条技术命令的最小形态为：

```bash
python3 scripts/diagram_workbench.py run \
  --case input/case.json --task input/task.md \
  --spec work/diagram_spec.json --input-root input \
  --work-dir work --out-dir output
```

测试不包含正式案例、固定答案、白板或平台成绩。`scaffold/validate/map/render/edit/check-exports` 子命令仅用于调试；正式案例优先使用上述 `run` 入口。

## 10. 限制

- 不自动从文本推断科研谓词；模型可能误读，来源逐字匹配不能排除这种错误。
- 当前逐字来源绑定面向 UTF-8 文本、CSV/JSON 和可抽取 PDF；纯图片/扫描件需要额外 OCR/目视复核，未验证部分必须保留不确定性。
- 自动布局适合中小关系图，不保证复杂图的全球最优布线；严格交叉检查可能要求显式坐标或拆图。
- 外部任意 SVG 不保证都有可编辑文字或本工具语义关系组；不支持隐式增删任意嵌套子树。外部 SVG 的向量 PDF/字体嵌入取决于实际转换器，栅格 PDF 会诚实标为 `partial`。
- 完整技术检查依赖上述实际工具；缺失时检查为不完整，而不是假定合格。
