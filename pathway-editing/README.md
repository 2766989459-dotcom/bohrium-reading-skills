# weekly-skill：生物机制与通路图绘制 Skill

围绕「生物机制与通路图绘制」（challenge-83d4f050）开发的、可被 Agent 调用的绘图 Skill。它把机制描述/通路材料走通「读材料 → 定实体与关系 → 定区室布局与图例 → 出可编辑源文件与导出件」，产出**每个实体、每条边可回溯、语义可区分、可继续编辑**的生物机制图。

---

## 1. 文件与作用

| 文件 | 作用 |
|-|-|
| `SKILL.md` | Skill 本体：运行时 I/O、五步流程、spec schema、最小示例 |
| `scripts/pathway_workbench.py` | `scaffold`（schema）、`render`（区室+分层 SVG/PNG/PDF）、`validate`、`map` |
| `README.md` | 本说明：方法、依赖、限制、自查 |

---

## 2. 方法概述

1. **命名规范（画对实体）**——实体带 `canonical/aliases/species/kind`，基因斜体、蛋白不斜体；`validate` 强制有来源、kind 合法。
2. **相互作用语义（画准箭头）**——激活=箭头、抑制=T 形、磷酸化/泛素化=带 P/Ub 标注、结合=线、转运=teal 箭头；反馈环自动弧线避免重叠。
3. **区室拓扑（画对位置）**——`compartments[]` 按 order 上下分层，受体在膜、转录因子在核；跨区室非 transport 边标待复核。
4. **图例与数据编码（自洽）**——表达量/置信度映射到节点颜色，`legend_consistency` 核对箭头与颜色编码。
5. **可编辑源文件 + 导出**——`render` 输出分层可编辑 SVG（真实 `<text>`）+ PNG（300dpi）+ PDF（字体嵌入）。

---

## 3. 依赖

- Python 3.8+，`matplotlib`（运行时 scientific-python 提供）。

---

## 4. 调用方式

```bash
python3 scripts/pathway_workbench.py scaffold --out pathway.schema.json
python3 scripts/pathway_workbench.py render pathway_spec.json --out-prefix pathway
python3 scripts/pathway_workbench.py validate pathway_spec.json --out validate.json
python3 scripts/pathway_workbench.py map pathway_spec.json --out mapping.json
```

完整运行时流程见 `SKILL.md` 第 4 节。

---

## 5. 最小调用示例（示意）

> 以下为**示意输入输出，非正式案例结果**。

示意 `pathway_spec.json`（节选）：

```json
{"entities": [{"id": "akt", "label": "AKT", "canonical": "AKT1", "aliases": ["PKB"], "species": "Hs",
               "kind": "protein", "compartment": "cytoplasm", "source": "fig3_para2"}],
 "relations": [{"from": "rtk", "to": "akt", "type": "phosphorylation", "direction": "forward", "source": "fig3_para1"}]}
```

示意 `render` 输出：`pathway.svg`（含真实 `<text>` 与 `layer-compartment/entity/relation/legend` 图层）、`pathway.png`、`pathway.pdf`。

示意 `validate.json`（节选）：

```json
{"pass": true,
 "checks": [{"name": "entity_naming", "pass": true},
            {"name": "relation_semantics", "pass": true},
            {"name": "compartment_placement", "pass": true},
            {"name": "data_encoding", "pass": true}]}
```

---

## 6. 限制与自查清单

**已知限制（诚实声明）**

- 实体/关系抽取、命名归一与区室判断由模型完成，脚本只做确定性绘图、分层 SVG、导出与结构校验；
- 区室内为等距排布，密集分支需模型给坐标；
- 跨区室非 transport 边只提示复核，不自动改写生物学含义；
- 数据编码只做颜色映射与来源校验，不重算表达量/显著性。

**提交前自查**

1. `result.json` 是否含 `case_id` 与 `output_contract` 全部字段；
2. 是否交付 `pathway.svg` + `pathway.png` + `pathway.pdf`；
3. 每个实体是否有 canonical/kind/compartment/source；基因是否斜体、与蛋白区分；
4. 相互作用类型与箭头端点是否一致；区室是否放对（受体在膜、转录因子在核）；
5. 未编造实体、关系、数值、测试成绩或运行日志。