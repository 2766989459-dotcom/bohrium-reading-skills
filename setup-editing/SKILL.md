---
name: weekly-skill
description: Source-bound experimental apparatus and technical-route figures. Builds or edits editable layered SVG with verified evidence anchors, named-port and ordered-route topology, source-valued visual mappings, deterministic layout, PNG/PDF exports and real export inspection. Use for apparatus assembly, material/energy/information flow, ordered protocols, branch/merge/recycle/waste routes, milestones, or explicit edits to an existing SVG; preserves scientific judgement with the model and emits a Harbor contract-complete result.json.
---

# 实验装置图与技术路线图 Skill

把**实际输入材料**转成可追溯、可编辑、可复跑的装置图/技术路线图，或对已有 SVG 做保留来源的精确编辑。模型负责科研阅读与判断；`setup_workbench.py` 负责证据锚定、结构校验、布图、导出和真实文件检查。

**成功导出不等于科学正确。** 最终仍须由模型逐条对照原文检查实体、接口、方向、顺序、数值与任务要求。

## 1. 触发与边界

适用于：

- 装置清单、装配说明、方法段落 → 部件/接口/连接图；
- 工艺或实验步骤 → 编号、主序列、并行分支、合流、回流、废料与里程碑；
- 物料、能量、信息流向与源数据到图面编码的映射；
- 已有 SVG 的改名、属性、样式或位置编辑，并保留未指定节点。

不适用于：数值拟合、实验方案合理性裁决、期刊排版。没有事实依据时不补造部件、接口、关系、步骤、数值或“人工确认”。材料缺失、科学上无法判断和软件运行失败必须分开报告。

## 2. Harbor 运行时契约

| 路径 | 用途 |
|-|-|
| `/input/case.json` | 实际 `case_id`、`output_contract` 和案例元数据 |
| `/input/task.md` | 实际任务、图型、编辑和导出要求 |
| `/input/**` | 原始文本、CSV/JSON、PDF、已有 SVG 等事实材料；读取内容，不凭文件名猜答案 |
| `/app/work/setup_spec.json` | 模型根据实际材料填写的规格 |
| `/app/work` | 中间检查、PDF 重渲染检查图等 |
| `/app/output` | 最终图稿、来源映射、检查记录和 `result.json` |

已安装 Skill 的脚本路径为：

```text
/skills/weekly-skill/scripts/setup_workbench.py
```

不得在规格、映射或日志中写预制的正式案例答案、对照结果、平台分数或虚构运行记录。

## 3. 必须执行的流程

### 3.1 读实际输入，建立任务清单

1. 读取完整 `case.json`、`task.md`，列出 `output_contract` 的**每个原始字段名**。
2. 枚举并读取实际材料。PDF 用真实 PDF 文本抽取，不能假定存在预抽取答案层。
3. 区分任务要求与科学事实。纯布局/导出指令可引用 `task.md`；科研实体和数值应引用原始科研材料。
4. 若已有可编辑 SVG 且任务要求“在原图上修改”，优先 `edit`，不要重画后冒充保留原源文件。

### 3.2 建立逐字来源注册表

每个关键节点、边、里程碑、数据映射和编辑操作都引用 `sources[].id`：

```json
{
  "id": "S1",
  "file": "methods.pdf",
  "page": 3,
  "quote": "verbatim text copied from the selected page",
  "locator": {"lines": [8, 11]},
  "version": "<optional actual SHA-256>"
}
```

- `file` 必须位于 `/input` 内；文本/CSV/JSON/PDF 均读取真实字节并计算 SHA-256。
- `quote` 是所选页/行/JSON 字符串中的逐字片段；匹配仅规范化空白，不做语义近似匹配。
- `page` 为 1 起始页码；`locator.lines` 为 1 起始闭区间；JSON 字符串可用 `json_pointer`。
- 一处证据不足时可写 `source_ids: ["S1", "S2"]` 代替单个 `source`。
- 找不到原文、页码越界、声明哈希不符都会使结果 `partial`，不能仍写成已核验。
- 对科学关系存在两种解释时，不选择“看起来合理”的一种硬画；写入 `uncertainty`，必要时设置 `unjudgeable`。

### 3.3 写 apparatus 规格

```json
{
  "schema_version": "setup-workbench/2.0",
  "mode": "apparatus",
  "title": "<figure title>",
  "sources": [{"id": "S1", "file": "methods.md", "quote": "<verbatim evidence>"}],
  "components": [
    {
      "id": "pump1",
      "label": "<source-aligned display name>",
      "kind": "pump",
      "ports": [
        {"id": "in", "side": "left"},
        {"id": "out", "side": "right"}
      ],
      "source": "S1"
    }
  ],
  "links": [
    {
      "id": "feed1",
      "from": "pump1",
      "from_port": "out",
      "to": "reactor1",
      "to_port": "in",
      "flow": "material",
      "direction": "forward",
      "source": "S1"
    }
  ]
}
```

规则：

- 同类实体用稳定唯一 ID 区分；显示名忠实于材料。
- 连接必须落在**已声明的命名端口**，`flow ∈ material|energy|info`，`direction ∈ forward|bidirectional`。
- 端口可声明 `left/right/top/bottom`；`auto` 仅控制几何方位，不创造科学接口。
- 装置回路需在回边声明 `role: "recycle"`；其他非回流成环会报错。
- 不用孤立箭头表达未知连接，不让渲染器静默丢弃无效边；无效边会进入检查和不确定性。

### 3.4 写 route 规格

```json
{
  "schema_version": "setup-workbench/2.0",
  "mode": "route",
  "title": "<route title>",
  "sources": [{"id": "R1", "file": "protocol.txt", "quote": "<verbatim evidence>"}],
  "steps": [
    {"id": "prepare", "label": "<step>", "order": 1, "stage": "Preparation", "source": "R1"},
    {"id": "assay", "label": "<step>", "order": 2, "stage": "Assay", "source": "R1"}
  ],
  "step_links": [
    {"id": "e1", "from": "prepare", "to": "assay", "type": "sequence", "source": "R1"}
  ],
  "milestones": [
    {"id": "m1", "at": "assay", "label": "<source-bound milestone>", "source": "R1"}
  ]
}
```

- `order` 为正整数且唯一，由模型与正文逐条对齐；并行步骤也使用不同编号。
- 边型为 `sequence/branch/merge/recycle/waste`。除 `recycle` 外必须推进顺序；回流必须回到较早顺序。
- `waste` 的终点也必须是已声明、有来源的步骤/终端节点，不能指向虚构 ID。
- 阶段用文字和一致配色冗余编码；实际使用的边型自动生成图例，里程碑用菱形。

### 3.5 显式映射源数据，不凭颜色猜数值

可选 `data_mappings[]`：

```json
{
  "id": "flow-value",
  "target": "feed1",
  "channel": "edge_label",
  "name": "Flow",
  "value": 25,
  "unit": "mL/min",
  "source": "S2"
}
```

| channel | 用途与约束 |
|-|-|
| `label` | 向节点标签追加源值 |
| `edge_label` | 向边标签追加源值 |
| `node_color` | 用 `value` 表示源类别，并显式给 `color: "#RRGGBB"`；颜色不是数值大小 |
| `stroke_width` | 数值源值映射到线宽；必须给数值 `scale.domain_min/domain_max/min/max`，否则只记录源值并保持默认线宽 |

**值与单位必须出现在该数据映射自己引用的已核验 quote 中。** 仅仅引用一个真实文件但画上无关数值会失败。脚本不做未声明的单位换算或统计计算。

### 3.6 布局与可编辑源

```json
"layout": {
  "width": 12.0,
  "height": 7.5,
  "dpi": 300,
  "auto_expand": true,
  "node_width": 2.05,
  "node_height": 0.88,
  "rankdir": "LR",
  "splines": "ortho",
  "normalized": false,
  "positions": {"optional_node": {"x": 3.0, "y": 4.0}}
}
```

- 默认按拓扑层级从左到右布局，而不是把所有装置等距排在一条线上或把路线仅纵向罗列。`rankdir=LR/RL/TB/BT` 只改变几何方向，不反转科学流向。
- 同层节点使用确定性的重心排序减少分支/合流交叉；回流从自动层级中剔除，优先走节点外侧通道。分支/合流/废料仍保留真实拓扑。
- `splines=ortho` 默认从**实际命名端口**出发，以确定性可见网格 A* 避开非关联节点，并对弯折、已有边交叉和重叠计价；`polyline` 为端口间直线，`spline/curved` 为曲线弧，`true/false` 分别归一到 spline/polyline。这里是 Graphviz 风格的配置语义，不依赖 Graphviz、也不声称逐点一致。
- 可用 `positions` 指定画布坐标；`layout.normalized: true`（或单个位置的 `normalized`）使 x/y 为 0–1 比例。
- 检查节点边界、节点重叠、**实际文字像素边界**、节点内标签适配、画布溢出及未渲染边。`render_report.json` 另存每条边的真实端口、waypoints、样条模式、非关联节点交点和边交叉。
- 残余 `edge_crossing_review` / `edge_node_clearance` / `text_overlap_review` / `label_node_overlap_review` 是警告：必须打开预览复核，但不单独把内容、来源、导出均完整的案例降为 `partial`。未知端口、跳过边、文字溢出和低对比仍是错误。
- 默认文字按 WCAG 2.2 普通文字 **4.5:1** 对比阈值检查，不依赖大字例外；源数据把节点映射为深色时自动选白色/深色文字。线型、文字与颜色冗余编码，不能只靠颜色读图。
- `style.show_source_tags` 默认 `false`，避免证据 ID 挤占图面；完整逐字来源始终保存在 mapping/result 中。确实需要图内证据标签时可显式设为 `true`。
- SVG 保留真实 `<text>`、稳定元素 ID 和 `layer-component/port/link/step/milestone/legend` 等语义层。固定 SVG hashsalt、去除可变导出日期，并记录每次 SVG/PNG/PDF 的实际 SHA-256；同环境同输入跨进程重跑应保持字节一致。

### 3.7 已有 SVG 的来源保留编辑

`mode: "edit"` 示例：

```json
{
  "schema_version": "setup-workbench/2.0",
  "mode": "edit",
  "source_svg": "original.svg",
  "atomic": true,
  "sources": [{"id": "T1", "file": "task.md", "quote": "<verbatim requested edit>"}],
  "operations": [
    {"id": "o1", "op": "set_text", "target": "labelA", "expected": "Old", "value": "New", "source": "T1"},
    {"id": "o2", "op": "set_attribute", "target": "boxA", "name": "fill", "expected": "#eeeeee", "value": "#ddeeff", "source": "T1"},
    {"id": "o3", "op": "set_style", "target": "boxA", "name": "stroke", "value": "#112233", "source": "T1"},
    {"id": "o4", "op": "move", "target": "labelA", "dx": 5, "dy": -2, "source": "T1"}
  ]
}
```

- `target` 是原 SVG 中唯一 XML `id`；`expected` 防止基于过期版本误改。
- `atomic: true` 时任一前置条件失败即全部回滚。
- 保存源/输出 SHA-256、实际操作、保留 ID 检查和非目标 XML 直接内容检查。XML 格式化可变化，但不能谎称字节完全不变。
- `set_text` 对含多个/嵌套文本子节点的目标会拒绝，须指定唯一叶子文本，避免隐式重写整组。
- 当前不保证 Office/PPTX 原位编辑，也不隐式增删任意 SVG 子树；超出能力时明确 `partial`，不要改口称已保留来源。

### 3.8 每案例只运行一条主命令

```bash
python3 /skills/weekly-skill/scripts/setup_workbench.py run \
  --case /input/case.json \
  --task /input/task.md \
  --spec /app/work/setup_spec.json \
  --input-root /input \
  --work-dir /app/work \
  --out-dir /app/output
```

该命令依次执行：实际输入快照与哈希 → 来源匹配 → 结构/拓扑/数据校验 → 映射 → 布图与渲染或源保留编辑 → SVG/PNG/PDF 检查 → 契约组装。失败时也尽量保留已生成图稿并写诚实 `result.json`。

退出码：`0=success`、`3=partial`、`4=unjudgeable`、`2=failed`。非零退出后仍须读取 `/app/output/result.json`，不能仅凭退出码补写失败原因。

### 3.9 填全原始 output_contract

自动覆盖常见可编辑源、导出件、来源、映射、修改、检查和不确定性字段。案例特有字段放入：

```json
"contract_values": {
  "<exact output_contract key>": "<model-written, case-specific honest value>"
}
```

`case_id/status/sources/validation/export_checks/changes` 等计算字段由实际运行生成，不能用 `contract_values` 冒充。未映射字段仍保留原键、值为 `null`，列入 `output_contract_coverage.unmapped` 并使状态为 `partial`。

## 4. 输出与真实检查

| 文件 | 内容 |
|-|-|
| `setup.svg` | 新建分层可编辑 SVG，或保留未指定内容的编辑后 SVG |
| `setup.png` | 实际栅格导出；默认 300 dpi |
| `setup.pdf` | 实际 PDF；新建图由同一 Matplotlib 图导出 |
| `setup_spec.json` | 实际使用的规格快照 |
| `mapping.json` | 节点、端口、边、里程碑、数据值到逐字来源/哈希的映射 |
| `validation.json` | 来源、ID、端口、顺序、环、图例、布局、源保留等检查 |
| `render_report.json` | 实际坐标、命名端口、边 waypoints/交叉诊断、文字对比度、字体、跳过边、编辑操作、导出尝试与文件 SHA-256 |
| `export_checks.json` | XML 解析、文本清单、PNG 解码/非空/像素尺寸、PDF 打开/页尺寸/字体嵌入及 PDF 重渲染检查 |
| `source_manifest.json` | 实际输入文件与注册来源哈希 |
| `changes.json` | 实际变更、编辑操作、源保留结果与人工确认状态 |
| `result.json` | `case_id`、全部契约字段、状态、来源、不确定性、实际变更和检查 |

检查不是“文件存在即通过”：

- SVG 必须能 XML 解析、ID 唯一、有画布信息；新建图还必须有可编辑文本。
- PNG 必须解码、非空且尺寸符合声明；不能读取像素时不能称完整验证。
- PDF 用 `pdfinfo` 打开、`pdffonts` 检查实际嵌入字体，并在有 `pdftoppm` 时重渲染首页检查非空。
- 自动选择能覆盖实际文字的字体；缺字、导出转换失败均保留 SVG 并标 `partial`。新建矢量 PDF 要求实际字体嵌入；编辑模式若转换器产出**无字体对象的栅格 PDF**，但 PDF 可打开、首页重渲染非空且另附可编辑 SVG，则明确记录 raster-only 警告，不把“没有字体对象”误报为字体未嵌入失败。若 PDF 含实际未嵌入字体，仍为失败。

## 5. 模型最终复核（不可省略）

1. 打开实际 `setup.png`，同时查看 PDF 重渲染预览；检查箭头是否落在命名端口、正交段/曲线是否穿过节点、文字遮挡、图例、分支/合流、废料和回流，不只看 JSON。将 `edge_routes` 与图面逐一对应；警告项也必须人工复核。
2. 对照 `mapping.json` 逐条审问：这个实体/连接/步骤/数值是否真由该 quote 支持？方向是否由模型读对？
3. 对编辑任务比较源保留记录与任务范围，确认未把原子回滚写成已修改。
4. 读取 `result.json` 的全部原始契约字段；修复未映射、缺字、导出失败和布局错误后重跑同一命令。
5. 科学正确性由上述模型复核决定，不能从 `validation.pass` 或导出通过推断。

## 6. 异常分类与处置

| 情况 | 状态与处置 |
|-|-|
| 文件/字段缺失 | 保留缺失事实；能画其余部分则 `partial`，无法形成任务结果则 `failed` |
| 关系歧义、材料互相冲突 | 不擅自补边；说明冲突，无法可靠判断时 `unjudgeable` |
| quote/页码/行号/哈希不符 | `partial`；回到实际材料修正引用，不伪称来源通过 |
| 未知端口、重复 ID、非回流环、顺序倒置 | 明确检查项；无效边列入 `skipped_edges`，不静默成功 |
| 数值不在自己的 quote 中 | `partial`；回查源数据，不做无依据替换 |
| 文字/节点溢出、重叠 | 调整拓扑/画布/坐标后重跑；不以缩小到不可读作为唯一办法 |
| 字体缺失、PNG/PDF 失败 | 保留可编辑 SVG，记录真实错误并 `partial`；编辑模式的有效栅格 PDF 例外规则见上 |
| 编辑 expected 不匹配 | 原子回滚或按声明保留部分操作；清楚记录，禁止写成全部完成 |
| 工具/依赖异常 | `failed` 或保留图稿后的 `partial`，写实际异常类型和信息 |

## 7. 依赖与限制

- Python 3.8+；新建图需要 Matplotlib。
- PDF 来源抽取需要 `pypdf` 或 Poppler `pdftotext`。
- 完整导出检查需要 Pillow 与 Poppler `pdfinfo/pdffonts/pdftoppm`；缺失时不会声称完整通过。
- 外部 SVG 编辑后的 PNG/PDF 转换依次尝试 CairoSVG、Inkscape、rsvg-convert、ImageMagick；记录实际命令/返回码。没有可用转换器时仅保留 SVG 并 `partial`。
- 脚本只做确定性结构与文件检查；科研实体抽取、接口语义、流向、正文顺序、阶段划分和最终科学复核仍由模型完成。
- 复杂图可能仍需模型给显式坐标或拆图。不能用一份静态模板替代对实际材料的判断。

完整字段说明、最小可运行示意和维护自查见 `README.md`；本次采用的 Graphviz/Nature/W3C 公开方法、精确 URL、应用位置及 search-text-only 限制见 `REFERENCES.md`。
