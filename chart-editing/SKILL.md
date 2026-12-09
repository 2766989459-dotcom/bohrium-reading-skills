---
name: weekly-skill
description: Source-bound scientific chart generation and SVG editing for bar, line, scatter, boxplot and heatmap tasks. Reads actual CSV/JSON cells, preserves numeric fidelity with per-mark geometry/error/color audits, verifies axes/scales/legends/fonts, exports genuinely editable vector SVG plus inspected PNG/PDF, performs atomic source-preserving SVG edits, and emits all Harbor output_contract fields with honest success/partial/failed/unjudgeable status.
---

# 科研数据图表生成与编辑 Skill

将**实际 CSV/JSON 单元格**变成可复核、可编辑的科研图表，或对已有 SVG 做保留未指定内容的精确编辑。模型负责科研语义；`chart_workbench.py` 负责真实数据读取、确定性绘图、逐图元数值核查、导出检查与 Harbor 结果组装。

**文件生成或 `validation.pass` 不等于科学正确。** 最后必须由模型对照实际材料与真实 PNG/PDF 预览检查变量选择、实体命名、单位、图例、误差线含义和任务符合性。

## 1. 适用与边界

适用：柱状图、折线图、散点图、箱线图、热图；线性/对数/symlog 坐标；对称/非对称误差线；系列配色与数值色阶；显著性标记的来源校验；SVG 文本/样式/位置编辑。

不自动选择统计方法，不计算显著性，不猜 SEM/SD/CI，不补空值，不隐式换算单位，不依据文件名或领域标签补造数据。当前不保证 XLSX、Office/PPTX 保真原位编辑或任意多面板自动排版；遇到这些要求须明确限制，必要时 `partial`。

## 2. Harbor 输入与输出

| 路径 | 用途 |
|-|-|
| `/input/case.json` | 实际 `case_id`、`output_contract` 与案例元数据 |
| `/input/task.md` | 实际图型、编辑、尺寸和导出要求 |
| `/input/**` | 原始 CSV/JSON、文本、PDF、已有 SVG；必须读内容 |
| `/app/work/chart_spec.json` | 模型按实际材料写的规格 |
| `/app/work` | 中间文件及 `chart_pdf_rendercheck.png` |
| `/app/output` | 图稿、数据快照、映射、检查、变更和 `result.json` |

已安装脚本：`/skills/weekly-skill/scripts/chart_workbench.py`。先读 `environment/resources.yaml` 和实际可用工具；不要假定作者本机路径。

最终标准文件：

- `chart.svg`：真实 `<text>`、唯一稳定 ID、`layer-series/axis/legend/title` 等语义层；新建图不得嵌入栅格 `<image>`。
- `chart.png`、`chart.pdf`：由同一张新建图实际导出；编辑图则由真实编辑后 SVG 转换。
- `chart_spec.json`：输入规格快照；`resolved_data.json`：实际用于绘图的单元格值与定位。
- `mapping.json`：每个柱/点/单元格/箱线汇总到文件哈希、列、记录、CSV 行或 JSON Pointer，以及渲染后实测核查。
- `validation.json`、`render_report.json`、`export_checks.json`、`source_manifest.json`、`changes.json`。
- `result.json`：实际 `case_id`、原始 `output_contract` 的**全部原键**、状态、来源、不确定性、实际变更与检查。

## 3. 必须执行的流程

### 3.1 读实际输入并列任务清单

1. 完整读取 `case.json`、`task.md`，先抄下 `output_contract` 的每个原始字段名。
2. 枚举并读取实际材料；PDF 用真实抽取，不能假定预抽取答案层。
3. 核对图型、目标变量、行筛选、单位/量级、误差含义、样本量、显著性、图例、尺寸、DPI、背景与色彩模式。
4. 已有 SVG 且要求“在原图上改”时使用 `mode:"edit"`，不要重画后声称保留原文件。
5. 尽早保存可读的规格和部分结果；不得把未知事实写成“已人工确认”。

### 3.2 区分数据引用与文字证据

**数据引用**直接指向 CSV/JSON，是绘制数值的唯一权威：

```json
{"file":"table.csv", "column":"control_mean", "rows":[1,2,3]}
```

- CSV 的 `rows` 是**不含表头的一起始数据记录序号**；`mapping.json` 另记实际 `csv_line`。
- JSON 数组对象：`{"file":"data.json","json_pointer":"/records","column":"mean","rows":"all"}`。
- JSON 标量数组：`{"file":"data.json","json_pointer":"/control","rows":"all"}`，不要再给 `column`。
- 可用整数、整数数组、`"1-3"` 或 `"all"`；越界、重复、缺列、空值、NaN/Inf 都报错，不插值。
- 可选 `values/x/y/errors/categories` 仅用于核对复制是否一致；脚本始终用源单元格覆盖它们。不一致时图仍按源值画，但状态为 `partial`。

**文字证据注册表**用于单位、误差含义、样本量、显著性和编辑指令：

```json
"sources":[{"id":"M1", "file":"methods.pdf", "page":3,
            "quote":"<该页逐字片段>", "version":"<可选实际 SHA-256>"}]
```

引用字段名是 `evidence_source`，不要与系列的数据 `source` 混淆。文本支持 `locator.lines:[start,end]`，JSON 字符串支持 `json_pointer`；匹配只规范化空白。页码/行号越界、quote 或声明哈希不符均不能称已验证。

单位必须出现在对应轴自己的 quote 中；误差类型必须出现在该系列的证据 quote 中；`sample_size.n` 和显著性级别也必须能在各自 quote 中找到。

### 3.3 各图型的最小规格

通用字段：

```json
{
 "schema_version":"chart-workbench/2.0", "mode":"chart", "chart_type":"bar",
 "title":"<figure title>", "sources":[],
 "style":{"width":7.0,"height":4.8,"dpi":300,"font_size":9,
          "font_family":null,"png_color_mode":"RGB","transparent":false,
          "x_tick_rotation":"auto"},
 "x_axis":{"label":"Time","unit":"h","scale":"linear","evidence_source":"M1"},
 "y_axis":{"label":"Response","unit":"a.u.","scale":"linear","evidence_source":"M1"},
 "contract_values":{}, "uncertainty":[], "blocking_uncertainty":[],
 "human_confirmation":"not provided"
}
```

轴 `scale` 为 `linear/log/symlog`，可选 `min/max`；symlog 可给正数 `linthresh`。线性轴默认关闭偏移量和自动科学计数，避免隐藏量级。对数轴拒绝非正值及跨越零的误差下限；零基线柱状图不伪装成合理 log-bar，应改用点/线图或说明设计限制。

**bar / line**

```json
"category_source":{"file":"table.csv","column":"time","rows":"1-3"},
"series":[{"id":"control","name":"Control","color":"#0072B2",
           "source":{"file":"table.csv","column":"control_mean","rows":"1-3"},
           "error_source":{"file":"table.csv","column":"control_sem","rows":"1-3"},
           "error_type":"SEM","evidence_source":"M1"}],
"sample_size":{"n":3,"evidence_source":"M1"},
"legend":["Control"]
```

折线图全为数值的 category 按真实数值距离编码；否则按等距类别编码。显著性仅在材料明确给出时添加：

```json
"significance":[{"categories":["0","2"],"level":"*","evidence_source":"M1"}]
```

**scatter**

```json
"series":[{"id":"cohort","name":"Cohort A",
           "x_source":{"file":"data.json","json_pointer":"/records","column":"x","rows":"all"},
           "y_source":{"file":"data.json","json_pointer":"/records","column":"y","rows":"all"},
           "lower_error_source":{"file":"data.json","json_pointer":"/records","column":"lo","rows":"all"},
           "upper_error_source":{"file":"data.json","json_pointer":"/records","column":"hi","rows":"all"},
           "error_type":"SD","evidence_source":"M1"}]
```

数值点色可选 `color_source` 和 `color_scale:{label,unit,cmap,scale,vmin,vmax,evidence_source}`。色阶与系列分组分开表达；数值色点的系列图例使用中性色，避免把某一色阶端点误当系列固定色。

**boxplot**

```json
"distributions":[{"id":"control","label":"Control",
                  "source":{"file":"data.json","json_pointer":"/control","rows":"all"}}]
```

每个原始观测都进入反向索引；箱线图的 Q1/中位数/Q3 与 Matplotlib 实际图元核对。这里只核查描述性绘图，不判断统计方法是否适用。

**heatmap**

```json
"matrix_source":{"file":"matrix.csv","columns":["geneA","geneB"],"rows":"all"},
"row_label_source":{"file":"matrix.csv","column":"sample","rows":"all"},
"color_scale":{"label":"Expression","unit":"a.u.","scale":"log",
               "cmap":"viridis","vmin":1,"vmax":1000,"evidence_source":"M1"}
```

列名直接来自实际源列；矩阵形状必须匹配。每格使用独立矢量 Rectangle 和稳定 ID，不用不可编辑的栅格 `imshow`；逐格检查位置及 RGBA 与声明 cmap/norm 一致。

### 3.4 图例、颜色和样式规则

- 系列 ID 唯一且只含安全字符；名称非空、唯一；颜色使用 `#RRGGBB`，缺省采用固定色盲友好调色板。
- 多系列必须有图例；声明的 `legend` 标签与顺序必须和系列完全一致，渲染器始终用真实系列名生成图例。
- 多系列若同色，必须用不同 marker/linestyle 冗余编码；脚本核查实际 artist RGB 和实际图例顺序。
- `style` 可复用字号、线宽、尺寸、DPI 和背景等设置；系列的 `marker/linestyle/marker_size` 在对应系列中声明。长刻度标签自动旋转，也可显式 `x_tick_rotation`。
- 自动记录字体选择与实际缺字；中文缺字、文字越界、相邻刻度重叠会阻止 `success`，需调整字体/尺寸/标签后重跑。

### 3.5 已有 SVG 的来源保留编辑

```json
{
 "schema_version":"chart-workbench/2.0", "mode":"edit",
 "source_svg":"original.svg", "atomic":true,
 "sources":[{"id":"T1","file":"task.md","quote":"<逐字编辑要求>"}],
 "operations":[
  {"id":"o1","op":"set_text","target":"labelA","expected":"Old","value":"New","evidence_source":"T1"},
  {"id":"o2","op":"set_style","target":"barA","name":"fill","value":"#D55E00","evidence_source":"T1"},
  {"id":"o3","op":"move","target":"labelA","dx":5,"dy":-2,"evidence_source":"T1"}
 ]
}
```

支持 `set_text/set_attribute/set_style/move`。`target` 必须是唯一 XML `id`；`expected` 防止过期编辑；`atomic:true` 时任一失败全部回滚。保存前后 SHA-256、ID 清单、非目标 XML 直接内容指纹和实际操作。XML 格式化可变化，不声称字节不变。

数值几何属性（如 `d/width/height/x/y/points`）不能靠普通属性编辑冒充数据重绑定；数值变化必须回 `chart` 模式从实际单元格重画。嵌套多文本、任意子树增删和 Office 保真编辑不在保证范围内。

### 3.6 每案例只运行一条主命令

```bash
python3 /skills/weekly-skill/scripts/chart_workbench.py run \
  --case /input/case.json --task /input/task.md \
  --spec /app/work/chart_spec.json --input-root /input \
  --work-dir /app/work --out-dir /app/output
```

主命令完成：case/task/输入哈希 → 实际 CSV/JSON 解析 → 文字来源核验 → 结构/标注/比例检查 → 渲染或源保留编辑 → 逐图元原生坐标/误差端点/颜色核查 → SVG/PNG/PDF 真实检查 → 契约组装。

退出码：`0=success`、`3=partial`、`4=unjudgeable`、`2=failed`。非零后仍读取 `/app/output/result.json` 和已有图稿；不要仅凭退出码编造原因。

### 3.7 填全原始 output_contract

通用字段自动映射；案例特有字段由模型根据真实结果填：

```json
"contract_values":{"<exact output_contract key>":"<honest case-specific value>"}
```

`case_id/status/main_result/artifacts/sources/uncertainty/changes/validation/export_checks` 等计算字段不能用它覆盖。未映射字段保留原键、值为 `null`，列入 `output_contract_coverage.unmapped` 并使结果不能为 `success`。

## 4. 真实检查与模型终审

脚本不是“文件存在即通过”：

- SVG：XML 解析、唯一 ID、真实文本、语义层、画布、无栅格 image；柱/热图单元格另带 `data-source-*` 属性。
- 数值：比较源单元格与实际 artist 的原生数据坐标；柱高/基线、点 x/y、误差上下端、热图格位置/RGBA、箱线 Q1/中位数/Q3 均记录期望值、实测值和容差。
- PNG：真实解码、非空像素、精确尺寸、DPI 元数据和 RGB/RGBA 模式；透明 PNG 要求 RGBA。
- PDF：`pdfinfo` 打开与页尺寸、`pdffonts` 实际嵌入字体、`pdftoppm` 首页重渲染后再解码检查非空。工具缺失或检查不完整不得称完整通过。

模型必须：

1. 实际打开 `/app/output/chart.png` 与 `/app/work/chart_pdf_rendercheck.png`，核查遮挡、错配、乱码、比例、色阶、图例和标注。
2. 沿 `mapping.json` 抽查关键图元及反向索引，确认列/记录选择正确；quote 真实存在不证明变量语义选择正确。
3. 编辑任务检查 `source_preservation` 和 `applied_changes`，回滚不能写成已修改。
4. 逐项读取 `result.json` 原始契约字段；修复可修复问题后用同一命令重跑。

## 5. 异常分类

| 情况 | 状态与处置 |
|-|-|
| 缺列、空值、非有限数、行越界、形状不符、非法 log 域 | 不补值、不静默省略；无主图则 `failed` |
| 复制值与源单元格不符 | 按源值出图，明确 mismatch，`partial` |
| 单位/误差/样本量/显著性缺证据或 quote 不符 | 可保留按源数据生成的图，`partial`，不猜含义 |
| 科学材料冲突或无法判断 | `unjudgeable` + 具体原因，与软件失败分开 |
| 字体缺字、文字越界/重叠、图例/颜色错配 | 修正后重跑；未修复则 `partial` |
| SVG 已生成但 PNG/PDF/字体检查失败 | 保留 SVG 和实际错误，`partial` |
| 缺 case/task/spec 或渲染前无可用主结果 | 尽量写全契约的 `failed` 结果 |
| 编辑 expected 不匹配 | 原子回滚或明确部分应用，不能写成全部完成 |

`uncertainty` 记录非阻塞限制；`blocking_uncertainty` 会阻止 `success`。`human_confirmation` 缺省为 `not provided`。

## 6. 依赖与调试

Python 3.8+；新建图需 Matplotlib/NumPy；PNG 转换和像素检查需 Pillow；完整 PDF 检查需 Poppler `pdfinfo/pdffonts/pdftoppm`。外部 SVG 转换依次尝试 CairoSVG、Inkscape、rsvg-convert、ImageMagick，并记录实际命令和返回码；转换器缺失不会伪造预览。

调试命令：`scaffold`、`validate`、`map`、`render`、`edit`、`check-exports`。例如：

```bash
python3 /skills/weekly-skill/scripts/chart_workbench.py scaffold --chart-type bar --out /app/work/chart.schema.json
python3 /skills/weekly-skill/scripts/chart_workbench.py check-exports \
  --prefix /app/output/chart --report /app/output/render_report.json \
  --work-dir /app/work --generated --out /app/work/recheck.json
```

完整合成示例、字段说明、测试和限制见 `README.md`；合成回归为 `tests/test_workbench.py`。