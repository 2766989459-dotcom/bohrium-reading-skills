# 6.0 依据与参考边界

## 本轮没有新增外部研究

本 revision 严格使用用户提供的只读审计和本地可重复合成实验；未调用 web search/fetch、paper search 或任何外部资料，未设置 last30days。早期版本文档中的网络链接不是本轮新研究依据，也未据此增加新的科学声明。本文件因此记录本地证据，而不是伪造文献综述。

## 直接依据

1. **用户提供的 v3/v5 只读审计**：逐条对应 scaffold 假失败复核、旧产物复用、契约值完整性、missing legend 矛盾、抑制端点、自环标签、长标签/CJK、混合单位、非法布局、关系编辑歧义、实际 SVG 原子性/转换失败和可选依赖等问题。
2. **`../playground-arm-v3.zip`**：本轮恢复起点的精确最佳 v3 资源。恢复时脚本 SHA-256 为 `9009e27637a51e1cf6c1da8ca06a4f461286926d4d9f4681747d7d9398a79ad7`。zip 中无真正的 v3 测试，因此 `tests/test_pathway_workbench.py` 是从零编写的合成回归。
3. **`../rollback-v5-before-v6/`**：覆盖前的完整 v5 回滚，含原 SKILL/README/SUBMISSION/REFERENCES、脚本和测试；只用于差异审计和回滚，不是运行时输入。
4. **`../baseline-v3-restored/`**：此前保存的 v3 恢复基线，仅作历史对照。

## 实测依据

- `python3 tests/test_pathway_workbench.py`：32 个动态合成测试全部通过；覆盖正常与失败状态、真实文件签名、XML 保留、CLI 返回码、可选依赖屏蔽、确定性、字体警告和单位安全。
- `/tmp/pathway-v6-preview/pathway.png` 与 PDF 栅格预览：实际查看后修正普通英文单词硬拆和自环节点边界问题，再生成确认。
- `/tmp/pathway-v6-svg-edit/pathway.png`：由实际编辑后的 supplied SVG 转换而来，确认新标签及非目标文本保留；源 SHA-256 不变。

临时预览不是 Skill 交付资源、正式案例、预置答案或科学证据。所有测试只证明软件行为，不证明生物学正确、SBGN/WCAG 合规或平台提分。

## 公开链接

`GITHUB_URL.txt` 保留原公开作品链接：
`https://github.com/2766989459-dotcom/bohrium-reading-skills/tree/main/pathway-editing`

本轮未上传、提交或修改该远端内容。

## 成绩记录边界

成绩只使用用户给出的已知值和既有历史文档：v1 55.6667、v2 65.3333、v3 Attempt152066 66.6667、v3 精确重交 60.3333/66.3333、v4 59.0、v5 61.0。v6 未提交，无分数。aspirational 75 是目标，不是承诺；没有逐项官方评审可用于因果归因。
