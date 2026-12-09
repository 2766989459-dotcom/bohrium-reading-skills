---
name: weekly-skill
description: Biological mechanism and pathway diagram drawing. Extracts biological entities with gene/protein naming, canonical names and species, maps interaction verbs (activation, inhibition, phosphorylation, ubiquitination, binding, recruitment, transport) to distinct arrow endpoint styles, lays entities into compartment bands (membrane, cytoplasm, nucleus), encodes expression/confidence onto node color, and renders a layered editable SVG plus PNG/PDF exports, validating entity naming, relation semantics, compartment placement, cross-compartment transport and legend consistency. Use when mechanism text or pathway descriptions must become a correct, editable, re-exportable biological figure.
---

# 生物机制与通路图绘制 Skill

把机制描述/通路材料走通「读材料 → 定实体与关系 → 定区室布局与图例 → 出可编辑源文件与导出件」，产出**每个实体、每条边可回溯、语义可区分、可继续编辑**的生物机制图与通路图。三可检验点：**每个实体和每条边能回到输入材料或权威命名；图例/配色与图面自洽；他人能打开源文件改标签并重新导出**。

本 Skill 采用「确定性脚本绘图/校验 + 模型做科学判断」两层。

---

## 1. 适用与不适用

**适用**：生物机制图、信号通路图、通路拓扑图。

**不适用**：数值统计与统计分析结论、实验方案设计、论文写作与版式美化。

---

## 2. 输入与输出（运行时契约）

| 路径 | 含义 |
|-|-|
| `/input/case.json` | `case_id`、`output_contract`、机制材料（文字/表格/草图）路径 |
| `/input/task.md` | 图型、目标样式、导出参数 |
| `/input/*.md|.txt|.csv|.json|.pdf` | 事实底稿与数据表 |
| `/app/work` | 中间产物 |
| `/app/output` | 最终交付 |

最终交付：

- `/app/output/result.json`：`case_id` + `output_contract` **全部字段** + `status`、`sources`、`uncertainty`、`changes`；
- `/app/output/pathway.svg`：**分层可编辑源文件**（真实 `<text>`；`layer-compartment/entity/relation/legend` 分组）；
- `/app/output/pathway.png`、`pathway.pdf`：渲染预览与向量导出；
- `/app/output/pathway_spec.json` 与 `mapping.json`：实体/边清单与**实体—边→来源映射**。

---

## 3. 依赖

- Python 3.8+、`matplotlib`（运行时 scientific-python 自带）。
- 自带 `scripts/pathway_workbench.py`（`scaffold/render/validate/map` 四命令）。

---

## 4. 执行步骤

### 第 0 步：读输入与机制材料

```bash
cat /input/case.json && cat /input/task.md && ls /input
```

读实际文件；基因/蛋白、物种前缀、同义名按原文与权威命名处理。

### 第 1 步：脚手架（规格 schema）

```bash
python3 scripts/pathway_workbench.py scaffold --out /app/work/pathway.schema.json
```

### 第 2 步：定实体、关系、区室与数据编码（科学判断，模型做）

产出 `/app/work/pathway_spec.json`：

- `entities[]`：`id/label/canonical/aliases/species/kind/compartment/source`；`kind` ∈ gene|protein|complex|family|cell_type|other，**基因与蛋白区分开**（基因斜体、蛋白不斜体）；
- `relations[]`：`from/to/type/direction/source`；`type` ∈ activation|inhibition|phosphorylation|ubiquitination|binding|recruitment|transport，语义不同端点不同（激活=箭头、抑制=T 形、磷酸化/泛素化=带 P/Ub 标注）；
- `compartments[]`：`id/label/order`（膜→胞质→核），**受体画在膜、转录因子画在核**；
- `data_encoding[]`：`entity/metric/value/source`，表达量/置信度编码到节点颜色；
- `legend[]`：与实际箭头/颜色编码一致。

### 第 3 步：渲染（可编辑源文件 + 导出件）

```bash
python3 scripts/pathway_workbench.py render /app/work/pathway_spec.json --out-prefix /app/output/pathway
```

区室按 order 上下分层；反馈环/反向边自动画弧避免与前向边重叠。产出 `pathway.svg`（可编辑）+ `pathway.png`（300dpi）+ `pathway.pdf`（字体嵌入）。

### 第 4 步：校验 + 来源映射

```bash
python3 scripts/pathway_workbench.py validate /app/work/pathway_spec.json --out /app/work/validate.json
python3 scripts/pathway_workbench.py map /app/work/pathway_spec.json --out /app/output/mapping.json
```

处理 `entity_naming / compartment_placement / relation_semantics / translocation_semantics / data_encoding / legend_consistency`。跨区室但非 `transport` 的边会标为待复核（跨膜信号等真实情况需人工确认）。

### 第 5 步：组装交付

`result.json` 骨架（字段名以 `output_contract` 为准，下面示意）：

```json
{
  "case_id": "<来自 case.json>",
  "<output_contract 每个字段>": "...",
  "status": "success | partial | failed | unjudgeable",
  "sources": ["RTK→AKT(phosphorylation) ← fig3_para1", "AKT 表达量 2.3 ← table1"],
  "uncertainty": ["RTK→AKT 为跨膜磷酸化，非转运，已按原文保留并待确认"],
  "changes": ["FOXO1 由蛋白改为基因（斜体），依据 fig3_para4 命名"]
}
```

---

## 5. 异常处理

| 情况 | 处置 |
|-|-|
| 实体名歧义（同名基因/蛋白） | 标 `uncertainty`，按 `canonical/species` 归一 |
| 缺方向信息 / 关系语义不明 | 不臆造箭头方向，标待确认 |
| 区室错位 | 受体回膜、转录因子回核，`compartment_placement` 标出 |
| 数据与图示矛盾 | `data_encoding` 标出，改到一致 |
| 图面元素过多 | 简化/分图，保留源文件 |
| 导出失败 | 保留 `pathway.svg`，`partial` + 原因 |

---

## 6. 最小调用示例（示意）

> 以下为**示意输入输出，非正式案例结果**。

```bash
python3 scripts/pathway_workbench.py scaffold --out pathway.schema.json
python3 scripts/pathway_workbench.py render pathway_spec.json --out-prefix pathway
python3 scripts/pathway_workbench.py validate pathway_spec.json --out validate.json
python3 scripts/pathway_workbench.py map pathway_spec.json --out mapping.json
```

示意 `pathway_spec.json`（节选）：

```json
{"entities": [{"id": "akt", "label": "AKT", "canonical": "AKT1", "aliases": ["PKB"], "species": "Hs",
               "kind": "protein", "compartment": "cytoplasm", "source": "fig3_para2"}],
 "relations": [{"from": "rtk", "to": "akt", "type": "phosphorylation", "direction": "forward", "source": "fig3_para1"}]}
```

示意 `render` 输出：`pathway.svg`（含 `<text>AKT</text>` 与 `layer-compartment/entity/relation/legend` 图层）、`pathway.png`、`pathway.pdf`。

---

## 7. 自述局限（诚实边界）

- 实体/关系抽取、命名归一与区室判断由模型完成，脚本只做确定性绘图、分层 SVG、导出与结构校验；
- 区室内布局为等距排布，复杂拓扑（密集分支）需模型给坐标；
- 跨区室非 transport 边只提示待复核，不自动改写生物学含义；
- 数据编码只做颜色映射与来源校验，不重算表达量/显著性。