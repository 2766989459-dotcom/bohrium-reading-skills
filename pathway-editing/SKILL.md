---
name: weekly-skill
description: Biological mechanism and pathway diagram generation and source-preserving editing. Reads actual mechanism text, figure03 and source data; extracts canonical biological entities, gene/protein kinds, aliases, species, compartments and evidence-strength-labeled relations; renders layered editable SVG with real text, dynamic relation legends, transport/feedback semantics and a unit-bearing data colorbar plus PNG/PDF; validates entity/relation/compartment/data/legend consistency; and applies reasoned edits to the JSON spec without losing source mappings or edit history. Use when biological mechanism material must become a correct, editable, re-exportable pathway figure.
---

# 生物机制与通路图绘制 Skill（2.0）

将机制描述、原始 figure03 和数据表转换为**实体正确、关系语义明确、区室合理、数据可追溯、可编辑并可重新导出**的生物机制图/通路图。评价对象是图面科学内容和证据链，不是装饰效果。

本 Skill 由模型负责科学阅读与判断，`pathway_workbench.py` 负责确定性的规格校验、绘图、导出和留痕编辑。

## 1. 适用与不适用

**适用**：信号通路、分子机制、复合物/家族关系、跨膜与跨区室转运、并行分支、反馈环，以及基于既有规格的局部修订。

**不适用**：统计方法与显著性计算、实验方案设计、论文写作与美化。不能用图中推测替代材料未提供的实体、方向、数值或定位。

## 2. 输入与输出（运行时契约）

| 路径 | 含义 |
|-|-|
| `/input/case.json` | `case_id`、`output_contract`、机制材料、figure03、源数据和导出参数 |
| `/input/task.md` | 绘图或编辑任务、目标图型、模板与不确定性规则 |
| `/input/*.pdf/.md/.txt/.csv/.json/.png` | 原始论文、图注、数据表和图稿 |
| `/app/work` | 规格、编辑操作、校验和中间预览 |
| `/app/output` | 最终图稿、映射、版本记录和 `result.json` |

最终交付至少包括：

- `/app/output/result.json`：`case_id`、`output_contract` 全部原字段，以及 `status`、`sources`、`uncertainty`、`changes`；
- `/app/output/pathway.svg`：分层可编辑源文件，含真实 `<text>` 和 `layer-compartment/entity/relation/legend` 等图层；
- `/app/output/pathway.png`、`pathway.pdf`：实际渲染预览和向量导出；
- `/app/output/pathway_spec.json`：实体、关系、区室、数据编码、图例和编辑历史；
- `/app/output/mapping.json`、`validate.json`：完整来源映射与结构校验。

提交给平台的作品只含 Skill 文本资源，正式图稿由平台运行案例时生成。

## 3. 依赖

- Python 3.8+、matplotlib（scientific-python）。
- `scripts/pathway_workbench.py`：`scaffold/render/validate/map/edit`。
- 读取实际 PDF/图像时使用运行时的 `pdf-text-tool`、`pdf-render-tool`、`ocr-tool`；缺字体时用 `font-discovery`。

## 4. 执行步骤

### 第 0 步：读取真实材料，不从标签臆测

```bash
cat /input/case.json && cat /input/task.md && ls /input
python3 scripts/pathway_workbench.py scaffold --out /app/work/pathway.schema.json
```

若任务引用 figure03，必须读取其实际图像、图注和相关正文；若涉及表达量、置信度或其他数值，必须定位源数据表的具体列/行。保留原文中的基因/蛋白命名、物种、同义名、单位和限定语。

### 第 1 步：建立带来源的生物规格（模型判断）

写 `/app/work/pathway_spec.json`：

- `entities[]`：`id/label/canonical/aliases/species/kind/compartment/source`；`kind` 为 gene、protein、complex、family、cell_type 或 other。基因斜体，蛋白不斜体；复合物、家族成员和细胞类型不混用。可选 `role`（receptor、transcription_factor 等）用于布局复核。
- `relations[]`：`from/to/type/direction/source`，可选 `evidence_strength`（direct/inferential/uncertain）。支持 activation、inhibition、phosphorylation、dephosphorylation、ubiquitination、acetylation、methylation、binding、recruitment、transport、containment、cleavage、degradation。
- `compartments[]`：`id/label/order/source`，按细胞外→膜→胞质→核等真实顺序排列。跨区室的实体移动用 `transport`；跨膜信号不自动改写成转运，需保留来源并在不确定性中说明。
- `data_encoding[]`：`entity/metric/value/unit/source`，数值必须是源数据中的有限数值；没有数据就不要添加颜色编码。
- `legend[]`：至少覆盖实际使用的关系类型，建议用 `type/label/source`。渲染器还会根据实际关系生成完整图例，避免固定图例漏项。
- `layout`：画布、dpi；复杂分支可给实体 `rank/x/y`，否则使用确定性区室内布局。

### 第 2 步：渲染并检查可编辑导出

```bash
python3 scripts/pathway_workbench.py render /app/work/pathway_spec.json --out-prefix /app/output/pathway
```

渲染器执行以下语义：

- 激活/修饰/转运使用有向箭头，抑制使用 T 形端点，结合为无向线，双向关系使用双箭头；
- 反向边和互惠边使用弧线，降低与前向边重叠；
- 修饰关系显示 P/deP/Ub/Ac/Me 等短标注，不确定关系降低透明度并标注 `?`；
- 区室以带来源的分层区域表达，膜用双线；
- 数据颜色使用 viridis 色阶并显示带单位的色标，节点标签根据背景亮度选择黑/白字；
- 图例按实际使用的关系类型生成，并输出 SVG/PNG/PDF 文件大小、SVG 文本数量和图层检查。

必须实际查看 PNG 预览，核查箭头方向、遮挡、标签可读性、区室位置、图例和色标；不能只凭文件生成成功判定正确。

### 第 3 步：校验与完整来源映射

```bash
python3 scripts/pathway_workbench.py validate /app/work/pathway_spec.json --out /app/work/validate.json
python3 scripts/pathway_workbench.py map /app/work/pathway_spec.json --out /app/output/mapping.json
```

硬检查包括：实体命名与来源、区室归属与来源、关系端点/类型/方向/证据强度、重复边、数据实体/指标/有限数值/单位/来源、图例覆盖。角色—区室和跨区室非 transport 边另列为生物学复核项，不静默改写。

### 第 4 步：对既有规格进行留痕编辑

不要直接覆盖原规格。将修改写入 `edits.json`，每项有 `reason`，必要时给新 `source`：

```json
{
  "operations": [
    {"op": "update_entity", "id": "akt", "fields": {"label": "AKT1"}, "reason": "Align display with canonical name"},
    {"op": "update_relation", "from": "rtk", "to": "akt", "type": "phosphorylation",
     "fields": {"evidence_strength": "inferential"}, "reason": "Match the source qualifier", "source": "fig03_para2"},
    {"op": "update_encoding", "entity": "akt", "metric": "expression",
     "fields": {"value": 2.4, "source": "table1_row2_revision"}, "reason": "Use the revised source value"}
  ]
}
```

执行、校验并重新导出：

```bash
python3 scripts/pathway_workbench.py edit /app/work/pathway_spec.json /app/work/edits.json --out /app/work/pathway_edited.json
python3 scripts/pathway_workbench.py validate /app/work/pathway_edited.json --out /app/work/edited_validate.json
python3 scripts/pathway_workbench.py render /app/work/pathway_edited.json --out-prefix /app/output/pathway
```

支持 `update_entity`、`add_entity`、`update_relation`、`add_relation`、`remove_relation`、`update_encoding`、`update_compartment`、`update_legend`、`update_layout`。每次操作记录 before/after、原因和来源；未提供新来源时保留原来源。新增实体/关系必须有来源。

### 第 5 步：写结构化结果

`result.json` 字段名以 `output_contract` 为准，至少包含：

```json
{
  "case_id": "<来自 case.json>",
  "<output_contract 每个字段>": "...",
  "status": "success | partial | failed | unjudgeable",
  "sources": ["RTK→AKT phosphorylation ← figure03_para2", "AKT expression 2.4 fold ← table1_row2_revision"],
  "uncertainty": ["跨膜激活不是实体转运，按原文保留并标注待复核"],
  "changes": ["新增 MYC 及其来源边；AKT 数值更新；图例和色标重新生成"]
}
```

## 5. 异常处理

| 情况 | 处置 |
|-|-|
| 材料缺方向、实体歧义或基因/蛋白同名 | 标 `uncertainty`，按 canonical/species 归一，不臆造关系 |
| 区室未知或跨区室关系不是转运 | 保留原文语义，列入复核，不自动改生物结论 |
| 数据缺列/行、无单位或非数值 | `data_encoding` 失败，不补造数字；必要时取消编码并说明 |
| 图例漏项、重复边、未知端点 | 校验失败，修正规格后再导出 |
| 分支/反馈过密、标签遮挡 | 提供 `rank/x/y` 或拆图，保留源规格和预览 |
| 字体缺失、导出失败 | 用 font-discovery 回退；保留 SVG 源文件，`partial` 写明原因 |
| 编辑缺 reason、来源或目标不存在 | 编辑命令失败并指出操作，不写回未确认版本 |

## 6. 最小调用示例（示意）

> 以下为接口示意，不是正式案例答案、白板或成绩。

```bash
python3 scripts/pathway_workbench.py scaffold --out pathway.schema.json
python3 scripts/pathway_workbench.py validate pathway_spec.json --out validate.json
python3 scripts/pathway_workbench.py map pathway_spec.json --out mapping.json
python3 scripts/pathway_workbench.py render pathway_spec.json --out-prefix pathway
python3 scripts/pathway_workbench.py edit pathway_spec.json edits.json --out pathway_edited.json
python3 scripts/pathway_workbench.py render pathway_edited.json --out-prefix pathway_edited
```

示意规格片段：

```json
{
  "entities": [{"id": "akt", "label": "AKT", "canonical": "AKT1", "aliases": ["PKB"], "species": "Hs", "kind": "protein", "compartment": "cytoplasm", "source": "fig03_para2"}],
  "relations": [{"from": "rtk", "to": "akt", "type": "phosphorylation", "direction": "forward", "evidence_strength": "direct", "source": "fig03_para2"}],
  "data_encoding": [{"entity": "akt", "metric": "expression", "value": 2.4, "unit": "fold", "source": "table1_row2"}]
}
```

示意渲染结果包含真实 SVG 文本、关系/实体/区室/图例图层、PNG 预览和 PDF 导出；`edit` 返回逐项 before/after 和校验结果。

## 7. 已知限制

- 模型负责从真实材料抽取实体、关系、命名和科学含义；脚本的结构校验不等于生物学证明。
- 区室内布局为确定性网格/秩布局，密集分支和复杂跨区室拓扑应提供坐标或拆图。
- 跨区室非 transport 边只提示复核，不自动推断膜受体信号机制。
- 数据编码只做有限数值、单位和来源检查，不重算统计显著性。
- 可编辑性由 SVG 文本和图层保证；PDF 字体嵌入依赖运行时字体，最终仍需查看 PNG/PDF 预览。