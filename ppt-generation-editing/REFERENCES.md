# REFERENCES：来源与确切应用

本文件记录本 Skill 的设计依据及其在代码/流程中的**具体用途**，不是泛泛的参考文献列表。访问日期：2026-12-09。

## 1. PowerPoint 可访问性与阅读顺序

- Microsoft Support, [Make your PowerPoint presentations accessible to people with disabilities](https://support.microsoft.com/en-us/accessibility/powerpoint/make-your-powerpoint-presentations-accessible-to-people-with-disabilities)。
  - **应用**：`validate` 检查标题非空且大小写/空白归一化后唯一；`audit` 对实际 PPTX 再查缺失/重复标题。`insert_image` 将 `alt`/`alt_text` 写入图片 `p:cNvPr@descr`，`set_alt_text` 可补写既有图片；`inspect` 的 `pictures[].alt` 和 `mapping.json` 保留视觉来源。流程仍要求在 PowerPoint Accessibility Checker 中复核。
- Microsoft Support, [Make slides easier to read by using the Reading Order pane](https://support.microsoft.com/en-us/powerpoint/make-slides-easier-to-read-by-using-the-reading-order-pane)。
  - **应用**：`audit` 按每页 `p:spTree` 的直接内容节点生成确定性的 `reading_order` 代理记录，并对标题不是首个内容节点给出警告；`set_reading_order` 只按明确的 shape 名称/ID 重排这些节点，不删除对象或改母版。
  - **边界**：OOXML 节点顺序只是代理，不声称等同于 Reading Order pane 的显示或屏幕阅读器行为。最终必须在 PowerPoint 的 Reading Order pane 中从上到下核对；脚本不声称自动完成该 UI 检查。

## 2. Open XML 母版与版式

- Microsoft Learn, [Working with slide layouts](https://learn.microsoft.com/en-us/office/open-xml/presentation/working-with-slide-layouts)。
  - **应用**：slide layout 是可应用于幻灯片的设计模板。`inspect` 沿 slide relationship 解析每页 `layout_part`，`edit` 在原包上局部修改，不以新骨架替代用户 layout。
- Microsoft Learn, [Working with slide masters](https://learn.microsoft.com/en-us/office/open-xml/presentation/working-with-slide-masters)。
  - **应用**：`inspect` 继续沿 layout relationship 解析 `master_part`；`template_hashes` 覆盖 `ppt/slideMasters/`、`ppt/slideLayouts/`、`ppt/theme/` 的全部包部件，`edit` 前后要求哈希一致。它证明这些部件未被改写，不证明视觉质量或全部模板语义不变。

## 3. 文本对比度

- W3C, [Understanding WCAG 2.2 Success Criterion 1.4.3: Contrast (Minimum)](https://www.w3.org/WAI/WCAG22/Understanding/contrast-minimum.html)。
  - **应用**：`contrast_ratio` 使用 sRGB 线性化、相对亮度和 `(L1 + 0.05) / (L2 + 0.05)`；普通文本阈值 4.5:1，大文本阈值 3:1。实现采用页面给出的 18 point 常规或 14 point 粗体大文本界限（代码以 24 pt / 18.66 pt 表示）。
  - **边界**：`audit` 只计算能解析的显式 solid sRGB/theme 颜色及默认纯色背景；图片/渐变/透明度/复杂继承和图像内文字不能完整评价。`pass` 不是 WCAG 合规认证。

## 4. 句式标题与视觉证据

- Michael Alley, Madeline Schreiber, Elizabeth Diesel, Katrina Ramsdell, Maura Borrego, [Increased Student Learning and Attendance in Resources Geology through the Combination of Sentence-Headline Slides and Active Learning Measures](https://doi.org/10.5408/1089-9995-55.1.85), *Journal of Geoscience Education* (2007), DOI: 10.5408/1089-9995-55.1.85。
  - **应用**：内容页 `title` 写成一个页级断言，而不是只有主题短语；`evidence` 为标题/要点提供来源，`claims[].evidence_ids` 可做精确绑定，`visuals` 区分原图、数据绑定重绘与示意图。`sentence_assertions` 是确定性语言启发式提示，不判断科学真伪。
  - **边界**：该研究将句式标题/视觉证据与主动学习措施结合，不能据此断言本 Skill 独立产生同等学习效果；这里只采用其幻灯片组织模式。

## 5. 检索文本限制（search-text-only limitation）

本次修订对 Microsoft/W3C 页面使用的是 `web_search` 返回的官方域名检索文本/摘要；整页 `web_fetch` 因提取内存及外部服务限制未成功，未声称阅读并核对完整网页。论文依据来自结构化文献记录中的题名、作者、期刊、DOI 与摘要，未声称审阅论文全文。因此：

1. 代码只实现上述检索文本直接支持的有限规则，不把摘要扩展成完整规范；
2. `audit` 明确是启发式/代理审计，不能替代 PowerPoint Accessibility Checker、Reading Order pane、屏幕阅读器测试、逐页 PNG 复核或正式 WCAG 评估；
3. 若需要完整规范合规，应在交付前打开官方全文与论文全文重新核对，并记录实际人工/Office 检查结果。
