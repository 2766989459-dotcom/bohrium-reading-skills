# weekly-skill：生物机制与通路图绘制 Skill（5.0）

将机制文本、论文 PDF、CSV/JSON 观察数据或既有 SVG 转为可编辑、可导出、可审计的 pathway 交付。科学实体、关系、方向与区室由模型阅读真实材料后声明；工具检查结构、来源锚点、XML 保留和真实导出，不代替科学评审。

## 回滚—改进策略

| 版本 | 真实分数 | 本版决策 |
|-|-:|-|
| v1 | 55.6667 | 历史基线 |
| v2 | 65.3333 | 历史改进 |
| v3 | 66.6667 | **最佳；先恢复其资源与 JSON-spec 编辑路径** |
| v4 | 59.0 | **回退；不原样继承强制 source/visual 门槛** |
| v5 | 未提交、无新分数 | 有选择合并并做低风险语义、布局、可访问性与真实导出改进 |

用户目标为 80，但没有逐项失分依据，也不保证新版达到该目标。v4 备份保留在工作目录的 `rollback-v4-before-v5`，v3 恢复基线保留在 `baseline-v3-restored`；这些不是 Skill 运行资源。没有改动 `raw-messages.jsonl`，没有 GitHub 上传或提交。

## 文件

| 文件 | 作用 |
|-|-|
| `SKILL.md` | 完整生成、两类编辑、来源策略、布局、可访问性、导出和状态契约 |
| `scripts/pathway_workbench.py` | `scaffold/render/validate/map/edit/import-data/check-exports/run` |
| `tests/test_pathway_workbench.py` | 11 个动态合成回归；不含正式案例、预置答案或平台成绩 |
| `SUBMISSION.md` | 回滚比较、实质改动、实测范围和限制 |
| `REFERENCES.md` | 每项网络资料对应的具体改动及未实现范围 |
| `GITHUB_URL.txt` | 提交目录原有链接配置，未用于上传 |

所有随 Skill 提供的资源均为 UTF-8 文本；运行时生成 SVG/PNG/PDF/DOT。

## 快速开始

### 1. 生成与完整交付

```bash
python3 scripts/pathway_workbench.py scaffold --mode generate --out pathway_spec.json
# 模型读取真实材料后填写实体、关系、区室、数据、语义视图和布局
python3 scripts/pathway_workbench.py validate pathway_spec.json --input-root /input --out validate.json
python3 scripts/pathway_workbench.py render pathway_spec.json --input-root /input --out-prefix work/pathway
python3 scripts/pathway_workbench.py run pathway_spec.json \
  --case /input/case.json --task /input/task.md --input-root /input \
  --work-dir work --out-dir output
```

生成真实的分层 SVG、PNG、PDF 和可编辑 DOT，以及 spec、mapping、validate、render/export reports、source manifest、changes 和完整 `result.json`。

### 2. v3 JSON-spec 编辑

```bash
python3 scripts/pathway_workbench.py edit pathway_spec.json edits.json --out pathway_edited.json
python3 scripts/pathway_workbench.py run pathway_edited.json \
  --case /input/case.json --input-root /input --out-dir output
```

此模式保留 before/after、reason 和 edit history；不是对 supplied SVG 文件的伪装编辑。

### 3. 实际 supplied SVG 编辑

```bash
python3 scripts/pathway_workbench.py scaffold --mode edit --out edit_spec.json
python3 scripts/pathway_workbench.py edit edit_spec.json --input-root /input \
  --out-prefix work/edited/pathway --report work/edited/edit_report.json
```

支持 `set_text`、`set_attribute`、`set_style`、`move`。所有操作按唯一 XML ID 定位并要求 expected-old 保护；默认任一操作失败即全量回滚。成功后比较所有直接 XML 节点和 ID，PNG/PDF 从编辑后的实际 SVG 转换。

### 4. 观察数据导入

```bash
python3 scripts/pathway_workbench.py import-data /input/values.csv \
  --entity-column entity --value-column value --unit-column unit \
  --metric abundance --source TABLE --out imported.json
```

把 `data_encoding` 与 `sources` 一并合并进规格。每个观察值带行号或 JSON pointer、引文和文件哈希；不完整、非数值、非有限值不会插值或补造。

## 5.0 实质能力

### 语义视图而不伪称合规

- `map_language=custom|activity_flow|process_description|entity_relationship`，兼容 AF/PD/ER 缩写。
- 语义类型扩展至 activity/process、小分子/代谢物、RNA/DNA、phenotype 等；关系扩展至必要刺激、催化、转录、翻译、解离、转运/转位、状态转换、消耗/生成等。
- `language_fit_review` 提示 AF/PD/ER 选型，不自动改写生物学。
- 所有报告明确 `sbgn_compliance_claimed=false`；没有完整 glyph、PD 二分约束、ER hyperedge、完整语义验证或 SBGN-ML。

### 拓扑与布局

- `rankdir=LR|RL|TB|BT`，DAG 部分使用稳定最长路径秩，反馈环不反复累积秩。
- 区室带随主方向旋转；互惠边、反向边、自反馈和平行边分离。
- `splines=curved|polyline|ortho|line`；平行/互惠边在需要时使用弧形回退，避免完全重合。
- `pathway.dot` 保留真实拓扑、方向、区室、rankdir 和 splines，供 Graphviz 继续编辑；Matplotlib 路由不冒充 Graphviz 完整避障。

### 可访问性与真实可编辑导出

- SVG 保持真实 `<text>` 和唯一语义 ID，PDF 使用 TrueType 42；DOT 是额外拓扑源文件。
- SVG 根含 `role="img"`、`aria-labelledby`、真实 `<title>/<desc>`；实体/关系带语义 data 属性。
- 标签按 WCAG 相对亮度选择黑/白高对比色；普通图面文字 5–7 pt，优先 Arial/Helvetica。
- 颜色与箭头/T 端、标签、线型共同编码；不确定边同时使用虚线和 `?`。
- 图例按实际关系动态补齐；不同指标/单位不共用色标；单值色标明确标记，避免伪造范围。

### 有选择保留 v4，而非复制门槛

默认 `source_policy=advisory`：

- 来源文件、引文、定位、哈希和三态绑定仍完整报告；
- 缺口进入 `mapping.json`、`source_manifest.json`、`validate.json` 和 `uncertainty`；
- 普通生成/目标化编辑不会仅因来源或视觉复核缺失而无法交付；
- 不得把未核验声明表述成已证实事实。

`source_policy=strict` 可恢复来源、引文及值/单位硬门槛。视觉复核未提供时为 `not_provided`，可取得技术 `success`；显式提供但失败或哈希过期时为 `partial`。实际 SVG 的 expected-old、原子回滚和非目标保留始终有效。

## 状态含义

- `success`：技术产物、结构、核心导出、case_id 和 output_contract 完整；不表示科学正确、来源全部核验、已视觉复核或 SBGN 合规。
- `partial`：有部分产物，但存在结构、核心导出、契约或显式复核缺口。
- `failed`：输入/流水线失败或回滚后没有 SVG；仍尽量写完整结果骨架。
- `unjudgeable`：模型明确认定材料不足以形成可辩护图稿并给出理由。

核心导出 `pass` 与深度 `inspection_complete` 分开。缺少 Poppler/Pillow 等可选工具会如实降低检查级别，不写成完整检查，也不把仅有工具缺失误报为图稿不存在。

## 合成回归与基线比较

```bash
python3 tests/test_pathway_workbench.py
```

覆盖：

1. text/CSV/JSON/PDF 来源定位、指针、哈希和观察值导入；
2. 新生成图 SVG/PNG/PDF/DOT、完整契约和真实导出检查；
3. AF 别名、语义类型、非 SBGN 合规声明和动态图例；
4. 四种 rankdir、边方向、路由、对比度和 SVG 可访问性；
5. v3 JSON-spec API/CLI 编辑；
6. 实际 SVG 文本/样式编辑、非目标保留和再导出；
7. expected-old 失败后的原子回滚；
8. advisory 普通交付、strict 来源失败和编辑警告；
9. 可选、有效及过期视觉复核；
10. 混合单位、单值色标和动态图例；
11. 非法输入的诚实失败结果。

另用同一临时合成输入直接加载恢复后的 v3、备份 v4 和当前 v5：该输入故意含空 legend 和未注册来源标签，v3 与 v4 均为 `partial/validation_pass=false`，v5 为 `success/validation_pass=true`，同时明确 `missing=1` 和 `visual_review=not_provided`。这证明门槛和交付行为变化，不是正式案例或提分证据。实际比较摘要保存在上级工作目录 `synthetic-version-comparison.json`。

## 限制

- 密集通路仍可能需要显式坐标或拆图；正交连接不保证全局无交叉。
- 保留式 SVG 编辑不支持隐式复杂增删、嵌套文本猜测或路径化文字转文本。
- PDF 可提取文字、SVG 可编辑文字和 PDF 全部可编辑性不是同一件事；报告不会混称。
- 来源匹配只证明锚点位于指定材料范围，不证明模型选对了实体或边。
- 可访问性改进不是完整 WCAG 认证，语义声明不是 SBGN 合规验证。
- 本地合成回归不构成平台成绩。正式效果只能由重新评测确定；本次未重新提交。
