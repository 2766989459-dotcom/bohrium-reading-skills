# weekly-skill：实验装置图与技术路线图 Skill

围绕「实验装置与技术路线图」（challenge-9034312d）开发的、可被 Agent 调用的绘图 Skill。它把装置清单/工艺描述/方法段落走通「读材料 → 定实体—连接—步骤—流向 → 出可编辑源文件与导出件」，产出**每个实体可回溯、连接与顺序成立、可编辑可复跑**的装置图与技术路线图。

---

## 1. 文件与作用

| 文件 | 作用 |
|-|-|
| `SKILL.md` | Skill 本体：运行时 I/O、五步流程、双模式 schema、最小示例 |
| `scripts/setup_workbench.py` | `scaffold`（schema）、`render`（装置/路线）、`validate`、`map` |
| `README.md` | 本说明：方法、依赖、限制、自查 |

---

## 2. 方法概述

1. **装置结构表达**——`components[]` 带 `ports[]`（接口），`links[]` 端口到端口（port-to-port），接口对齐可核验；同类部件按 id 编号区分。
2. **材料/能量/信息流向**——`flow` ∈ material|energy|info，分别用实线/虚线/点线 + 颜色编码，方向显式（forward|bidirectional），无断头或反向箭头。
3. **步骤顺序表达**——`steps[]` 带 `order`，编号与正文逐条对照；`step_links[]` 区分 sequence/branch/merge/recycle/waste。
4. **技术路线表达**——`milestones[]` 落在指定步骤，阶段 `stage` 标注，回流用弧线、里程碑用菱形。
5. **可编辑源文件 + 导出**——`render` 输出分层可编辑 SVG（真实 `<text>`）+ PNG（300dpi）+ PDF（字体嵌入）。

---

## 3. 依赖

- Python 3.8+，`matplotlib`（运行时 scientific-python 提供）。

---

## 4. 调用方式

```bash
python3 scripts/setup_workbench.py scaffold --out setup.schema.json
python3 scripts/setup_workbench.py render setup_spec.json --out-prefix setup
python3 scripts/setup_workbench.py validate setup_spec.json --out validate.json
python3 scripts/setup_workbench.py map setup_spec.json --out mapping.json
```

完整运行时流程见 `SKILL.md` 第 4 节。

---

## 5. 最小调用示例（示意）

> 以下为**示意输入输出，非正式案例结果**。

示意 `setup_spec.json`（节选，apparatus）：

```json
{"mode": "apparatus",
 "components": [{"id": "pump1", "label": "Peristaltic pump", "kind": "pump", "ports": ["in", "out"], "source": "methods_para2"}],
 "links": [{"from": "pump1", "to": "reactor", "from_port": "out", "to_port": "in", "flow": "material", "direction": "forward", "source": "methods_para3"}]}
```

示意 `render` 输出：`setup.svg`（含真实 `<text>` 与 `layer-component/port/link/legend` 图层）、`setup.png`、`setup.pdf`。

示意 `validate.json`（节选，route）：

```json
{"pass": true,
 "checks": [{"name": "step_sources", "pass": true},
            {"name": "step_order", "pass": true},
            {"name": "step_link_validity", "pass": true},
            {"name": "milestones", "pass": true}]}
```

---

## 6. 限制与自查清单

**已知限制（诚实声明）**

- 部件/步骤抽取、接口对齐与流向判断由模型完成，脚本只做确定性绘图、分层 SVG、导出与结构校验；
- 装置布局为水平等距流、路线为纵向编号流，复杂拓扑需模型给坐标；
- 校验只做结构检查，不判断实验方案本身是否合理。

**提交前自查**

1. `result.json` 是否含 `case_id` 与 `output_contract` 全部字段；
2. 是否交付 `setup.svg` + `setup.png` + `setup.pdf`；
3. 每个部件/步骤/连接是否有来源；接口是否端口到端口；流向是否显式方向；
4. 步骤编号是否与正文顺序一致；回流/废料是否用区分线型；图例是否覆盖所用流型/边型；
5. 未编造部件、接口、步骤、数值、测试成绩或运行日志。