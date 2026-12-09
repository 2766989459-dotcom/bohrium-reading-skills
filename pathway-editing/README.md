# weekly-skill：生物机制与通路图绘制 Skill（3.0）

针对 challenge `challenge-83d4f050` 的可复用绘图、数据导入、结构校验与留痕编辑 Skill。目标是把真实机制材料转换为实体命名正确、相互作用语义明确、区室布局合理、数据编码有单位、来源可回溯的生物机制图，并自动形成完整案例交付。

## 真实迭代记录

| 版本 | Attempt | 平台结果 |
|-|-:|-|
| 1.0 | `151489` | 55.6667，最终成绩 |
| 2.0 | `151700` | 65.3333，最终成绩，较 1.0 提高 9.6666 分 |
| 3.0 | 本次修订 | 新增完整运行闭环；成绩以新的 Harbor 评测为准 |

历史提分只说明上一次修订后的实际结果，不保证 3.0 的分数。平台没有公开逐项失分，因此本轮继续针对评分契约中可确定的完整性和稳定性缺口改进。

## 文件与作用

| 文件 | 作用 |
|-|-|
| `SKILL.md` | 运行时输入输出、科学判断、数据导入、编辑、完整交付和异常处理 |
| `scripts/pathway_workbench.py` | `scaffold/render/validate/map/edit/import-data/run` 七个命令 |
| `README.md` | 方法、真实迭代记录、依赖、回归测试与限制 |
| `SUBMISSION.md` | 本轮修订依据与验证范围 |
| `GITHUB_URL.txt` | 本题公开作品链接 |

## 3.0 新增能力

1. **一键案例闭环**：`run` 自动执行校验、来源映射和 SVG/PNG/PDF 渲染，写出 `pathway_spec.json`、`mapping.json`、`validate.json`、`render_report.json` 与 `result.json`。
2. **契约字段保留**：保留 `case_id` 和 `output_contract` 的每个原字段；标准字段填实际产物路径，案例特有字段从规格的 `result_fields` 获取。缺字段不会编造内容，而是置空、列入不确定性并标为 `partial`。
3. **源表数值导入**：`import-data` 直接读取 CSV/JSON 的实际列，生成带 `metric/value/unit/source#row` 的编码；非数值、非有限值和不完整行报错，不插值或手工补数。
4. **重复运行稳定性**：固定 SVG `hashsalt` 并移除 SVG/PDF 动态日期元数据；自动创建嵌套输出目录。相同规格的两次 SVG 渲染可字节级一致。
5. **额外结构检查**：新增实体 ID 唯一性、数据编码唯一性和显式坐标画布边界检查；布局在没有显式 rank 时利用有向关系推导稳定顺序。
6. **导出检查进入结果**：检查 SVG/PNG/PDF 非空、SVG 含真实文本以及必要图层；失败记录写入 `render_report.json` 和 `result.json`。

## 既有科学绘图能力

- 基因、蛋白、复合物、家族和细胞类型分别记录 canonical、alias、species、kind、role、compartment 和 source。
- activation、inhibition、phosphorylation、dephosphorylation、ubiquitination、acetylation、methylation、binding、recruitment、transport、containment、cleavage、degradation 具有明确视觉语义。
- 反向/双向边、反馈弧、证据强度、不确定标记、动态图例和单位色标均由规格驱动。
- 跨区室非 transport 关系及受体/转录因子区室位置作为生物学复核项，不静默改写。
- `edit` 对实体、关系、数据、区室、图例和布局记录 reason、before/after 和 source，原规格不被覆盖。

## 依赖

- Python 3.8+、matplotlib（scientific-python）。
- 读取论文图稿时使用运行时 PDF/OCR 工具；字体回退使用 `font-discovery`。
- 数据导入只依赖 Python 标准库，不依赖个人文件或未说明服务。

## 推荐调用

```bash
python3 scripts/pathway_workbench.py scaffold --out pathway.schema.json
```

有源数据表时：

```bash
python3 scripts/pathway_workbench.py import-data source_data.csv \
  --entity-column entity --value-column expression \
  --metric expression --unit fold --source source_data \
  --entity-map entity_map.json > imported_encoding.json
```

模型将真实材料转换为 `pathway_spec.json`，并把导入的 `data_encoding` 合并进去。完成后一键交付：

```bash
python3 scripts/pathway_workbench.py run pathway_spec.json \
  --case /input/case.json --out-dir /app/output
```

局部修订：

```bash
python3 scripts/pathway_workbench.py edit pathway_spec.json edits.json --out pathway_edited.json
python3 scripts/pathway_workbench.py run pathway_edited.json --case /input/case.json --out-dir /app/output
```

## 本地回归测试（非平台固定案例）

合成规格包含 4 个区室、5 个实体、6 条关系和 3 个表达量编码：

- CSV 导入 3 行，数值、单位和行级来源均与源表一致；
- 完整契约案例自动写出 8 个结果文件，`validation_pass=true`，导出检查全部通过，状态为 `success`；
- 故意缺少 `export_files/custom_note` 时，两个字段保留为空，状态为 `partial` 并列出待补字段；
- 相同规格两次 SVG 渲染 SHA256 均为 `44317984c72cce7a742641245c2c38e6ed65567c773578d98bedec5cc0201002`；
- 实际查看 PNG，确认标题、区室、反馈弧、关系图例、色标和深色节点标签可读。

这些测试验证工具行为和交付完整性，不是组织方固定案例、白板或本轮成绩。

## 限制与自查

- 模型负责科学阅读、命名归一、关系方向和区室判断；结构校验不等于生物学证明。
- 密集分支和复杂复合物仍可需要显式 `rank/x/y` 或拆图；最终必须查看 PNG/PDF。
- 数据导入不重算统计显著性，也不推断缺失值。
- `success` 表示给定规格通过结构与导出检查，不表示平台科学评审必然满分。
- 交付前检查 `result.json` 的 `case_id`、全部契约字段、状态、来源、不确定性、变更记录，以及 SVG/PNG/PDF、spec、mapping、validate 和 render report 是否齐备。