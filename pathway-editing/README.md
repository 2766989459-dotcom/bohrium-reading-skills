# weekly-skill：生物机制与通路图绘制 Skill（6.0）

将机制文本、论文 PDF、CSV/JSON 观察数据或实际 supplied SVG 转为可编辑、可导出、可审计的 pathway 交付。模型阅读真实材料并声明科学内容；工具负责确定性的结构检查、绘制、保留式编辑、来源审核、真实导出与当前运行隔离。

## 历史成绩与本轮目标

| 版本/运行 | 实际分数 | 说明 |
|-|-:|-|
| v1 Attempt151489 | 55.6667 | 历史基线 |
| v2 Attempt151700 | 65.3333 | 历史改进 |
| v3 Attempt152066 | **66.6667** | 历史最佳；本轮从该 zip 的精确资源起步 |
| v3 精确重交 | 60.3333 / 66.3333 | 两次实际重交，说明分数有波动 |
| v4 | 59.0 | 回退 |
| v5 | 61.0 | 当前 weekly-skill 的已知成绩；已完整备份 |
| v6 | 未提交、无分数 | 本轮 focused revision |

**aspirational target = 75，不保证达到。** 没有逐项官方失分记录，不能把历史变化归因于单一功能。v5 回滚位于 `../rollback-v5-before-v6/`，v3 原始恢复资源位于 `../baseline-v3-restored/`。`GITHUB_URL.txt` 保持原公开链接；本轮未上传或提交，未修改原始日志，未使用网络/外部研究，`last30days` 设置仍 pending。

## 文件

| 文件 | 作用 |
|-|-|
| `SKILL.md` | 科学声明、生成、两类隔离编辑、来源、布局、导出、状态与限制 |
| `scripts/pathway_workbench.py` | `scaffold/render/validate/map/import-data/edit/edit-svg/check-exports/run` |
| `tests/test_pathway_workbench.py` | 从零编写的 32 个动态合成回归 |
| `SUBMISSION.md` | 精确改动、实测、预览修正、历史成绩与限制 |
| `REFERENCES.md` | 本轮证据边界与内部审计依据；无新增外部研究 |
| `GITHUB_URL.txt` | 原公开作品链接配置 |

## 快速开始

### 1. 普通生成与完整交付

```bash
python3 scripts/pathway_workbench.py scaffold --mode generate --out pathway_spec.json
# 模型按真实材料填写实体、关系、区室、数据、来源和布局；删除未用占位符
python3 scripts/pathway_workbench.py validate pathway_spec.json --input-root /input --out validate.json
python3 scripts/pathway_workbench.py map pathway_spec.json --input-root /input --out mapping.json
python3 scripts/pathway_workbench.py render pathway_spec.json --input-root /input --out-prefix work/pathway
python3 scripts/pathway_workbench.py run pathway_spec.json \
  --case /input/case.json --task /input/task.md --input-root /input \
  --work-dir work --out-dir output
```

普通生成只依赖 Matplotlib 与标准库。Pillow、Poppler、pypdf 仅增强检查，不是生成门槛。每次 `run` 在空暂存目录生成全部产物，检查后原子交换发布；失败重跑不会扫描或引用旧 SVG/PNG/PDF。

### 2. v3 JSON-spec 编辑

```bash
python3 scripts/pathway_workbench.py edit pathway_spec.json edits.json \
  --input-root /input --out pathway_edited.json
python3 scripts/pathway_workbench.py run pathway_edited.json \
  --case /input/case.json --input-root /input --out-dir output
```

`update_relation/remove_relation` 支持可选 `direction` 选择器；零匹配和多匹配都失败。每项操作要求 reason 并记录 before/after，原规格不覆盖。`edit` 不再承担实际 SVG 编辑。

### 3. 隔离的实际 supplied SVG 编辑

```bash
python3 scripts/pathway_workbench.py scaffold --mode edit --out edit_spec.json
python3 scripts/pathway_workbench.py edit-svg edit_spec.json --input-root /input \
  --out-prefix work/edited/pathway --report work/edited/edit_report.json
```

必须显式 `mode: "edit"`。支持 `set_text/set_attribute/set_style/move`；操作 ID 和 XML target ID 必须唯一，expected-old 与可选源哈希锁始终有效，编辑始终原子。非目标 XML 节点必须保留。PNG/PDF 从编辑后的真实 SVG 转换；转换器缺失/失败会产生 partial、null 缺失产物和非零 CLI，不运行安装命令，也不会退回 Matplotlib 伪造“实际 SVG 导出”。

### 4. 观察数据导入

```bash
python3 scripts/pathway_workbench.py import-data /input/values.csv \
  --entity-column entity --value-column value --unit-column unit \
  --metric abundance --source TABLE --out imported.json
```

把 `data_encoding` 和 `sources` 一起合并。每行带文件哈希、引文和行号/JSON pointer；非数值、非有限值、缺单位或不完整行失败，不插值。

## 6.0 高置信度修正

### 交付与状态

- scaffold 不再插入 `visual_review.passed=false`；未提供复核是 `not_provided`，可与技术 success 共存。
- 当前运行空目录暂存 + 原子目录交换；malformed spec 也写全原始 output_contract 字段和 failed 状态。
- 契约覆盖按值判断：null、未映射和缺失当前产物均 incomplete；自定义键必须由 `result_fields` 显式给出，不做宽泛子串映射。
- 混合编码、转换失败或显式复核过期不会误报 success；run 的 success/partial/failed 分别返回 0/3/2。

### 科学图形与布局

- 保留 v3 的 8.2 pt 实体字、11 pt 标题、8.5 pt 区室字；英文按词换行，CJK/极端 token 可硬换行，节点尺寸随内容调整。
- 抑制关系用真实垂直 T 端：forward 在 to、backward 在 from、bidirectional 两端；没有箭头。自环位于实际节点边界外，标签显式偏移。
- 动态图例根据实际边生成；仅 missing legend 的旧硬门槛被放宽，未知端点、重复 ID/边、非法方向等仍失败。
- 画布/DPI/rank/坐标/像素分配和 source_policy 在创建输出前检查。

### 数据与来源

- 不同 `(metric,unit)` 永不共用色标或默认第一项；可用精确 `primary_encoding` 选主组，其他组披露并使结果 partial；未选主组则不画共享色标。
- 单值色标为单色且只标真实值 tick。
- 已知来源值/单位不匹配的数据不绘制；advisory 未核验值若绘制会明确标 `unverified`。
- 默认 advisory、可选 strict；非法 source_policy 不再静默变 advisory。来源核验按运行缓存，避免重复 PDF 提取。

## 状态不是科学背书

- `success`：当前技术产物、结构、核心导出、case_id 与契约值完整；不表示科学正确、全部来源已核验、已视觉复核或 SBGN 合规。
- `partial`：有部分当前产物，但存在混合单位/不匹配排除、转换、导出、结构、契约或显式复核缺口。
- `failed`：输入/流水线失败或原子回滚后没有当前 SVG；仍写完整结果骨架。
- `unjudgeable`：模型明确认定材料不足以形成可辩护图稿并给出理由。

核心 `pass` 与深度 `inspection_complete` 分离。最终仍应实际查看 PNG/PDF 栅格预览并复核科学语义。

## 回归与实际预览

```bash
python3 -m py_compile scripts/pathway_workbench.py tests/test_pathway_workbench.py
python3 tests/test_pathway_workbench.py
```

当前为 **32 个测试全部通过**（含一个在有转换器时实际执行的成功 SVG 导出测试；无转换器环境可单独 skip）。另实际查看了复杂合成 PNG 和 PDF 栅格预览，以及实际 SVG 编辑后的转换 PNG。预览发现英文长词被拆开、自反馈环过小且可能被宽节点遮住，随后改为保留普通单词、按实际节点尺寸布置自环和连线，并重新查看确认。详见 `SUBMISSION.md`。

## 限制

- 密集网络仍可能需要显式坐标或拆图；Matplotlib 正交/折线不保证全局无交叉。
- 来源匹配不证明模型选对了实体/方向；结构通过不等于科学正确。
- 实际 SVG 编辑不支持隐式复杂增删、嵌套文本猜测或路径文字恢复。
- 无 CJK 字体时明确警告但不安装字体，字形可能缺失；无 SVG 转换器时只交付当前编辑 SVG 和诚实 partial。
- PDF 可提取文本不等于整份 PDF 完全可编辑；可访问性措施不是完整 WCAG 认证，语义声明不是 SBGN 合规验证。
- 本地合成测试和预览不是正式案例、预置答案或平台分数；v6 尚未提交，75 仅为目标。
