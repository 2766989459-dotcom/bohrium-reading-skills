# weekly-skill：生物机制与通路图绘制 Skill（2.0）

针对 challenge `challenge-83d4f050` 的可复用绘图与留痕编辑 Skill。目标是把真实机制材料转换为实体命名正确、相互作用语义明确、区室布局合理、数据编码有单位、来源可回溯的生物机制图，而非只生成装饰性 SVG。

## 文件与作用

| 文件 | 作用 |
|-|-|
| `SKILL.md` | 运行时输入输出、科学判断步骤、编辑流程、异常与限制 |
| `scripts/pathway_workbench.py` | `scaffold/render/validate/map/edit` 五个确定性命令 |
| `README.md` | 方法、依赖、实测记录和自查 |
| `GITHUB_URL.txt` | 公开作品链接 |

## 2.0 改进点

1. **完整关系语义**：支持 activation、inhibition、phosphorylation、dephosphorylation、ubiquitination、acetylation、methylation、binding、recruitment、transport、containment、cleavage、degradation；反向和双向关系有明确渲染，修饰有短标注，不确定关系有视觉标识。
2. **动态图例与数据色标**：图例按实际使用的关系类型生成，避免固定图例漏掉泛素化、招募或转运；数据编码检查有限数值、单位和来源，并显示 viridis 色标。
3. **区室与角色复核**：区室必须有来源；受体/转录因子的区室位置、跨区室非 transport 边单独提示复核，不自动改写生物结论。
4. **可编辑导出检查**：SVG 保留真实 `<text>` 和实体/关系/区室/图例图层，输出 PNG/PDF 文件大小、文本数量和图层清单；节点标签根据背景亮度选择黑/白字，图例与色标分开布局。
5. **来源保持的规格编辑**：`edit` 支持实体、关系、数据、区室、图例和布局操作；每项要求 `reason`，记录 before/after/source，新增实体/关系必须有来源，未提供新来源时保留原来源。
6. **完整证据映射**：`map` 覆盖实体、关系、区室、数据编码、图例和编辑历史，而非只有实体与边。

## 依赖

- Python 3.8+、matplotlib（scientific-python）。
- 读取论文图稿和数据表时使用运行时的 PDF/OCR 工具；字体回退使用 `font-discovery`。

## 调用方式

```bash
python3 scripts/pathway_workbench.py scaffold --out pathway.schema.json
python3 scripts/pathway_workbench.py validate pathway_spec.json --out validate.json
python3 scripts/pathway_workbench.py map pathway_spec.json --out mapping.json
python3 scripts/pathway_workbench.py render pathway_spec.json --out-prefix pathway
```

局部修订不覆盖原规格：

```bash
python3 scripts/pathway_workbench.py edit pathway_spec.json edits.json --out pathway_edited.json
python3 scripts/pathway_workbench.py validate pathway_edited.json --out edited_validate.json
python3 scripts/pathway_workbench.py render pathway_edited.json --out-prefix pathway_edited
```

编辑操作示例：

```json
{"operations": [
  {"op": "update_relation", "from": "rtk", "to": "akt", "type": "phosphorylation",
   "fields": {"evidence_strength": "inferential"}, "reason": "Match the source qualifier", "source": "fig03_para2"},
  {"op": "update_encoding", "entity": "akt", "metric": "expression",
   "fields": {"value": 2.4, "source": "table1_row2_revision"}, "reason": "Use the revised source value"}
]}
```

## 本地冒烟测试（非平台成绩）

使用合成机制规格测试了 4 个区室、6 个实体、8 种关系和 3 个带单位的表达量编码：

- 硬校验全部通过，包含关系唯一性、区室来源、图例覆盖和数据来源检查；
- 实际生成 SVG/PNG/PDF，SVG 保留真实文本和 5 类图层；
- 预览确认图例与色标分离、深色节点文字可读；
- 留痕编辑新增实体与关系、修改证据强度和数值后，4 项历史记录完整，来源保留，编辑后规格通过校验并重新导出；
- 缺少编辑原因的操作以退出码 2 拒绝。

这些只证明脚本行为，不是固定案例结果或分数提升保证。

## 限制与自查

- 模型负责科学阅读、命名归一、关系方向和区室判断；脚本校验不等于生物学证明。
- 密集分支、复杂复合物和多条反馈边应提供 `rank/x/y` 或拆图。
- 跨区室非 transport 边只提示复核；数据编码不重算显著性。
- 最终必须查看 PNG/PDF，检查箭头、标签、图例、色标和字体替换。

交付前检查：`result.json` 是否含 `case_id` 与全部 `output_contract` 字段；是否有 SVG/PNG/PDF、spec、mapping、validate 和编辑历史；是否未编造实体、关系、数值、正式案例答案、成绩或日志。