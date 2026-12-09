# weekly-skill：科研示意图生成与编辑 Skill

围绕「科研示意图生成与编辑」（challenge-98e5a474）开发的、可被 Agent 调用的绘图 Skill。它把来源材料走通「材料 → 图稿 → 导出」，产出**科学上成立、可继续编辑、可投稿导出**的示意图，并保留每个关键元素的来源与修改记录。

---

## 1. 文件与作用

| 文件 | 作用 |
|-|-|
| `SKILL.md` | Skill 本体：运行时 I/O、五步流程、规格 schema、最小示例 |
| `scripts/diagram_workbench.py` | `scaffold`（schema）、`render`（SVG/PNG/PDF）、`validate`（溯源与一致性） |
| `README.md` | 本说明：方法、依赖、限制、自查 |

---

## 2. 方法概述

1. **实体与关系抽取（写得对）**——模型从来源材料产出 `entities/relations/groups` 清单，每项带 `source`；`validate` 强制「无来源不入图」，拒绝未知实体 id、缺失方向。
2. **分层可编辑源文件（交得可用）**——`render` 用 matplotlib 输出分层 SVG（真实 `<text>`、`layer-entity/relation/group/legend` 分组），以及 PNG（300dpi）与 PDF（字体嵌入）。
3. **图例/数据一致（审稿硬伤）**——`validate` 核对关系类型与图例符号、数据表分类与 `data_mapping` 的类别名与数目。
4. **导出合规（投得出去）**——SVG 可编辑文字、PNG 高分辨率、PDF 向量与字体嵌入。

---

## 3. 依赖

- Python 3.8+，`matplotlib`（运行时 scientific-python 提供）。
- 可选：pdf-text-tool / ocr-tool 读来源；office-renderer / browser-automation 渲染；font-discovery 查字体。

---

## 4. 调用方式

```bash
python3 scripts/diagram_workbench.py scaffold --out spec.schema.json
python3 scripts/diagram_workbench.py render spec.json --out-prefix figure
python3 scripts/diagram_workbench.py validate spec.json --data data.json --out validate.json
```

完整运行时流程见 `SKILL.md` 第 4 节。

---

## 5. 最小调用示例（示意）

> 以下为**示意输入输出，非正式案例结果**。

示意 `spec.json`（节选）：

```json
{"entities": [{"id": "g_a", "label": "Kinase A", "kind": "protein", "source": "fig3_para1"}],
 "relations": [{"from": "g_a", "to": "g_b", "type": "activation", "direction": "forward", "source": "fig3_para1"}]}
```

示意 `render` 输出：

- `figure.svg`（含 `<text>Kinase A</text>` 与 `id="layer-entity"` 等图层）
- `figure.png`（300dpi 预览）
- `figure.pdf`（向量、字体嵌入）

示意 `validate.json`（节选）：

```json
{"pass": true,
 "checks": [{"name": "entity_sources", "pass": true},
            {"name": "relation_validity", "pass": true},
            {"name": "legend_consistency", "pass": true}]}
```

---

## 6. 限制与自查清单

**已知限制（诚实声明）**

- 实体/关系抽取与科学判断由模型完成，脚本只做确定性绘图、分层 SVG、导出与结构校验；
- 自动布局仅当 spec 未给坐标时按关系分层，复杂拓扑需模型提供坐标；
- 数据—图例一致性只做类别名与数目的结构化核对；
- 可编辑性以 SVG 真实 `<text>` 与分组 id 保证，PDF 字体嵌入依赖运行时字体。

**提交前自查**

1. `result.json` 是否含 `case_id` 与 `output_contract` 全部字段；
2. 是否交付可编辑 `figure.svg` + `figure.png` + `figure.pdf`；
3. 每个实体/关系/分组是否都有来源；箭头方向（激活/抑制/包含）是否正确；
4. 图例与数据表分类、数目、配色是否一致；数值单位是否来自材料；
5. 未编造实体、数值、单位、测试成绩或运行日志。