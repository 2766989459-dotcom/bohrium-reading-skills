---
name: weekly-skill
description: Scientific diagram generation and editing (schematic, mechanism, flowchart, relationship map). Extracts entities and relationships from source material into a source-cited spec, renders a layered, editable SVG with real text elements plus PNG/PDF exports via matplotlib, and validates that every entity/relation/group is traceable to a source, that legend symbols match the relation types and data mapping matches the data table. Use when source material must become a correct, editable, exportable scientific figure without invented entities, wrong arrow directions, or legend/data mismatches.
---

# 科研示意图生成与编辑 Skill

把来源材料（文字描述、数据表、草图）转成**科学上成立、可继续编辑、可投稿导出**的示意图/机制图/流程图，并保留**每个关键元素的来源与修改记录**。三可检验点：**每个实体/关系/数值可溯源；图例/配色与数据逐项一致；同时交付可编辑源文件与合规导出件**。

本 Skill 采用「确定性脚本绘图/校验 + 模型做科学判断」两层。

---

## 1. 适用与不适用

**适用**：机制图、结构关系图、流程示意图、关系图谱的生成与编辑。

**不适用**：统计图表的数值计算与统计方法；海报封面/艺术插画/美化；论文正文与文献综述。不把「机制图」当「配图」生成。

---

## 2. 输入与输出（运行时契约）

| 路径 | 含义 |
|-|-|
| `/input/case.json` | `case_id`、`output_contract`、来源材料（文字/数据表/草图）路径、画布与导出参数 |
| `/input/task.md` | 图型、编辑点、目标期刊/模板 |
| `/input/*.md|.txt|.csv|.json|.pdf|.png` | 事实底稿与数据表 |
| `/app/work` | 中间产物 |
| `/app/output` | 最终交付 |

最终交付：

- `/app/output/result.json`：`case_id` + `output_contract` **全部字段** + `status`、`sources`、`uncertainty`、`changes`；
- `/app/output/figure.svg`：**分层可编辑源文件**（真实 `<text>` 文本，`layer-entity/relation/group/legend` 分组）；
- `/app/output/figure.png`、`figure.pdf`：渲染预览与向量导出件；
- `/app/output/spec.json`：实体—关系清单（每个元素带 `source`）。

---

## 3. 依赖

- Python 3.8+ 与 `matplotlib`（运行时 scientific-python 自带）。
- 自带 `scripts/diagram_workbench.py`（`scaffold/render/validate` 三命令）。
- 可选运行时工具：`pdf-text-tool`、`ocr-tool` 读 PDF/扫描件；`office-renderer`、`browser-automation` 渲染；`font-discovery` 查字体。

---

## 4. 执行步骤

### 第 0 步：读输入与来源材料

```bash
cat /input/case.json && cat /input/task.md && ls /input
```

读实际文件，不从标签臆测内容；PDF 用 pdf-text-tool/ocr-tool 取正文。

### 第 1 步：脚手架（规格 schema）

```bash
python3 scripts/diagram_workbench.py scaffold --out /app/work/spec.schema.json
```

### 第 2 步：抽取实体、关系、数据与图面约束（科学判断，模型做）

从来源材料产出 `/app/work/spec.json`：

- `entities[]`：`id/label/kind/source`，kind ∈ gene|protein|complex|process|condition|other；
- `relations[]`：`from/to/type/direction/source`，type ∈ activation|repression|binding|flow|temporal|contains，方向必须显式（激活=箭头，抑制=T 形）；
- `groups[]`：包含/并列/上下游的边界（`contains` + `source`）；
- `legend[]`、`data_mapping[]`：与数据表的分类、数目、配色严格对应。

**不补造材料里不存在的实体、数值、单位、时间点。**

### 第 3 步：渲染（可编辑源文件 + 导出件）

```bash
python3 scripts/diagram_workbench.py render /app/work/spec.json --out-prefix /app/output/figure
```

产出 `figure.svg`（可编辑分层、文字可选）+ `figure.png`（300dpi）+ `figure.pdf`（字体嵌入）。

### 第 4 步：校验（可溯源 + 一致）

```bash
python3 scripts/diagram_workbench.py validate /app/work/spec.json --data /app/work/data.json --out /app/work/validate.json
```

处理 `entity_sources / relation_validity / legend_consistency / group_sources / data_mapping`。人工核查遮挡、误连、层级方向，并渲染 PNG 预览。

### 第 5 步：组装交付

`result.json` 骨架（字段名以 `output_contract` 为准，下面示意）：

```json
{
  "case_id": "<来自 case.json>",
  "<output_contract 每个字段>": "...",
  "status": "success | partial | failed | unjudgeable",
  "sources": ["Kinase A ← fig3_para1", "A→B(activation) ← fig3_para1"],
  "uncertainty": ["fig3 未注明 D 的亚细胞定位，已按细胞质标注并请确认"],
  "changes": ["把 C 与 B 的包含关系改为并列，依据 fig3_para2"]
}
```

---

## 5. 异常处理

| 情况 | 处置 |
|-|-|
| 来源缺失 / 描述矛盾 | 标 `uncertainty`，不臆造；实体无来源不得入图 |
| 图例与数据表不一致 | `legend_consistency/data_mapping` 标出，改到一致 |
| 字体缺失 | 用 `font-discovery` 查可用字体，回退 DejaVu Sans |
| 导出失败 | 保留 SVG 源文件，`partial` + 原因 |
| 权限/依赖缺失 | `failed/partial` + 说明，不伪造软件状态 |

---

## 6. 最小调用示例（示意）

> 以下为**示意输入输出，非正式案例结果**。

```bash
python3 scripts/diagram_workbench.py scaffold --out spec.schema.json
python3 scripts/diagram_workbench.py render spec.json --out-prefix figure
python3 scripts/diagram_workbench.py validate spec.json --data data.json --out validate.json
```

示意 `spec.json`（节选）：

```json
{"entities": [{"id": "g_a", "label": "Kinase A", "kind": "protein", "source": "fig3_para1"}],
 "relations": [{"from": "g_a", "to": "g_b", "type": "activation", "direction": "forward", "source": "fig3_para1"}]}
```

示意 `render` 输出：`figure.svg`（含 `<text>Kinase A</text>` 与 `id="layer-entity"` 等图层）、`figure.png`、`figure.pdf`。

---

## 7. 自述局限（诚实边界）

- 实体/关系抽取与科学判断由模型完成，脚本只做确定性绘图、分层 SVG、导出与结构校验；
- 自动布局仅当 spec 未给坐标时按关系分层，复杂拓扑需模型提供坐标；
- 数据—图例一致性只对「类别名与数目」做结构化核对，数值含义仍需模型/人工确认；
- 可编辑性以 SVG 真实 `<text>` 与分组 id 保证；PDF 字体嵌入依赖运行时字体，缺字用 font-discovery 回退。