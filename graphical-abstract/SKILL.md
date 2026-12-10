---
name: weekly-skill
description: Editable scientific graphical abstract creation. Builds a single-page narrative with question, method, result and conclusion panels in a fixed reading order, each holding source-cited entities and relations plus a key-point text, maps core results to a colorblind-safe visual channel (color) with a legend/colorbar carrying the unit, and renders a layered editable SVG with real text plus PNG/PDF exports. Validates panel coverage, entity sources, relation validity, data-encoding completeness (channel/value/unit/source), palette safety and legend consistency, so the same material yields a structurally reproducible figure traceable to the source.
---

# 制作可编辑的科研图形摘要 Skill

把研究描述/实验记录走通「读材料 → 定问题/方法/结果/结论 → 定实体关系与数据编码 → 出可编辑源文件与导出件」，产出**单页自洽、每个实体/关系/数值可回溯、可复现、可继续编辑**的图形摘要。三可检验点：**每个实体、关系与数值能追到来源材料；同一输入稳定复现结构一致的图稿；交付可编辑源文件而非位图**。

本 Skill 采用「确定性脚本绘图/校验 + 模型做科学判断」两层。

---

## 1. 适用与不适用

**适用**：论文、基金申请、成果汇报的单页图形摘要。

**不适用**：论文正文写作、统计分析与实验方案设计。

---

## 2. 输入与输出（运行时契约）

| 路径 | 含义 |
|-|-|
| `/input/case.json` | `case_id`、`output_contract`、研究描述/实验记录路径、目标尺寸与期刊约束 |
| `/input/task.md` | 图型、目标样式、导出参数 |
| `/input/*.md|.txt|.csv|.json|.pdf` | 事实底稿与数据 |
| `/app/work` | 中间产物 |
| `/app/output` | 最终交付 |

最终交付：

- `/app/output/result.json`：`case_id` + `output_contract` **全部字段** + `status`、`sources`、`uncertainty`、`changes`；
- `/app/output/abstract.svg`：**分层可编辑源文件**（真实 `<text>`；`layer-panel/entity/relation/legend` 分组）；
- `/app/output/abstract.png`、`abstract.pdf`：渲染预览与向量导出；
- `/app/output/abstract_spec.json` 与 `mapping.json`：面板—实体—关系—编码清单与**来源映射**。

---

## 3. 依赖

- Python 3.8+、`matplotlib`（运行时 scientific-python 自带）。
- 自带 `scripts/abstract_workbench.py`（`scaffold/render/validate/map` 四命令）。

---

## 4. 执行步骤

### 第 0 步：读输入与材料

```bash
cat /input/case.json && cat /input/task.md && ls /input
```

读实际文件；不依据领域标签臆造实体或数值。

### 第 1 步：脚手架（规格 schema）

```bash
python3 scripts/abstract_workbench.py scaffold --out /app/work/abstract.schema.json
```

### 第 2 步：定面板—要点映射、实体关系与数据编码（科学判断，模型做）

产出 `/app/work/abstract_spec.json`：

- `panels[]`：`role` ∈ question|method|result|conclusion，`order` 固定阅读顺序，`text` 为要点，`source` 逐条引用；
- `entities[]`：`id/label/kind/source`，`kind` ∈ molecule|cell|tissue|material|device|sample|other，层级不混用；
- `relations[]`：`from/to/type/source`，方向与因果照抄材料；
- `data_encoding[]`：`entity/channel/value/unit/source/palette`，`channel` ∈ color|length|area|brightness，`palette` 用色觉安全（viridis/cividis/magma/okabe-ito）；
- `legend[]`：视觉通道→含义→单位，与编码一一对应。

**只把「必须上图」的信息放进面板，其余进图注；数字必须能在来源找到。**

### 第 3 步：渲染（可编辑源文件 + 导出件）

```bash
python3 scripts/abstract_workbench.py render /app/work/abstract_spec.json --out-prefix /app/output/abstract
```

单页 2×2 面板按「问题→方法→结果→结论」顺序排布，color 通道映射到色觉安全色阶并输出色标（含单位）。产出 `abstract.svg`（可编辑）+ `abstract.png`（300dpi）+ `abstract.pdf`（字体嵌入）。

### 第 4 步：校验 + 来源映射

```bash
python3 scripts/abstract_workbench.py validate /app/work/abstract_spec.json --out /app/work/validate.json
python3 scripts/abstract_workbench.py map /app/work/abstract_spec.json --out /app/output/mapping.json
```

处理 `panel_coverage / entity_sources / relation_validity / data_encoding / palette_safety / legend_consistency`。

### 第 5 步：组装交付

`result.json` 骨架（字段名以 `output_contract` 为准，下面示意）：

```json
{
  "case_id": "<来自 case.json>",
  "<output_contract 每个字段>": "...",
  "status": "success | partial | failed | unjudgeable",
  "sources": ["Kinase X 表达量 4.0 fold ← fig2", "结论「治疗靶点」← abstract_para4"],
  "uncertainty": ["图注里 60% 抑制的显著性未在材料中写明，已按文字保留并待确认"],
  "changes": ["结果面板数值 1.0 与 fig2 对齐；色阶单位补 fold"]
}
```

---

## 5. 异常处理

| 情况 | 处置 |
|-|-|
| 材料缺关键数值/单位 | `data_encoding` 标出，不补造数字 |
| 实体歧义 / 层级错位 | 标 `uncertainty`，`kind` 归一到材料描述 |
| 文字溢出 / 画布超限 | 缩短要点或调 `layout` 尺寸，保留源文件 |
| 字体缺失 / 中文变方框 | `font-discovery` 回退可用字体 |
| 导出失败 | 保留 `abstract.svg`，`partial` + 原因 |

---

## 6. 最小调用示例（示意）

> 以下为**示意输入输出，非正式案例结果**。

```bash
python3 scripts/abstract_workbench.py scaffold --out abstract.schema.json
python3 scripts/abstract_workbench.py render abstract_spec.json --out-prefix abstract
python3 scripts/abstract_workbench.py validate abstract_spec.json --out validate.json
python3 scripts/abstract_workbench.py map abstract_spec.json --out mapping.json
```

示意 `abstract_spec.json`（节选）：

```json
{"panels": [{"id": "p1", "role": "question", "order": 1, "title": "Question",
             "text": "Does kinase X drive tumor growth?", "source": "abstract_para1",
             "entities": [{"id": "q1", "label": "Kinase X", "kind": "molecule", "source": "abstract_para1"}]}],
 "data_encoding": [{"entity": "q1", "channel": "color", "value": 4.0, "unit": "fold", "source": "fig2", "palette": "viridis"}]}
```

示意 `render` 输出：`abstract.svg`（含 `<text>Kinase X</text>` 与 `layer-panel/entity/relation/legend` 图层）、`abstract.png`、`abstract.pdf`。

---

## 7. 自述局限（诚实边界）

- 问题/方法/结果/结论抽取、实体层级与数据含义由模型判断，脚本只做确定性绘图、分层 SVG、导出与结构校验；
- 确定性渲染当前覆盖 `color` 视觉通道；`length/area/brightness` 由模型通过实体尺寸字段表达，校验仍检查其完整性；
- 面板内实体为等距排布，复杂空间关系需模型给坐标；
- 可编辑性以 SVG 真实 `<text>` 与分组 id 保证，PDF 字体嵌入依赖运行时字体。