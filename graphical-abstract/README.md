# weekly-skill：制作可编辑的科研图形摘要 Skill

围绕「Graphical Abstract（图形摘要）」（graphical-abstract-7030fff2）开发的、可被 Agent 调用的绘图 Skill。它把研究描述/实验记录走通「读材料 → 定问题/方法/结果/结论 → 定实体关系与数据编码 → 出可编辑源文件与导出件」，产出**单页自洽、可回溯、可复现、可编辑**的图形摘要。

---

## 1. 文件与作用

| 文件 | 作用 |
|-|-|
| `SKILL.md` | Skill 本体：运行时 I/O、五步流程、schema、最小示例 |
| `scripts/abstract_workbench.py` | `scaffold`（schema）、`render`（单页多面板）、`validate`、`map` |
| `README.md` | 本说明：方法、依赖、限制、自查 |

---

## 2. 方法概述

1. **问题—方法—结果—结论的图形化抽取**——`panels[]` 带 `role/order/text/source`，固定阅读顺序，`panel_coverage` 强制四面板齐备。
2. **实体与空间/因果关系**——实体带 `kind`（分子/细胞/组织/材料/器件/样本），关系带方向与来源，不混层级、不画反因果。
3. **数据编码与图例**——核心结果映射到视觉通道（color），`palette` 用色觉安全色阶（viridis 等），色标带单位；`legend_consistency` 核对。
4. **版式与视觉层级**——单页 2×2 面板、字号层级、要点文本，读者按「问题→方法→结果→结论」阅读。
5. **可编辑源文件 + 导出 + 复现**——`render` 是 spec 的纯函数，同一 spec 结构一致；输出分层可编辑 SVG（真实 `<text>`）+ PNG（300dpi）+ PDF（字体嵌入）。

---

## 3. 依赖

- Python 3.8+，`matplotlib`（运行时 scientific-python 提供）。

---

## 4. 调用方式

```bash
python3 scripts/abstract_workbench.py scaffold --out abstract.schema.json
python3 scripts/abstract_workbench.py render abstract_spec.json --out-prefix abstract
python3 scripts/abstract_workbench.py validate abstract_spec.json --out validate.json
python3 scripts/abstract_workbench.py map abstract_spec.json --out mapping.json
```

完整运行时流程见 `SKILL.md` 第 4 节。

---

## 5. 最小调用示例（示意）

> 以下为**示意输入输出，非正式案例结果**。

示意 `abstract_spec.json`（节选）：

```json
{"panels": [{"id": "p1", "role": "question", "order": 1, "title": "Question",
             "text": "Does kinase X drive tumor growth?", "source": "abstract_para1",
             "entities": [{"id": "q1", "label": "Kinase X", "kind": "molecule", "source": "abstract_para1"}]}],
 "data_encoding": [{"entity": "q1", "channel": "color", "value": 4.0, "unit": "fold", "source": "fig2", "palette": "viridis"}]}
```

示意 `render` 输出：`abstract.svg`（含真实 `<text>` 与 `layer-panel/entity/relation/legend` 图层）、`abstract.png`、`abstract.pdf`。

示意 `validate.json`（节选）：

```json
{"pass": true,
 "checks": [{"name": "panel_coverage", "pass": true},
            {"name": "entity_sources", "pass": true},
            {"name": "data_encoding", "pass": true},
            {"name": "palette_safety", "pass": true},
            {"name": "legend_consistency", "pass": true}]}
```

---

## 6. 限制与自查清单

**已知限制（诚实声明）**

- 问题/方法/结果/结论抽取、实体层级与数据含义由模型判断，脚本只做确定性绘图、分层 SVG、导出与结构校验；
- 确定性渲染当前覆盖 `color` 视觉通道，`length/area/brightness` 由模型通过实体尺寸字段表达，校验仍检查其完整性；
- 面板内实体为等距排布，复杂空间关系需模型给坐标。

**提交前自查**

1. `result.json` 是否含 `case_id` 与 `output_contract` 全部字段；
2. 是否交付 `abstract.svg` + `abstract.png` + `abstract.pdf`；
3. 四面板（问题/方法/结果/结论）是否齐备且顺序固定；每个实体/关系/数值是否有来源；
4. 数据编码是否有 channel/value/unit/source；色阶是否色觉安全；图例是否与编码一致；
5. 未编造实体、数值、单位、结论、测试成绩或运行日志。