# weekly-skill：科研数据图表生成与编辑 Skill

围绕「科研数据图表生成与编辑」（challenge-1bd90d8a）开发的、可被 Agent 调用的绘图 Skill。它把源数据表走通「读源数据 → 出图 → 调样式 → 校验标注 → 交付可编辑文件」，产出**数值与源数据逐项一致、标注正确、可编辑可投稿**的图表。

---

## 1. 文件与作用

| 文件 | 作用 |
|-|-|
| `SKILL.md` | Skill 本体：运行时 I/O、五步流程、规格 schema、最小示例 |
| `scripts/chart_workbench.py` | `scaffold`（schema）、`render`（SVG/PNG/PDF）、`map`（图元→源数据）、`validate` |
| `README.md` | 本说明：方法、依赖、限制、自查 |

---

## 2. 方法概述

1. **数据→图元映射（写得准）**——模型建 `chart_spec`，每个系列带 `source={file,column,rows}`；`validate` 强制系列有来源、数值非空、轴标签与单位齐全。
2. **源数据关联（可回溯）**——`map` 产出「图元→源数据字段/行」清单，支持从柱/点回到源表、从源表定位图元。
3. **标注校验（审稿硬伤）**——`validate` 核对误差线含义、样本量、图例与系列名对齐、数据分类。
4. **可编辑源文件 + 导出（投得出去）**——`render` 用 matplotlib 输出分层可编辑 SVG（真实 `<text>`）+ PNG（300dpi）+ PDF（字体嵌入）。

---

## 3. 依赖

- Python 3.8+，`matplotlib`、`numpy`（运行时 scientific-python 提供）。

---

## 4. 调用方式

```bash
python3 scripts/chart_workbench.py scaffold --out chart.schema.json
python3 scripts/chart_workbench.py render chart_spec.json --out-prefix chart
python3 scripts/chart_workbench.py map chart_spec.json --out mapping.json
python3 scripts/chart_workbench.py validate chart_spec.json --data data.json --out validate.json
```

完整运行时流程见 `SKILL.md` 第 4 节。

---

## 5. 最小调用示例（示意）

> 以下为**示意输入输出，非正式案例结果**。

示意 `chart_spec.json`（节选）：

```json
{"chart_type": "bar",
 "series": [{"name": "Treatment", "values": [1.5, 2.8, 4.6], "errors": [0.2, 0.3, 0.4],
             "error_type": "sem", "source": {"file": "table1.csv", "column": "trt", "rows": "2-4"}}],
 "x_axis": {"label": "Time", "unit": "h"}, "y_axis": {"label": "Relative mRNA", "unit": "a.u."}}
```

示意 `render` 输出：`chart.svg`（含真实 `<text>` 与 `layer-series/axis/legend/title` 分组）、`chart.png`、`chart.pdf`。

示意 `validate.json`（节选）：

```json
{"pass": true,
 "checks": [{"name": "series_sources", "pass": true},
            {"name": "value_integrity", "pass": true},
            {"name": "axis_labels", "pass": true},
            {"name": "error_type", "pass": true},
            {"name": "sample_size", "pass": true}]}
```

---

## 6. 限制与自查清单

**已知限制（诚实声明）**

- 数据到图元的语义判断（哪列是均值/误差/分组）由模型完成，脚本只做确定性绘图、映射记录与结构校验；
- 校验不重算统计显著性，只查标注是否齐全、误差线含义与样本量是否给出；
- 热图/箱线图的逐点行号映射可扩展，当前以整表引用为主；
- 可编辑性以 SVG 真实 `<text>` 与分组 id 保证，PDF 字体嵌入依赖运行时字体。

**提交前自查**

1. `result.json` 是否含 `case_id` 与 `output_contract` 全部字段；
2. 是否交付 `chart.svg` + `chart.png` + `chart.pdf`；
3. 每个系列是否有来源（列/行）；轴标签、单位、量级是否照抄源数据；
4. 误差线含义与样本量是否标注；图例是否与系列名、数目一致；
5. 未编造数值、单位、显著性结论、测试成绩或运行日志。