---
name: weekly-skill
description: Scientific data-chart generation and editing (bar, line, scatter, boxplot, heatmap). Builds a source-cited chart spec, renders an editable SVG with real text plus PNG/PDF exports via matplotlib, produces a glyph-to-source-data mapping so every bar/point/color traces back to a column and row, and validates series sources, numeric value integrity, axis labels and units, error-bar meaning, sample size, and legend-to-series consistency. Use when source data tables must become correct, editable, submittable charts without invented numbers, mismatched legends, or wrong axis units.
---

# 科研数据图表生成与编辑 Skill

把源数据表（CSV/JSON/统计结果）走通「读源数据 → 出图 → 调样式 → 校验标注 → 交付可编辑文件」，产出**数值与源数据逐项一致、标注正确、可编辑可投稿**的柱状图/折线图/散点图/箱线图/热图。三可检验点：**每个图元能回到源数据字段；标注与图例与数据一致；交付物可编辑、可复核、可直接投稿**。

本 Skill 采用「确定性脚本绘图/映射/校验 + 模型做科学判断」两层。

---

## 1. 适用与不适用

**适用**：数据图表生成、样式调整、标注校验、源数据关联、可编辑源文件与导出。

**不适用**：统计方法本身的选择与显著性计算是否成立；实验方案与路线设计。

---

## 2. 输入与输出（运行时契约）

| 路径 | 含义 |
|-|-|
| `/input/case.json` | `case_id`、`output_contract`、源数据表（CSV/JSON）路径、图型与期刊/模板约束 |
| `/input/task.md` | 图型、目标样式、导出参数 |
| `/input/*.csv|.json|.xlsx|.md` | 数据表与图注 |
| `/app/work` | 中间产物 |
| `/app/output` | 最终交付 |

最终交付：

- `/app/output/result.json`：`case_id` + `output_contract` **全部字段** + `status`、`sources`、`uncertainty`、`changes`；
- `/app/output/chart.svg`：**可编辑矢量源文件**（真实 `<text>`、`layer-series/axis/legend/title` 分组）；
- `/app/output/chart.png`、`chart.pdf`：渲染预览与向量导出；
- `/app/output/chart_spec.json` 与 `mapping.json`：图表规格与**图元→源数据字段/行映射**。

---

## 3. 依赖

- Python 3.8+、`matplotlib`、`numpy`（运行时 scientific-python 自带）。
- 自带 `scripts/chart_workbench.py`（`scaffold/render/map/validate` 四命令）。

---

## 4. 执行步骤

### 第 0 步：读输入与源数据

```bash
cat /input/case.json && cat /input/task.md && ls /input
```

读实际数据文件；不依据领域标签臆造数值。CSV 用 `scientific-python` 读入，确认列名、单位与行号。

### 第 1 步：脚手架（规格 schema）

```bash
python3 scripts/chart_workbench.py scaffold --out /app/work/chart.schema.json
```

### 第 2 步：建图表规格（数据→图元映射，模型做）

产出 `/app/work/chart_spec.json`：

- `chart_type`：bar|line|scatter|boxplot|heatmap；
- `series[]`：`name/values/errors/error_type/source`，`source={file,column,rows}` 指向源数据表的具体列与行；
- `x_axis/y_axis`：`label/unit/source`，单位与量级照抄源数据；
- `significance[]`、`sample_size`：显著性标记含义与样本量，须有来源；
- `legend[]`：与 `series` 名称、数目严格一致。

**每根柱、每个点、每块色块都要能回到源数据的某一列某一行。**

### 第 3 步：渲染（可编辑源文件 + 导出件）

```bash
python3 scripts/chart_workbench.py render /app/work/chart_spec.json --out-prefix /app/output/chart
```

产出 `chart.svg`（可编辑、文字可选）+ `chart.png`（300dpi）+ `chart.pdf`（字体嵌入）。

### 第 4 步：源数据关联 + 校验

```bash
python3 scripts/chart_workbench.py map /app/work/chart_spec.json --out /app/output/mapping.json
python3 scripts/chart_workbench.py validate /app/work/chart_spec.json --data /app/work/data.json --out /app/work/validate.json
```

处理 `chart_type / series_sources / value_integrity / error_type / sample_size / axis_labels / legend_consistency / data_categories`。渲染 PNG 预览核查遮挡、错位、乱码。

### 第 5 步：组装交付

`result.json` 骨架（字段名以 `output_contract` 为准，下面示意）：

```json
{
  "case_id": "<来自 case.json>",
  "<output_contract 每个字段>": "...",
  "status": "success | partial | failed | unjudgeable",
  "sources": ["Treatment 12h=4.6 ← table1.csv trt 行4", "y 轴单位 a.u. ← table1.csv header"],
  "uncertainty": ["误差线含义按方法段判为 SEM，未在表内写明，请确认"],
  "changes": ["图例项与系列名对齐；x 轴单位补 h"]
}
```

---

## 5. 异常处理

| 情况 | 处置 |
|-|-|
| 数据缺列 / 空值 | `value_integrity` 标出，不补造数值 |
| 量级异常（如单位差 1000 倍） | 标 `uncertainty`，交作者确认 |
| 误差线无含义 / 无样本量 | `error_type/sample_size` 标出 |
| 标签过长 / 中文乱码 | 换字体或旋转标签，用 `font-discovery` 回退 |
| 导出失败 | 保留 `chart.svg` 源文件，`partial` + 原因 |

---

## 6. 最小调用示例（示意）

> 以下为**示意输入输出，非正式案例结果**。

```bash
python3 scripts/chart_workbench.py scaffold --out chart.schema.json
python3 scripts/chart_workbench.py render chart_spec.json --out-prefix chart
python3 scripts/chart_workbench.py map chart_spec.json --out mapping.json
python3 scripts/chart_workbench.py validate chart_spec.json --data data.json --out validate.json
```

示意 `chart_spec.json`（节选）：

```json
{"chart_type": "bar",
 "series": [{"name": "Treatment", "values": [1.5, 2.8, 4.6], "errors": [0.2, 0.3, 0.4],
             "error_type": "sem", "source": {"file": "table1.csv", "column": "trt", "rows": "2-4"}}],
 "x_axis": {"label": "Time", "unit": "h"}, "y_axis": {"label": "Relative mRNA", "unit": "a.u."}}
```

示意 `mapping.json`（节选）：

```json
{"mapping": [{"series": "Treatment", "category": "12h", "value": 4.6,
             "source_file": "table1.csv", "source_column": "trt", "source_rows": "2-4"}]}
```

---

## 7. 自述局限（诚实边界）

- 数据到图元的语义（哪列是均值/误差/分组）由模型判断，脚本只做确定性绘图、映射记录与结构校验；
- 校验对「数值是否非空、单位/误差/样本量是否标注、图例是否对齐」做结构化检查，不重算统计显著性；
- 热图/箱线图的数据来源以整表引用，逐点行号映射由 `map` 输出可扩展；
- 可编辑性以 SVG 真实 `<text>` 与分组 id 保证，PDF 字体嵌入依赖运行时字体。