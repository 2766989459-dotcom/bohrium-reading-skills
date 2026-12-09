# 学术 PPT 模板与格式适配 Skill：提交说明

## 好任务

学术演示适配的难点不是把段落塞进文本框，而是让指定模板真实生效，同时保留论文证据、图表比例、讲解备注和整册可编辑性。常见失败包括：只有模板没有起始 deck 时改用通用骨架；母版看似相同但逐页 layout 关系不对；占位符缺失后静默退回普通文本框；长文靠缩字硬塞；图片被拉伸或丢源；备注错位；旧 PDF 被当成新导出。上述问题直接影响放映、复核和后续修改，值得做成可执行、可失败定位的工作流。

## 好作品

本 Skill 明确区分两种真实路径：有起始 deck 时 `inspect → edit`；只有模板时 `profile → instantiate`。后者是本次补全的实际机制，不再只建议“使用 Office 自动化”：

- 复制模板 OOXML，移除示例页，为新页建立真实 layout 链接，克隆可编辑占位符及其样式/几何；master/layout/theme 字节保持不变；
- 写入多段演讲备注，原图/重绘绑定来源与 caption，重绘绑定数据；新插图默认等比 contain；
- 缺槽位默认失败，显式文本框降级会记录且最终保持 `partial`；
- 审计模板部件、画布、逐页 layout、对象边界、媒体关系与比例、notes 链接，并报告字号、CJK/Latin 溢出、autofit、标题/页脚一致性和字体解析；
- `finalize` 一键生成所有公共 `output_contract` 字段、证据 mapping、manifest、validation、audit、diff 和 result.json；
- LibreOffice 与 pdftoppm 在全新临时目录真实导出，核对 PPTX/PDF/PNG 页数并保留失败日志；规格与实际标题/要点/备注/图来源逐页对齐，只有绑定当前 deck SHA-256 且逐页查看当前 PNG 的 review 才允许 `success`。

输入为真实论文/材料、模板或起始 deck、页数与导出约束。输出为 `/app/output/deck.pptx`、PDF/PNG、结构化检查与版本记录。脚本仅依赖 Python 标准库；渲染依赖和复杂对象限制在 SKILL.md/README.md 中明确说明。

## 好效果

本作品的可核验改进点如下，不把它们写成未经平台验证的分数或相对增益：

1. **新增真实能力**：模板-only 输入可生成具有实际 layout relationship 和可编辑占位符的 deck，而非通用新建文件。
2. **失败可定位**：模板哈希、页数、缺证据、缺 caption、缺备注、媒体断链、比例、边界和导出分别报告；可编辑 deck 不可读时也尽早写 failed result。
3. **结果可复跑**：实例化/编辑采用原子写包、排序 ZIP 项和固定时间戳；相同输入/操作的合成实例化已验证字节一致。源图、模板、deck、PDF 记录 SHA-256。
4. **验收不伪装**：无 review 为 partial，其他目录的 review PNG 被拒绝；字体回退、启发式溢出和视觉/科学验收分开记录。

实际本地合成验证为 7/7 集成测试通过，包含真实 LibreOffice→4 页 PDF→4 张 PNG。另一个四页模板-only 合成运行中，模板哈希保持、无文本框回退、四页备注齐全，800×400 图在方形容器中保持 2:1；逐页人工查看并完成匹配 review 后，公共 contract 完整且状态为 success。上述均为自建接口测试，不是组织方固定案例、基础 Agent 对照、白板或最终成绩；正式效果由平台实际运行判断。
