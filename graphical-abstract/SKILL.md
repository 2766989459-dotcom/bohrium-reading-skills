---
name: weekly-skill
description: Source-bound scientific graphical abstracts and source-preserving SVG edits. Builds a single editable page with a source-supported central message and explicit inputs→methods→results→conclusion evidence chain; binds text/CSV/JSON/PDF evidence by quote, locator and SHA-256; maps actual values to labelled visual channels; renders layered real-text SVG plus PNG/PDF; checks typography, overlap, canvas, fonts and PDF rerendering; applies guarded atomic SVG edits; and emits every original output_contract field with honest sources, uncertainties, changes and hash-bound visual review.
---

# 制作可编辑的科研图形摘要 Skill（3.0）

把**实际研究材料**转成单页、可读、可编辑、可复核的图形摘要，或对实际 supplied SVG 做保留式编辑。模型负责科研阅读、主旨取舍、实体关系与结论边界；`abstract_workbench.py` 只负责确定性来源核验、声明结构检查、布局、导出与留痕。

**来源匹配、结构通过、文件可打开或 `validation.pass` 都不等于科学正确。**

## 1. 触发与边界

适用：

- 论文/基金/汇报材料 → “研究问题—输入—方法—核心结果—结论—中心信息”的单页摘要；
- 分子、细胞、组织、材料、器件、样本、数据集等实体及其空间/因果/流程关系；
- 真实观察值到颜色、长度、面积、亮度或文字标签的映射，带单位与图例；
- 对实际提供的 SVG 按唯一 XML ID 改文本、属性、样式或位置，并保留非目标内容。

不负责正文写作、统计推断、实验方案设计，也不补造实体、方向、数值、单位、显著性、人工确认或运行记录。材料缺失、科学上无法判断和软件失败必须分别报告。

## 2. Harbor 运行时契约

| 路径 | 用途 |
|-|-|
| `/input/case.json` | 实际 `case_id`、`output_contract` 与案例元数据 |
| `/input/task.md` | 实际图型、编辑、尺寸和导出要求 |
| `/input/**` | 原始文本、CSV/JSON、PDF、已有 SVG 等；必须读取内容，不凭文件名或领域标签猜答案 |
| `/app/work/abstract_spec.json` | 模型根据实际材料填写的规格 |
| `/app/work` | 中间检查、任务快照、PDF 重渲染预览和视觉复核 |
| `/app/output` | 最终图稿、来源映射、检查、修改记录和 `result.json` |

安装后的主脚本：

```text
/skills/weekly-skill/scripts/abstract_workbench.py
```

随 Skill 提供的资源均为文本；不得在规格、模板或日志中放入正式案例答案、白板、平台分数或虚构 traces。

## 3. 必须执行的流程

### 3.1 读实际输入并建立任务清单

1. 完整读取 `case.json`、`task.md`，逐项抄下 `output_contract` 的**原始字段名**。
2. 枚举并读取实际材料。PDF 用真实 PDF 文本抽取，不假定有预抽取答案层。
3. 区分科学事实与布局/导出指令：前者引用科研材料，后者可引用 `task.md`。
4. 先写一句候选中心信息，再反查它由哪些结果支持；不能先画装饰性信息图再补结论。
5. 若任务要求“在原图上修改”且已有 SVG，使用 `mode:"edit"`，不要重画后冒充保留原源文件。

### 3.2 注册可定位的真实来源

每个中心信息、研究问题、面板陈述、实体、关系、finding、数据编码和编辑操作都引用 `sources[].id`：

```json
{
  "id": "S1",
  "file": "paper.pdf",
  "page": 3,
  "quote": "verbatim text copied from the selected actual page",
  "locator": {"lines": [8, 11]},
  "json_pointer": "/rows/0",
  "sha256": "<optional; if present must equal actual file SHA-256>",
  "version": "<optional actual source version label>"
}
```

- `file` 必须位于 `/input`；文本证据支持 UTF-8 text/Markdown/CSV/TSV/JSON/SVG 和 PDF。
- `page`、`locator.lines/row` 均从 1 开始；JSON 使用 RFC 6901 风格 pointer。
- `quote` 是所选实际范围内的逐字片段，只规范化空白后匹配，不做语义近似。
- figure03 等 PNG/JPEG/TIFF/WebP 可用 `observation`（或 `visual_note`）加可选 `locator.region`；region 为 `[x0,y0,x1,y1]`，`normalized:true` 时表示 0–1 坐标。脚本只核验真实图像字节/区域，**不证明 observation 或生物学解释**；模型必须实际看图。图像路径不能用于补造图表数值，数值仍需文本/数据 quote。
- `verified` 表示真实字节与声明锚点匹配；文件不存在为 `missing`，哈希/页码/定位/引文/区域不符为 `unverified`。未注册引用也是 `missing`。
- 一条证据不足可用 `source_ids:["S1","S2"]`。来源存在并不证明模型选对了主旨或关系，仍须模型复核。
- 无法支持可辩护图稿时设 `unjudgeable:true` 和具体 `unjudgeable_reason`，不要硬画。

### 3.3 写中心信息与四阶段证据链

新建规格使用 `schema_version:"abstract-workbench/3.0"`、`mode:"generate"`，并包含：

```json
{
  "research_question": {"text": "<actual question>", "source": "S1"},
  "central_message": {
    "text": "<one bounded take-home message>",
    "source": "S3",
    "supported_by": ["finding1"]
  },
  "panels": [
    {"id":"inputs", "role":"inputs", "order":1, "title":"Inputs & question",
     "text":"<study system/context>", "source":"S1", "entities":[]},
    {"id":"methods", "role":"methods", "order":2, "title":"Methods",
     "text":"<actual route>", "source":"S1", "entities":[
       {"id":"assay", "label":"<actual assay/step>", "kind":"method", "source":"S1"}
     ]},
    {"id":"results", "role":"results", "order":3, "title":"Results",
     "text":"<core result context>", "source":"S2", "entities":[
       {"id":"marker", "label":"<measured entity>", "kind":"other", "source":"S2"}
     ], "findings":[
       {"id":"finding1", "text":"<source-supported finding>", "data_ids":["data1"], "source":"S2"}
     ]},
    {"id":"conclusion", "role":"conclusion", "order":4, "title":"Conclusion",
     "text":"<bounded conclusion>", "source":"S3", "supported_by":["finding1"], "entities":[]}
  ]
}
```

硬性语义：

- 四面板各出现一次，顺序固定为 **inputs→methods→results→conclusion**；研究问题在 inputs 中高亮，中心信息在页面底部单独突出。
- methods 至少有一个实际方法/步骤实体；results 至少有一个 source-bound finding。
- `central_message.supported_by` 只能引用 results 中的 finding，且必须包含在 conclusion 的证据链中；findings 不得塞进其他角色面板冒充结果。
- 中心信息和结论可以忠实压缩/转述，不要求与 quote 字面相同，但**科学判断必须由模型对原文负责**，结论强度不得超过证据。
- 只把理解主线必须的信息上图；其余进图注/uncertainty，不能用小字号塞满画布。

### 3.4 声明实体、方向与真实数据映射

- 面板内 `entities[]`：`id/label/kind/source`；ID 全局唯一，label 忠实于材料。
- 顶层或面板内 `relations[]`：`id/from/to/type/direction/source`。端点必须已声明；脚本不会静默丢边。
- 有向类型：`activation/inhibition/sequence/flow/transport/measurement`，方向为 `forward/backward/bidirectional`；`binding/containment/association` 使用 `direction:"none"`。抑制为 T 端，双向关系有双箭头。
- `data_encoding[]`：

```json
{
  "id": "data1", "entity": "marker", "group": "primary",
  "channel": "color", "metric": "abundance",
  "value": 2.5, "unit": "fold", "source": "S2",
  "palette": "viridis",
  "scale": {"domain_min": 0, "domain_max": 5}
}
```

| channel | 确定性图面效果 |
|-|-|
| `color` | 按组内/显式 domain 映射到 viridis/cividis/magma/okabe-ito，自动生成带指标、单位与 domain 的色标 |
| `length` | 实体卡内水平条，旁边保留实际值和单位 |
| `area` | 实体卡内圆形面积标记；组内归一化，不冒充绝对比例尺 |
| `brightness` | 同一蓝色透明度/亮度映射，附色标 |
| `label` | 把实际指标、值和单位追加到实体标签 |

数值及其单位必须出现在**该编码自己的已核验 quote** 中。默认在实体卡上保留源值（length 在条旁标注），可用 `style.show_data_values:false` 关闭非 label 的额外值标签。一个 group 不得混用 channel、metric、unit 或 palette；同一实体的非 label 通道不得重复，color 与 brightness 不得争用同一填充；单页最多两个 color/brightness 组。显式 domain 必须覆盖值。脚本不做未声明的单位换算、插值、统计或显著性推断。无数值材料可只画有来源的定性 finding，不补造图表。

### 3.5 可编辑布局与来源保留编辑

**新建布局**默认 16×9 英寸、300 dpi、横向四面板。长文本按可用宽度换行，按内容自动纵向扩展；实体默认纵向堆叠，跨面板主线有明确箭头。`layout.positions` 可提供实体在所属面板的 0–1 归一化坐标，但错误坐标会被检查而不是被隐藏。

脚本测量实际文字像素边界，检查文字相互重叠、实体重叠、标签适配、画布溢出、最小 7.5 pt 字号、跳过关系与数据裁切。不会通过静默缩到不可读字号或省略文本来“通过”。

SVG 保留真实 `<text>`、唯一稳定 ID 与 `layer-panel/entity/relation/finding/central/legend/data/title` 等语义层；PNG/PDF 是派生导出，不替代 SVG。

**已有 SVG 编辑**：

```json
{
  "mode": "edit",
  "source_svg": "supplied.svg",
  "source_svg_sha256": "<optional actual hash>",
  "atomic": true,
  "sources": [{"id":"T1", "file":"revision.txt", "quote":"<verbatim requested edit>"}],
  "operations": [
    {"id":"o1", "op":"set_text", "target":"labelA", "expected":"Old", "value":"New",
     "reason":"<reason>", "source":"T1"},
    {"id":"o2", "op":"set_style", "target":"boxA", "name":"fill", "expected":"#eeeeee",
     "value":"#ddeeff", "reason":"<reason>", "source":"T1"},
    {"id":"o3", "op":"move", "target":"labelA", "dx":5, "dy":-2,
     "expected_transform":"", "reason":"<layout reason>", "source":"T1"}
  ]
}
```

支持 `set_text/set_attribute/set_style/move`。所有操作要求唯一目标、原因、已核验来源和精确 old-value guard；新文本/属性/样式值须在自己的 quote 中出现。默认任一失败即全量回滚，**不发布编辑 SVG 或派生导出**。成功后比较所有 XML 节点的 tag/属性/text/tail 和 ID 集合；只保证非目标结构内容保留，不谎称序列化字节格式完全不变。复杂增删、嵌套多文本、路径化文字或 Office 保真编辑不在保证范围内。

### 3.6 每案例一条主命令

```bash
python3 /skills/weekly-skill/scripts/abstract_workbench.py run \
  --case /input/case.json \
  --task /input/task.md \
  --spec /app/work/abstract_spec.json \
  --input-root /input \
  --work-dir /app/work \
  --out-dir /app/output
```

`run` 一次完成：实际 case/task/spec 快照 → 输入哈希与来源匹配 → 叙事/关系/数据校验 → mapping → 布局渲染或真实 SVG 编辑 → SVG/PNG/PDF 检查 → 全部契约字段与 result。失败时仍尽量保留可用 SVG 并写诚实 `result.json`。

退出码：`0=success`、`3=partial`、`4=unjudgeable`、`2=failed`。非零后必须读取实际 result，不能凭退出码补写原因。

### 3.7 实际看图并绑定复核版本

首轮后必须打开当前 `abstract.png`，并尽可能打开 `/app/work/abstract_pdf_rendercheck.png`。逐条检查：中心信息是否由结果支持；阅读顺序、实体与方向；数值/单位/图例；字体、遮挡与溢出；quote 是否真支持对应元素。

实际复核后写 `/app/work/visual_review.json`：

```json
{
  "passed": true,
  "reviewer": "native model",
  "reviewed_png_sha256": "<current abstract.png SHA-256>",
  "reviewed_svg_sha256": "<optional current SVG hash>",
  "reviewed_pdf_sha256": "<optional current PDF hash>",
  "checks": {
    "central_message_and_narrative": true,
    "entities_and_relations": true,
    "data_and_legend": true,
    "typography_and_overlap": true,
    "source_alignment": true
  },
  "notes": "<actual observations and remaining uncertainty>"
}
```

用同一主命令加 `--visual-review /app/work/visual_review.json` 重跑。缺复核、复核项不全或哈希过期时最多 `partial`。不得让脚本自动编造此记录；哈希只证明看了哪份字节，不证明判断正确。外部 SVG 转换器的 PDF 可能含新时间戳，若未逐版本查看 PDF 就不要填可选 PDF 哈希。

### 3.8 填全原始 output_contract

自动映射常见可编辑源、PNG/PDF、来源、mapping、验证、导出检查、不确定性和修改字段。案例特有字段由模型写：

```json
"contract_values": {"<exact output_contract key>": "<case-specific honest value>"}
```

计算字段不能被 `contract_values` 冒充。所有原始键始终保留；未映射或必需值为 `null` 会列入 `output_contract_coverage` 并使结果至多为 `partial`。

## 4. 输出与真实检查

| 文件 | 内容 |
|-|-|
| `abstract.svg` | 新建分层可编辑 SVG，或 supplied SVG 的保留式编辑结果 |
| `abstract.png` / `abstract.pdf` | 当前图稿的真实导出；新建图默认 300 dpi |
| `abstract_spec.json` | 当次实际规格快照 |
| `mapping.json` | 中心信息、问题、面板、实体、关系、finding、数据与编辑操作的来源绑定 |
| `validate.json` | 叙事证据链、来源、方向、数据、布局、导出与源保留检查 |
| `render_report.json` | 实际画布/坐标、文字 bbox、重叠、字体、跳过关系和每次导出尝试 |
| `export_checks.json` | SVG XML/文本/ID、PNG 解码/非空/像素尺寸、PDF 打开/字体/首页重渲染 |
| `source_manifest.json` | 实际输入清单、哈希和来源三态 |
| `changes.json` | 实际变更、逐项 old/new、原因、来源绑定与保留结果 |
| `visual_review.json` | 提供复核时保存，绑定当前导出哈希 |
| `result.json` | `case_id`、全部原始契约字段、状态、sources、uncertainty/uncertainties、changes 与检查 |

检查不是“文件存在即通过”：新建 SVG 必须含真实文本和所需图层；PNG 必须真实解码且非空、尺寸符合画布；PDF 必须能打开、首页重渲染非空，新建图还须实际字体嵌入与 glyph 覆盖通过。工具缺失或检查不完整不能声称完整验证。

## 5. 异常与限制

| 情况 | 处置 |
|-|-|
| 缺关键事实/数值/单位 | 不补造；保留 uncertainty，能交付其余内容则 `partial` |
| 中心信息无结果支持、结论越界、关系歧义 | 回查材料；无法可靠判断则 `unjudgeable`，不选择“看起来合理”的解释 |
| quote/页码/行号/哈希不符 | 标 unverified/missing；修正引用，不伪称来源通过 |
| 数值不在自己的 quote、group 混单位、值超 domain | 数据校验失败，状态至多 `partial` |
| 文字/实体溢出或重叠 | 缩短非关键文字、调整坐标/画布后重跑；不静默裁切或缩成小字 |
| 字体缺字、PNG/PDF 失败或检查工具缺失 | 保留 SVG，记录实际错误并 `partial` |
| 编辑 expected 不匹配/目标不唯一/非目标变化 | 默认原子回滚，不发布半成品 |
| 无 `output_contract`、缺 case_id、字段未映射或为 null | 保留字段/覆盖记录，状态至多 `partial` |

依赖：Python 3.8+、Matplotlib；PNG 像素检查需 Pillow；PDF 来源抽取需 `pypdf` 或 `pdftotext`；完整 PDF 检查需 `pdfinfo/pdffonts/pdftoppm`；外部 SVG 转换尝试 CairoSVG、Inkscape、rsvg-convert、ImageMagick。外部转换可能产生 raster/path-only PDF，记录会明确说明，SVG 才是可编辑主源。

最终科学复核始终由模型完成。完整接口、合成最小示例和维护自查见 `README.md`。
