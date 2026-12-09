# 论文转学术 PPT Skill — 提交说明

## 好任务

论文是连续叙述，学术 PPT 是面向特定听众、在固定时间内完成的页级论证。真正困难的不是生成若干文本框，而是同时保住四件事：论文自己的问题、方法与贡献；决定性证据和结论边界；图表编号、数值、单位与归属；指定模板中的可编辑性和导出后的可读性。

常见失败包括按摘要/正文顺序搬段落、结果页没有支持 takeaways 的证据链、引用不存在的 panel、把示意图或他人结果当本文数据、数值凭印象改写、备注重复页面、改一页破坏母版，以及多轮修改后无法确认 review 对应哪一版文件。这些既是科学表达问题，也是可确定检查的文件与版本问题，因此值得做成一个可运行 Skill。

本作品只负责“论文内容如何变成可讲、可核验、可编辑的学术 PPT”，不生成论文本该有的科研发现，不补造不可读数据，也不把通用美化当作科学质量。

## 好作品

作品由 `SKILL.md`、`scripts/ppt_workbench.py` 和合成回归组成。实现复用了已测试的 ppt-workbench 3.0，并针对论文叙事、证据和受众约束适配为 3.1-paper。

### 1. 从事实底稿到页级主线

Agent 必须先读实际 PDF/材料、图注/表注、方法、讨论和限制，提取论文自己的问题、贡献、takeaway 与关键结果，再按听众需求和可用时间安排页序。deck spec 显式记录 `research_question/contribution/takeaway/audience_need/key_result_slides`，每页一个主张并分配 `duration_sec`。固定页数或时间不足时优先压缩次要背景和目录，不牺牲关键证据与限制。

### 2. 每页保留可检查的证据与视觉归属

标题和要点可逐条绑定 evidence IDs。每条证据记录实际 source、PDF 页/panel/表行等 locator、短 quote、支持关系和 verification；含数字页面必须显式绑定。定量 claim 的数值及常见单位需出现在所链接原文中，新计算必须说明 derivation 和输入。

visual 另绑定本页证据，并区分 original/redraw/schematic/table 与 paper/external/author。external/author credit 必须可见，schematic 必须明确标注，redraw 必须保存 data_source/data_mapping。位图不能反推数据，真实 PNG/JPEG 默认按原始纵横比插入。

### 3. 新建与保模板编辑共用完整流水线

- **新建**：生成独立标题、正文、视觉栏、图注、来源页脚和真实 notesSlide，文本与图片可编辑。
- **保模板编辑**：inspect 实际 starting deck 后，按 shape 精确替换文本/多行段落、写备注、插图，显式复制、删除、移动页面；源文件及 master/layout/theme hash 防冲突，不能用内置网格冒充模板。
- **case 收尾**：先写 honest partial，再原子发布 deck，保存 deck_spec/mapping/manifest/diff；实际调用 LibreOffice、pdfinfo、pdftoppm 生成 PDF/PNG，核对页数、标题、全部 bullets、备注和 spec 图片 hash。
- **双层 review**：Agent 对照论文和任务检查主线、受众/时间、claim/evidence、数字单位和备注，并实际打开每页 PNG 检查五项视觉质量。review 绑定当前 PPTX、mapping 和 PNG hash；相同输入的确定性 ZIP 元数据使无修改重跑可复核。
- **完整合同**：result.json 保留原 output_contract 的所有顶层字段及 case_id、真实 sources/uncertainty/changes/artifacts。手写 values 不能覆盖自动生成的真实文件路径，缺字段、未核实来源、渲染失败或未看图均不能 success。

完整字段、命令、review 示例及异常处置见 `SKILL.md`；快速使用见 `README.md`。提交包只有 UTF-8 文本资源，二进制均在运行时生成。

## 好效果

本次没有把文字自述当作效果证据，实际执行了合成回归和真实渲染：

1. 在 Python 3.12.4、LibreOffice 24.2.7.2、Poppler 24.02.0 环境中运行 `python3 tests/test_workbench.py`，**13 项测试全部通过、无 skip**。
2. 其中两条完整真实流水线分别覆盖新建和模板编辑，各生成六页可编辑 PPTX、六页 PDF 和六张 PNG；检查真实文件头、页数、PNG 尺寸、PPTX/render hash、layout 和模板 hash。未提供真实 review 时结果保持 partial。
3. 其他回归覆盖主线/页序、受众与时间、定量数字/单位、claim 覆盖、视觉归属、缺失/未核实来源、派生值说明、多行槽位样式、结构编辑与乐观锁、图片比例、output_contract 完整性，以及工具缺失/转换失败时不能复用 stale 预览。
4. 另行持久运行六页合成案例，实际打开全部六张 PNG 并对照 source/task/mapping 后提交 review。重跑结果为 `success`、`errors=[]`、`missing_output_fields=[]`，六页渲染齐全，PPTX hash 在重跑前后保持一致。
5. 视觉迭代中实际发现并修正了合成页面中数值与单位分行的问题；review 流程还发现 ZIP 时间戳会破坏无修改重跑的 hash 绑定，随后改为确定性条目并加入回归。这些记录来自本次合成调试，不是预设日志。

上述结果仅证明合成输入上的功能、异常处置与版本可复核性。未运行组织方固定案例，未提供正式案例答案，未进行基础 Agent 的公平质量/效率对照，也不据此宣称分数或相对提升。

**当前边界**：自动检查不能证明科学语义或因果正确；特殊单位、派生结果和图内文字仍需实际内容 review。SmartArt、嵌入图表、复杂组合与动画不静默重建。实际预览使用 LibreOffice，未据此声称在其他 PowerPoint 版本上完全一致；无法满足指定软件验证时应保留 partial/uncertainty。
