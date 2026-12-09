# 学术 PPT 模板与格式适配 Skill：提交说明

## 好任务

学术演示适配的难点不是把段落塞进文本框，而是让指定模板真实生效，同时保留论文证据、图表比例、讲解备注和整册可编辑性。常见失败包括：只有模板没有起始 deck 时改用通用骨架；母版看似相同但逐页 layout 关系不对；占位符缺失后静默退回普通文本框；长文靠缩字硬塞；图片被拉伸或丢源；阅读顺序与视觉顺序不一致；信息图没有替代文本；低对比度或复杂背景被误报为通过；旧 PDF 被当成新导出。另一个工程风险是为了严谨而把所有警告都变成 partial，导致可用成果无法完成交付。上述问题需要同时支持硬完整性检查和可解释的完成优先降级。

## 好作品

本版先恢复 v1 基线，再选择性整合 v2 的真实模板实例化、确定性写包、完整 finalization 与新鲜渲染检查，并调整会造成普遍 partial 的 review/fallback 门禁。两条真实路径保持清晰：有起始 deck 时 `inspect → edit`；只有模板时 `profile → instantiate`。

- **真实继承**：新页具有实际 layout relationship，保留 master/layout/theme 字节；profile/audit 沿 slide→layout→master→theme 解析，placeholder 几何缺失时查找 master 并记录来源，而非只检查母版文件是否存在。
- **真实内容**：写入多段演讲备注，原图/重绘绑定来源与 caption，重绘绑定数据；新插图默认等比 contain，已有变形可修复。
- **无障碍结构**：按 `spTree` 文档顺序报告阅读序列，识别 decorative，检查非文本对象 alt text；按 W3C 公式和阈值审计可解析的纯色对比度，复杂背景/图内文字保持 unverified。
- **可编辑修复**：除文本、备注和插图外，支持 `set_alt_text` 和完整对象列表的 `set_reading_order`，并要求重渲染检查层叠。
- **完成优先回退**：缺槽位默认保留真实 layout、以普通文本框补齐并逐槽报告；严格 `require_native_placeholders` 仍可失败。回退和 review findings 不再自动造成整份 partial。
- **完整交付**：`finalize` 生成所有公共 `output_contract` 字段、mapping、manifest、validation、profile、audit、accessibility、diff、render 和 result.json；LibreOffice 与 pdftoppm 在全新临时目录真实导出并核对 PPTX/PDF/PNG 页数。
- **诚实状态**：可编辑 deck、核心内容/模板/渲染和 contract 完成才为 success；核心失败为 partial/failed。无人工 review 默认记录 `not_provided` 而不阻断，`--require-review` 可恢复严格门禁。success 不冒充科学、人工视觉或无障碍认证。

输入为真实论文/材料、模板或起始 deck、页数与导出约束。输出为 `/app/output/deck.pptx`、PDF/PNG、结构化检查与版本记录。脚本仅依赖 Python 标准库；渲染依赖和复杂对象限制在 SKILL.md/README.md 中明确说明。官方 Open XML、Microsoft accessibility/reading order 和 W3C 规则的精确应用及 search-text-only 边界见 `REFERENCES.md`。

## 好效果

本作品的可核验改进点如下，不把它们写成未经平台验证的分数或相对增益：

1. **从建议变为实际能力**：模板-only 输入可生成具有实际 layout relationship 和可编辑占位符的 deck；master 几何回退有合成回归证明。
2. **从单点检查变为继承链证据**：模板哈希、逐页 layout、placeholder 来源、画布、媒体、备注、阅读顺序、alt 和对比度分别报告，未验证项不被吞掉。
3. **从过度降级变为分级完成**：原生 layout 继承与 placeholder 完整度分开，文本框回退明确但可继续交付；内容/硬审计/真实渲染失败仍会阻断 success。
4. **结果可复跑**：实例化/编辑采用原子写包、排序 ZIP 项和固定时间戳；相同输入/操作的合成实例化及编辑均验证字节一致。源图、模板、deck、PDF 记录 SHA-256。
5. **验收不伪装**：无 review 明示 `not_provided`，严格模式可要求绑定当前 deck 的逐页 PNG review；字体回退、启发式溢出、结构无障碍和视觉/科学验收分开记录。

实际本地合成验证为 **8/8 集成测试通过**，包含真实 LibreOffice→4 页 PDF→4 张 PNG、重复渲染、重复实例化/编辑、master 几何继承、阅读顺序/alt/contrast 正反例、默认回退与严格回退、完整 contract 和失败 result。上述均为自建接口测试，不是组织方固定案例、基础 Agent 对照、白板、人工无障碍认证或最终成绩；正式效果由平台实际运行判断。
