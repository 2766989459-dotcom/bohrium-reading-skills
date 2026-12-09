# 生物机制与通路图绘制 Skill：5.0 修订与验证说明

## 1. 回滚—改进决策

真实历史结果为 v1 55.6667、v2 65.3333、v3 66.6667（最佳）、v4 59.0（回退）。用户目标 80 不是结果承诺；没有逐项评审记录，不能把历史升分或回退归因于某一个功能。

执行顺序：

1. 从 `playground-arm-v3.zip` 的 `skills/weekly-skill/` 条目恢复 v3 的 `SKILL.md`、`README.md`、`SUBMISSION.md`、`GITHUB_URL.txt` 和 `scripts/pathway_workbench.py`。
2. 在覆盖前把当前 v4 完整保存到 `../rollback-v4-before-v5/`，并把恢复后的 v3 保存到 `../baseline-v3-restored/`。
3. 比较 v3/v4 API 和校验行为。恢复后的 v3 不能直接运行当时的 v4 测试：v3 没有 SourceBinder、实际 SVG 编辑、export inspection 等 API；v4 则移除了 v3 的 JSON-spec 编辑路径，并把来源与视觉复核纳入强制成功门槛。
4. 以恢复基线为决策起点，有选择合并 v4 能力，而不是原样保留 v4。5.0 同时支持 v3 JSON-spec 编辑和 v4 实际 supplied SVG 编辑。

## 2. 实质改动

### 保留并扩展 v3

- 恢复 `edit BASE_SPEC EDITS --out EDITED_SPEC`，支持实体、关系、编码、区室、图例和布局的 reason/before/after 留痕。
- 保留完整 output_contract、动态关系图例、真实 SVG/PNG/PDF 和确定性输出。
- 用户不再因空 `legend[]` 而失败：图例根据实际关系自动补齐，自定义标签只负责覆盖显示名。

### 有选择保留 v4

- 保留真实 text/CSV/JSON/PDF 来源解析、逐字引文、行号/JSON pointer/PDF 页码、SHA-256 和 verified/unverified/missing 三态。
- 保留实际 supplied SVG 的 `set_text/set_attribute/set_style/move`、expected-old、唯一 ID、原子回滚、非目标节点保留和真实再导出。
- 保留 PNG/PDF/SVG 文件检查、changes/result/source manifest 和显式失败结果。
- 默认改为 `source_policy=advisory`：证据缺口详细报告但不抹除普通技术交付；`strict` 为可选硬门槛。
- 视觉复核改为可选增强：未提供不阻断技术 success，但不声称看过；显式提供却失败/过期时为 partial。
- 核心文件 `pass` 与深度 `inspection_complete` 分离，避免仅因缺少 Poppler/Pillow 而把真实导出判作不存在。解析失败、非法结构、核心导出失败仍然失败。

### 通路语义与拓扑

- 新增 AF/PD/ER/custom 声明及互补语言适配提示；所有报告明确不作 full SBGN compliance 声明。
- 新增 activity/process、小分子/代谢物、RNA/DNA、phenotype 等实体类型和更多明确关系类型。
- 用 DAG 部分的稳定最长路径秩替代反复松弛；反馈环保持稳定秩。
- 支持 LR/RL/TB/BT，区室带随方向旋转；互惠、反向、自反馈和平行边有分离路由。
- 支持 curved/polyline/ortho/line。SVG/PNG/PDF 由 Matplotlib 生成，不把其连接样式冒充 Graphviz 完整避障。

### 可访问性与真实可编辑导出

- 新增真实 `pathway.dot`，包含拓扑、方向、区室、rankdir 和 splines，供 Graphviz 编辑；actual-SVG 编辑不伪造 DOT。
- SVG 保留真实文字与唯一语义 ID，新增 `role=img`、`aria-labelledby`、`<title>/<desc>` 和实体/关系 data 属性。
- PDF 保持 TrueType 42；普通图面文字 5–7 pt，标准 sans-serif 字体优先。
- 标签按 WCAG 相对亮度选择黑/白高对比色；颜色与形状、箭头/T 端、线型、文字共同编码。
- 不同 metric/unit 不共用色标；单值色标明确标记且只显示真实值刻度。

具体网络资料与改动一一对应见 `REFERENCES.md`。本次 `web_fetch` 不可用，只有任务 URL、搜索摘要/检索文本和论文元数据/摘要，未声称阅读全文。

## 3. 实际合成验证

运行：

```bash
python3 -m py_compile scripts/pathway_workbench.py tests/test_pathway_workbench.py
python3 tests/test_pathway_workbench.py
```

当前结果：**11 个测试全部通过（OK）**。测试动态创建临时合成材料，实际执行：

- text、CSV、JSON、PDF 来源解析及观察值导入；
- 新图 SVG/PNG/PDF/DOT 生成、解析、像素/字体/可用栅格检查和完整契约；
- 四种 rankdir、布局方向、关系类型、动态图例和混合单位处理；
- WCAG 对比度计算、SVG accessible name/description 和语义属性；
- Graphviz 可用时真实执行 `dot -Tsvg` 验证 DOT；
- v3 JSON-spec API 与 CLI 兼容编辑；
- 实际 supplied SVG 文本/样式编辑、非目标保留和 PNG/PDF 再导出；
- 第二操作 expected-old 不符时原子回滚且源文件哈希不变；
- advisory 下交付并显示证据警告，strict 下来源/引文失败；
- 未提供、有效及过期视觉复核的不同状态；
- 非法 JSON 输入仍写契约完整的 failed result。

另外实际查看了一个 TB/ortho 合成 PNG，确认标题、两个区室、节点文字、直角连线、箭头、动态图例和色标可见；据此把单值色标改为单一真实刻度并标记 `single value`。

这些均为软件合成回归，不是正式案例、组织方白板、科学结论或新平台分数。

## 4. 同输入版本比较

用同一临时合成规格直接加载 v3、v4、v5。该规格故意包含空 legend 和未注册来源标签：

| 版本 | 实测状态 | validation_pass | 说明 |
|-|-|-|-|
| v3 | partial | false | 空 legend 触发旧硬检查；JSON-spec 编辑可用 |
| v4 | partial | false | 未注册来源触发硬检查；v4 CLI 无 v3 JSON-spec 编辑路径 |
| v5 | success | true | 自动补图例并交付；结果同时明确 missing=1、visual_review=not_provided |

v3 和 v5 的同一 JSON-spec 编辑均实际把 Kinase 改为 Kinase2 并记录一条 history。比较摘要保存在 `../synthetic-version-comparison.json`。这只证明行为变化，不证明历史回退原因或未来提分。

## 5. 状态与边界

- `success` 仅表示技术产物、结构、核心导出和契约完整；不表示来源全核验、科学正确、视觉认可或 SBGN 合规。
- advisory 不是编造许可：未核验声明必须保留警告，材料不足时应取消声明或标 unjudgeable。
- 正交/折线路由不保证复杂网络全局无交叉；密集图仍需显式坐标或拆图。
- 实际 SVG 编辑不放松 expected-old 和非目标保留，复杂节点增删不能用该模式冒充。
- 可访问性措施不是完整 WCAG 认证；PDF 文本可提取也不证明整份 PDF 完全可编辑。

## 6. 未执行事项与阻塞

- 未提交平台，因而没有 v5 正式案例结果或分数，也无法保证目标 80。
- 未进行 GitHub 上传或提交。
- 未修改 `raw-messages.jsonl`。
- `web_fetch` 不可用是资料全文核验限制；已用搜索摘要/论文摘要支撑设计并明确范围。
- 当前环境没有 Graphviz `dot` 可执行文件；DOT 的内容/文件回归已执行，条件式 `dot -Tsvg` 外部解析分支未在本环境运行。
- 完整 SBGN 合规、SBGN-ML 和完整 WCAG 认证未实现，不作相关声明。
