---
name: weekly-skill
description: 生物机制与通路图绘制 6.0。以 Matplotlib 和标准库生成确定性、可编辑的分层 SVG/PNG/PDF/DOT；保留 v3 JSON-spec 编辑；提供隔离的实际 SVG edit-svg 模式；支持方向明确的激活/抑制/自反馈、动态图例、长标签换行、CJK 字体警告、单位安全的数据编码、来源锚点 advisory/strict 审核，以及当前运行暂存、原子发布和值感知的完整 output_contract 结果。
---

# 生物机制与通路图绘制 Skill（6.0）

把真实机制材料、观察数据或既有 SVG 转换为可复核、可编辑、可重新导出的通路图。模型负责科学阅读与判断；`scripts/pathway_workbench.py` 负责确定性的结构检查、绘图、编辑、导出与留痕。**结构通过、来源锚点匹配、文件可打开或 `status=success` 都不等于生物学正确，也不等于 SBGN 合规。**

## 1. 修订边界与目标

6.0 从 `playground-arm-v3.zip` 的最佳 v3 资源起步，保留其公开命令、较大字体和 JSON-spec 留痕编辑，只针对只读审计中可确定的工程缺口修订。原 v5 完整保存在工作目录 `rollback-v5-before-v6`。本轮目标是 aspirational 75，**不是分数保证**；历史成绩只用于回滚决策，详见 `SUBMISSION.md`。

本轮未使用网络或外部研究，未设置 `last30days`，未上传、提交或编辑原始日志。所有随 Skill 提供的资源均为文本；图稿由实际案例运行时生成。

## 2. 两种任务与两种编辑必须分开

- **生成**：信号通路、分子机制、复合物/家族、跨膜与跨区室转运、并行分支、反馈环及有限观察值编码。
- **JSON-spec 编辑**：`edit BASE EDITS --out EDITED`，对实体、关系、数据、区室、图例和布局记录 reason/before/after。
- **实际 supplied SVG 编辑**：只使用 `edit-svg`，或 `run` 中显式 `mode: "edit"`。仅有 `source_svg` 字段不会把普通生成偷偷切换为 SVG 编辑。
- 不负责统计推断、实验设计或论文写作；不补造材料中没有的实体、方向、区室、数值或单位。

## 3. 输入、输出与最小依赖

读取 `/input/case.json`、可选 `/input/task.md` 和实际材料；中间件可放 `/app/work`，交付放 `/app/output`。来源文件和 `source_svg` 均相对于 `--input-root`；绝对路径也必须位于该根目录内，拒绝路径逃逸。

普通生成只需要 **Python 3.8+ 与 Matplotlib**；结构检查、PNG/PDF 签名、SVG XML 和哈希使用标准库。Pillow 可增强 PNG 像素检查，Poppler/pypdf 可增强 PDF 解析、字体和栅格检查；缺少它们不会抹杀真实导出，也不会被写成深度检查已完成。实际 SVG 的 PNG/PDF 转换可依次尝试 CairoSVG、Inkscape、rsvg-convert、ImageMagick；每格式最多 4 次、外部命令各 30 秒超时，**不在运行时安装任何工具**。

标准输出：

| 文件 | 内容 |
|-|-|
| `result.json` | case_id、全部原始 output_contract 字段、值感知覆盖、状态、来源、限制、变更与检查 |
| `pathway.svg` | 当前运行新生成的真实文本分层 SVG，或实际 supplied SVG 的保留式编辑结果 |
| `pathway.png`、`pathway.pdf` | 当前图稿预览/导出；实际 SVG 模式必须从编辑后的真实 XML 转换 |
| `pathway.dot` | 仅新生成图的真实 Graphviz 拓扑伴随文件；SVG 编辑不伪造 DOT |
| `pathway_spec.json` | 当前规格 |
| `mapping.json`、`source_manifest.json` | 实体/关系/数据/操作的来源绑定与缓存后的审核结果 |
| `validate.json` | 科学结构、布局、来源、单位和编辑检查 |
| `render_report.json`、`export_checks.json` | 渲染语义、编码披露、文件签名及可选深度检查 |
| `changes.json` | 实际变更、old/new、理由和保留结果 |
| `visual_review.json` | 仅在实际提供复核时写入，绑定当前导出哈希 |

## 4. Scaffold 不产生“失败复核”

```bash
python3 scripts/pathway_workbench.py scaffold --mode generate --out /app/work/pathway_spec.json
# 实际 SVG 模板：
python3 scripts/pathway_workbench.py scaffold --mode edit --out /app/work/edit_spec.json
```

Scaffold **不包含** `visual_review`，因此未复核不会变成显式失败。只有模型/人实际查看图稿后才添加复核记录。模板中的占位符必须根据真实材料替换或删除，不能直接当科学事实。

来源注册示例：

```json
{
  "id": "S1", "file": "paper.pdf", "quote": "<逐字文本>",
  "page": 3, "sha256": "<可选实际 SHA-256>",
  "locator": {"lines": [10, 12]}, "json_pointer": "/rows/0"
}
```

text/Markdown/CSV 使用 UTF-8 和一基行号；JSON 使用 RFC 6901 风格 pointer；PDF 使用一基页码。引文按空白归一化后精确匹配。`verified/unverified/missing` 均写入报告；同一 SourceBinder 每次运行只核验一次来源，避免重复 PDF/文件提取。

- 默认 `source_policy: "advisory"`：缺口可见但不阻断普通技术交付；未核验信息不得称为已证实。
- 可选 `strict`：来源、定位和值/单位绑定成为硬门槛。
- 其他值是非法输入，不会静默回退到 advisory。
- 已知值或单位与已核验引文不符时，该编码不绘制，结果披露为 partial；引文不足但 advisory 的编码可绘制，报告中必须标 `unverified`。

## 5. 新通路规格

```json
{
  "schema_version": "pathway-workbench/6.0",
  "mode": "generate",
  "source_policy": "advisory",
  "title": "<真实图题>",
  "entities": [], "relations": [], "compartments": [],
  "data_encoding": [], "legend": [],
  "layout": {"width": 8.0, "height": 5.5, "dpi": 300, "rankdir": "LR", "splines": "curved"},
  "result_fields": {"<案例特有 output_contract key>": "<显式值>"}
}
```

### 5.1 实体、关系和区室

- `entities[]`：`id/label/canonical/kind/source`，可给 `aliases/species/role/compartment/rank/x/y`。`kind` 支持 gene、protein、complex、family、cell_type、small_molecule/metabolite、rna/dna、activity、phenotype、process、other；基因斜体，蛋白不斜体。
- `relations[]`：`from/to/type/direction/evidence_strength/source`。支持 activation、inhibition、binding、recruitment、transport、containment、cleavage、degradation，以及 necessary_stimulation、catalysis、transcription、translation、translocation、dissociation、state_transition、consumption、production 等。
- `direction=forward|backward|bidirectional`。激活等有向类型使用箭头；**抑制在真实终点绘制垂直 T 端，不用箭头冒充**。forward 在 `to`，backward 在 `from`，bidirectional 两端均为 T。自反馈环放在实际节点边界外，标签不使用退化中点而显式偏移。
- `compartments[]`：`id/label/order/source`。ID 必须存在且唯一，order 必须有限；实体引用的区室必须已声明。跨区室非 transport/translocation 边只提示科学复核，不自动改写机制。
- `map_language=custom|activity_flow|process_description|entity_relationship`（兼容 AF/PD/ER）只是语义意图。报告始终写 `sbgn_compliance_claimed=false`；没有完整 glyph、PD/ER 约束、语义验证或 SBGN-ML。

### 5.2 布局与可读性

`rankdir=LR|RL|TB|BT`；`splines=curved|polyline|ortho|line`。DAG 部分使用稳定最长路径秩，反馈环不反复累积；互惠和平行边分离。`polyline/ortho` 是 Matplotlib 连接样式，不冒充 Graphviz 全局避障。密集网络可给有限、非负 rank 及画布内有限 x/y，必要时应拆图。

保留 v3 较大字体：实体 8.2 pt、标题 11 pt、区室 8.5 pt、关系短标注 6.5 pt。普通英文长标签按词换行，不随意拆开单词；CJK 连续文本和极端长 token 可硬换行。节点随换行增高/增宽，连线使用实际节点边界。检测到 CJK 而找不到已知 CJK 字体时，在 render report 和 uncertainty 中明确警告；缺字形不是科学核验通过。

SVG 保留真实 `<text>`、唯一语义 ID、`role=img`、`<title>/<desc>` 与 data 属性；PDF 使用 TrueType 42。标签按相对亮度选黑/白较高对比色；颜色与端点、文字和线型冗余编码。上述不是完整 WCAG 认证。

### 5.3 单位安全的数据编码

`data_encoding[]` 每项为 `entity/metric/value/unit/source`，只接受有限数值。以精确的 `(metric, unit)` 分组：

- 单一组可自动使用该组比例。
- 混合组时，必须给 `primary_encoding: {"metric": "...", "unit": "..."}` 才绘制该明确主组；其他组不共用比例。
- 混合组未给 primary 时不绘制任何共享色标，**不会偷偷选择第一项**。
- 无论是否选择 primary，混合组均清楚披露并使 `run` 至多为 `partial`；被排除项及原因写入 render report。
- 单值色标为单色，只给真实值一个 tick，并标 `single value`，不伪造范围。
- 已知来源不匹配值被排除；未核验 advisory 值按 `unverified` 标记，不称为 verified。

### 5.4 观察值导入

```bash
python3 scripts/pathway_workbench.py import-data /input/source.csv \
  --entity-column entity --value-column value --unit-column unit \
  --metric abundance --source TABLE --out /app/work/imported.json
```

也可用 `--unit fold` 固定单位。把输出中的 `data_encoding` **和 `sources` 一并合并**进规格。每行生成来源 ID、文件哈希和行号/JSON pointer；不完整、非数值或非有限值失败，不插值。`--entity-map` 只做显式名称到规格 ID 的映射。

## 6. v3 兼容 JSON-spec 编辑

```json
{"operations": [
  {"op": "update_relation", "from": "a", "to": "b", "type": "activation",
   "direction": "backward", "fields": {"evidence_strength": "inferential"},
   "reason": "<修改理由>", "source": "S1"}
]}
```

```bash
python3 scripts/pathway_workbench.py edit /app/work/pathway_spec.json /app/work/edits.json \
  --input-root /input --out /app/work/pathway_edited.json
```

支持 `update_entity/add_entity/update_relation/add_relation/remove_relation/update_encoding/update_compartment/update_legend/update_layout`。`update_relation/remove_relation` 必须匹配 from/to/type，可选 `direction` 作为选择器；若匹配零条或多条即失败，不能把同端点同类型但方向不同的边一起修改/删除。每项需 reason，记录 before/after；输入规格不被覆盖。`--input-root` 用于来源复核，不错误使用当前 shell 目录。

## 7. 隔离的实际 SVG 编辑

```bash
python3 scripts/pathway_workbench.py edit-svg /app/work/edit_spec.json \
  --input-root /input --out-prefix /app/work/edited/pathway \
  --report /app/work/edited/edit_report.json
```

规格必须显式 `mode: "edit"`，含 `source_svg`、可选 `source_svg_sha256` 和 `operations`。所有操作始终原子执行，不支持 `atomic=false`：

| 操作 | 必要保护 |
|-|-|
| `set_text` | 唯一操作 id、唯一 target XML id、精确 `expected` 旧文本、新 value、reason |
| `set_attribute` | `name/value/expected`；禁止改 id 和 href |
| `set_style` | CSS `name/value/expected` 完整旧值 |
| `move` | 有限 dx/dy 和精确 `expected_transform` |

操作 ID 必须显式且唯一；源 SVG 的所有 XML ID 也必须唯一。所有操作先在内存应用；expected-old、哈希锁、目标唯一性或保留检查任一失败即全量回滚，不发布半成品，源字节不变。成功后比较所有非目标 XML 节点的 tag/attributes/text/tail 和 ID 集合。XML 前缀/序列化空白可能改变，不声称字节完全相同。

PNG/PDF 只从编辑后的实际 SVG 转换，不用实体规格重新画替代品。转换缺失/失败时状态为 partial、CLI 非零、缺失产物为 null；绝不把旧文件当本次导出。复杂增删节点、路径化文字转文本或全局重排不由此模式伪装完成。

## 8. 校验、渲染与导出

```bash
python3 scripts/pathway_workbench.py validate /app/work/pathway_spec.json --input-root /input --out /app/work/validate.json
python3 scripts/pathway_workbench.py map /app/work/pathway_spec.json --input-root /input --out /app/work/mapping.json
python3 scripts/pathway_workbench.py render /app/work/pathway_spec.json --input-root /input --out-prefix /app/work/pathway
```

渲染前硬性失败包括：实体/区室 ID 缺失或重复、未知端点、非法关系/方向、重复边、未知区室、非法数据、非有限或非正画布/DPI、非整数/过大 DPI、负的或非有限 rank、越界/非有限坐标、非法 source_policy，以及超像素分配。上限为 100 英寸/边、1200 DPI、单轴 32768 像素和总计 1 亿像素。渲染器先校验再创建输出文件。单独 `render` 也在空的 sibling stage 中生成整套 SVG/PNG/PDF/DOT，并以旧文件备份/恢复保护原子发布，失败不会留下半套新导出。

唯一放宽的旧矛盾检查是 missing legend：渲染器始终从实际关系补齐图例，用户无需重复声明；其他科学结构错误仍失败。

核心 `pass` 与 `inspection_complete` 分开。可选工具缺失会降低深度检查级别，不把仅有工具缺失误报为图稿不存在；非法签名、无效 SVG、普通生成缺真实文本等仍失败。仍应实际查看 PNG，尽可能查看 PDF 栅格预览，不能只凭 `pass` 代替科学复核。

## 9. 一键运行、当前运行隔离与状态

```bash
python3 scripts/pathway_workbench.py run /app/work/pathway_spec.json \
  --case /input/case.json --task /input/task.md --input-root /input \
  --work-dir /app/work --out-dir /app/output
```

`--task`、`--work-dir` 和 `--visual-review` 均可省略。`run` 每次在输出目录旁创建全新空暂存目录，所有检查只读取该暂存目录中的本次产物；完成后用目录交换原子发布，失败时恢复旧目录。失败/畸形输入也发布本次诚实的 failed 结果，旧 SVG/PNG/PDF 不会在新 result 中复活。

契约规则：

- 保留 output_contract 的每个原字段；标准字段只映射确切已知键。
- 任意自定义键必须由 `result_fields` 显式提供，**不按名称是否含 svg/source/output 等子串猜测**。
- null、未映射、标准产物缺失或声明的文件路径不存在都进入 `output_contract_coverage.incomplete`。
- 字段“存在但值为 null”不等于完整； malformed spec 也尽量写全契约字段和 failed 状态。

状态：

- `success`：当前技术产物、科学结构、核心导出、case_id 和契约值完整，无流水线错误；若显式提供视觉复核也必须匹配当前哈希。不代表科学正确、来源全核验或 SBGN 合规。
- `partial`：有部分当前产物，但存在混合单位披露、来源不匹配排除、转换/导出、结构、契约或显式复核缺口。
- `failed`：输入/流水线失败，或原子回滚后无本次 SVG；仍写完整结果骨架。
- `unjudgeable`：模型明确判定材料不足或矛盾到无法形成可辩护图稿，并给理由。

CLI 对 success 返回 0，对 partial 返回 3，对 failed/输入异常返回 2；validate/render/edit-svg 同样以非零指示未完整完成。最后重新打开当前 `result.json` 和 PNG，确认它们属于同一运行。

## 10. 合成回归

```bash
python3 tests/test_pathway_workbench.py
```

从零编写的动态合成测试覆盖 scaffold-to-run、无视觉复核、失败重跑与畸形 JSON、null/自定义契约、动态图例、混合单位与单值色标、三种抑制方向、自环、非法区室/布局/来源策略、关系方向选择与歧义拒绝、input-root、实际 SVG 原子性/哈希/保留/转换、缺失转换器、可选依赖、来源缓存、确定性、长标签/CJK 和导入。测试不含正式案例、预置科学答案或平台成绩。

## 11. 限制

- 模型仍需阅读真实材料并作科学判断；来源锚点只证明文字位置，不证明选对了实体或关系。
- 密集通路仍可能需要显式坐标或拆图；正交路由不保证全局无交叉。
- 实际 SVG 编辑不支持隐式复杂增删、嵌套文本猜测或路径文字恢复；转换依赖可选外部工具。
- PDF 可提取文字、SVG 可编辑文字与整份 PDF 完全可编辑不是同一回事。
- CJK 字体缺失会明确警告，但工具不在运行时安装字体；无字体环境的字形可能缺失。
- 可访问性措施不是完整 WCAG 认证，语义声明不是 SBGN 合规验证。
- 本地合成回归和预览检查不构成平台成绩；aspirational 75 无保证，正式效果只能由重新评测确定。
