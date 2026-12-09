---
name: weekly-skill
description: Experimental-setup and research-workflow (technical route) diagram drawing. Extracts apparatus components with named ports and port-to-port links (material/energy/info flow, direction-coded), or ordered steps with sequence/branch/merge/recycle/waste edges and milestones, renders a layered editable SVG plus PNG/PDF exports via matplotlib, and validates component/step sources, port-to-port link validity, step order, flow direction, milestone references and legend consistency. Use when an apparatus description, protocol or technical route must become a correct, editable, re-exportable workflow figure without invented parts, reversed flow, or misnumbered steps.
---

# 实验装置图与技术路线图 Skill

把装置清单/工艺描述/方法段落走通「读材料 → 定实体—连接—步骤—流向 → 出可编辑源文件与导出件」，产出**每个实体可回溯、连接与先后顺序成立、可编辑可复跑**的实验装置图与技术路线图。三可检验点：**每个实体能回到输入材料；实体间连接与顺序成立；交付物可打开、修改并复跑出同一张图**。

本 Skill 采用「确定性脚本绘图/校验 + 模型做科学判断」两层，支持 **apparatus（装置）** 与 **route（技术路线）** 两种模式。

---

## 1. 适用与不适用

**适用**：实验装置图、工艺流程图、技术路线图、步骤流程图。

**不适用**：数据分析与数值拟合；实验方案本身的科学合理性判断；论文排版与期刊投稿格式适配。

---

## 2. 输入与输出（运行时契约）

| 路径 | 含义 |
|-|-|
| `/input/case.json` | `case_id`、`output_contract`、材料（装置清单/方法段落/工艺描述）路径 |
| `/input/task.md` | 图型（装置/路线）、样式、导出参数 |
| `/input/*.md|.txt|.csv|.json|.pdf` | 事实底稿 |
| `/app/work` | 中间产物 |
| `/app/output` | 最终交付 |

最终交付：

- `/app/output/result.json`：`case_id` + `output_contract` **全部字段** + `status`、`sources`、`uncertainty`、`changes`；
- `/app/output/setup.svg`：**分层可编辑源文件**（真实 `<text>`；`layer-component/port/link/step/milestone/legend` 分组）；
- `/app/output/setup.png`、`setup.pdf`：渲染预览与向量导出；
- `/app/output/setup_spec.json` 与 `mapping.json`：部件/步骤/连接清单与**实体—边→来源映射**。

---

## 3. 依赖

- Python 3.8+、`matplotlib`（运行时 scientific-python 自带）。
- 自带 `scripts/setup_workbench.py`（`scaffold/render/validate/map` 四命令）。

---

## 4. 执行步骤

### 第 0 步：读输入与材料

```bash
cat /input/case.json && cat /input/task.md && ls /input
```

读实际文件；同类部件按 id 编号区分（pump1/pump2），接口、编号、流向照抄材料。

### 第 1 步：脚手架（规格 schema）

```bash
python3 scripts/setup_workbench.py scaffold --out /app/work/setup.schema.json
```

### 第 2 步：定实体、连接、步骤与流向（科学判断，模型做）

**apparatus 模式**产出：`components[]`（`id/label/kind/ports/source`）与 `links[]`（`from/to/from_port/to_port/flow/direction/source`），`flow` ∈ material|energy|info，方向显式（forward|bidirectional）。

**route 模式**产出：`steps[]`（`id/label/order/stage/source`，编号与正文顺序逐条对照）与 `step_links[]`（`type` ∈ sequence|branch|merge|recycle|waste）与 `milestones[]`。

**不补造材料里不存在的部件、接口、步骤、流向。**

### 第 3 步：渲染（可编辑源文件 + 导出件）

```bash
python3 scripts/setup_workbench.py render /app/work/setup_spec.json --out-prefix /app/output/setup
```

apparatus 按水平流向布部件+端口（材料实线、能量虚线、信息点线）；route 按编号纵向布步骤，回流用弧线、里程碑用菱形。产出 `setup.svg`（可编辑）+ `setup.png`（300dpi）+ `setup.pdf`（字体嵌入）。

### 第 4 步：校验 + 来源映射

```bash
python3 scripts/setup_workbench.py validate /app/work/setup_spec.json --out /app/work/validate.json
python3 scripts/setup_workbench.py map /app/work/setup_spec.json --out /app/output/mapping.json
```

处理 `component_sources/link_validity/legend_consistency`（装置）或 `step_sources/step_order/step_link_validity/milestones/legend_consistency`（路线）。

### 第 5 步：组装交付

`result.json` 骨架（字段名以 `output_contract` 为准，下面示意）：

```json
{
  "case_id": "<来自 case.json>",
  "<output_contract 每个字段>": "...",
  "status": "success | partial | failed | unjudgeable",
  "sources": ["pump1.out→reactor.in(material) ← methods_para3", "步骤4 回流到步骤2 ← methods_para4"],
  "uncertainty": ["pH sensor 读数回路方向未写明，按 info 流向标注并待确认"],
  "changes": ["步骤编号与正文对齐；回流用弧线区分主序列"]
}
```

---

## 5. 异常处理

| 情况 | 处置 |
|-|-|
| 部件参数/接口缺失 | 标 `uncertainty`，不凭空补接口 |
| 工艺描述歧义 / 接口冲突 | `link_validity` 标出，不臆造连接 |
| 步骤编号错位 | `step_order` 标出，改到与正文一致 |
| 流向反向 / 断头箭头 | 强制显式 direction，不画无方向连接 |
| 画布溢出 / 元素过多 | 分图或缩小，保留源文件 |
| 导出失败 | 保留 `setup.svg`，`partial` + 原因 |

---

## 6. 最小调用示例（示意）

> 以下为**示意输入输出，非正式案例结果**。

```bash
python3 scripts/setup_workbench.py scaffold --out setup.schema.json
python3 scripts/setup_workbench.py render setup_spec.json --out-prefix setup
python3 scripts/setup_workbench.py validate setup_spec.json --out validate.json
python3 scripts/setup_workbench.py map setup_spec.json --out mapping.json
```

示意 `setup_spec.json`（节选，apparatus）：

```json
{"mode": "apparatus",
 "components": [{"id": "pump1", "label": "Peristaltic pump", "kind": "pump", "ports": ["in", "out"], "source": "methods_para2"}],
 "links": [{"from": "pump1", "to": "reactor", "from_port": "out", "to_port": "in", "flow": "material", "direction": "forward", "source": "methods_para3"}]}
```

示意 `render` 输出：`setup.svg`（含 `<text>Peristaltic pump</text>` 与 `layer-component/port/link/legend` 图层）、`setup.png`、`setup.pdf`。

---

## 7. 自述局限（诚实边界）

- 部件/步骤抽取、接口对齐与流向判断由模型完成，脚本只做确定性绘图、分层 SVG、导出与结构校验；
- 装置布局为水平等距流、路线为纵向编号流，复杂拓扑需模型给坐标；
- 校验只做结构检查（来源、端口、编号、方向、图例），不判断方案本身是否合理；
- 可编辑性以 SVG 真实 `<text>` 与分组 id 保证，PDF 字体嵌入依赖运行时字体。