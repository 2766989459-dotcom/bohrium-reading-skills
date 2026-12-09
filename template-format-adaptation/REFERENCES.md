# REFERENCES：规则来源与精确应用

查阅日期：2026-12-09。以下来源用于工具规则和文档语义，不把官方说明写成对任意具体 deck 的质量保证。

## 1. Microsoft Open XML：slide layouts

来源：[Working with slide layouts — Open XML SDK](https://learn.microsoft.com/en-us/office/open-xml/presentation/working-with-slide-layouts)

文档要点：`p:sldLayout` 表示实际版式；版式具有用于匹配的名称和类型，并与 slide master、presentation slide 的 parts 相关联；`masterClrMapping` 表示沿用 master 的颜色映射，master shapes 的显示还受版式属性控制。

本作品的精确应用：

- `template_workbench.py profile` 读取每个 `ppt/slideLayouts/slideLayout*.xml` 的名称、类型、placeholder 和 layout→master relationship；
- `instantiate` 在每个新 slide 的 `.rels` 中写实际 `slideLayout` relationship，而不是仅复制主题或新建通用页面；
- `audit` 逐页检查 layout link，slide/layout 的 `clrMapOvr` 沿用 master mapping；
- layout 缺失几何时，以相同 placeholder type/index 查找 master，而不是猜测一个通用坐标。

## 2. Microsoft Open XML：slide masters

来源：[Working with slide masters — Open XML SDK](https://learn.microsoft.com/en-us/office/open-xml/presentation/working-with-slide-masters)

文档要点：master 的 `cSld` 包含公共对象，`txStyles` 包含 title/body/other 文本样式；master 通过 layout id list 组织版式，且与 SlideLayoutPart/SlidePart 关联。master 还承载对应页面的格式、颜色、页眉页脚等共享信息。

本作品的精确应用：

- profile 输出 `master_details`、master→layouts、master→theme 和 theme fonts/colors；
- `accessibility_workbench.py` 沿 slide→layout→master→theme 解析继承；placeholder 几何按 slide→layout→master 回退，文本样式查找包含 master `txStyles`；
- 实例化和局部编辑前后比较所有 master/layout/theme parts 的 SHA-256，防止通过改写模板来伪造适配；
- 普通 fallback 文本框不冒充 placeholder inheritance，layout/master/theme 保留与 placeholder 完整度分别报告。

## 3. Microsoft PowerPoint accessibility

来源：[Make your PowerPoint presentations accessible to people with disabilities](https://support.microsoft.com/en-us/accessibility/powerpoint/make-your-powerpoint-presentations-accessible-to-people-with-disabilities)

文档要点：屏幕阅读器按对象加入 slide 的顺序读取，可能与视觉顺序不同；Reading Order pane 用于调整该顺序。信息性视觉需要简洁、明确的 alt text；装饰性对象可跳过。应使用足够对比度。该文也明确指出自动 Accessibility Checker 的对比度覆盖有边界，例如透明文本框/占位符背景等情况未必能被检出。

本作品的精确应用：

- 用 `spTree` 文档顺序作为确定性的对象加入/阅读序列，并单独给出空间顺序建议；
- 新插入图片将替代文本写入 `cNvPr/@descr`，以来源 caption/ref 显式降级，provenance 另存 `@title`，避免来源字符串与替代文本无法区分；
- 支持 `set_alt_text`、`set_reading_order`，后者提醒对象层叠可能变化；
- 对比度未覆盖的背景和图内文字明确标为 unverified，不声称替代 PowerPoint Accessibility Checker 或屏幕阅读器实测。

## 4. Microsoft Reading Order pane

来源：[Make slides easier to read by using the Reading Order pane](https://support.microsoft.com/en-us/powerpoint/make-slides-easier-to-read-by-using-the-reading-order-pane)

文档要点：Reading Order pane 按屏幕阅读器读取的顺序列出对象；编号表示顺序，decorative 对象没有编号并被跳过。文本框和含文本形状不需要 alt text，其他对象需要；decorative 对象是不传递信息的视觉装饰。改变顺序可能影响重叠对象的视觉外观。

本作品的精确应用：

- 报告 `reading_index`、`z_index`、`decorative`、`included_in_reading_order`，decorative 和空占位符不进入有效阅读序列；
- 对没有可读文本的非装饰 `sp/pic/graphicFrame/grpSp/cxnSp` 检查 alt text；
- 识别 `http://schemas.microsoft.com/office/drawing/2017/decorative` 的 decorative extension；插入图片仅在显式 `decorative:true` 时写入；
- `set_reading_order` 要求完整、无重复地列出对象，避免 silently 漏读，并在文档中要求重新渲染检查层叠。

## 5. W3C WCAG 2.2 contrast minimum

来源：[Understanding Success Criterion 1.4.3: Contrast (Minimum)](https://www.w3.org/WAI/WCAG22/Understanding/contrast-minimum.html)

文档要点：普通文本和文本图像至少 4.5:1；large-scale text 至少 3:1；18 point 或 14 point bold 属于 large-scale。相对亮度使用 sRGB 线性化与 `0.2126 R + 0.7152 G + 0.0722 B`，对比度为 `(L1 + 0.05) / (L2 + 0.05)`。4.5:1 和 3:1 是阈值，比较时不能把 4.499 四舍五入成 4.5。

本作品的精确应用：

- `contrast_ratio` 实现上述 sRGB 公式；每个 run 记录前景、背景、字号、bold、实际比值和所需阈值；
- 使用未舍入浮点结果判断 pass/fail，仅将报告中的 `contrast_ratio` 显示为六位小数；
- 解析 solid srgb/sys/scheme colors、master `clrMap` 和 theme colors；常见 lumMod/lumOff/tint/shade 做确定性变换；
- 渐变、位图背景、透明度合成、未支持效果、无法继承解析的字号/颜色及图内文字均列为 unverified；未验证不等于通过。

## search-text-only 限制

本轮参考核验采用**官方网页文字检索、下载与文本抽取（search-text-only）**：用来核对上述规则、属性名称、阈值和适用边界，没有从搜索排名推断技术结论，也没有把搜索片段当作对未读全文的证明。网页全文以文本方式读取；未运行 Microsoft PowerPoint Accessibility Checker、Reading Order pane 或屏幕阅读器，未在 Microsoft PowerPoint 中实测，也未使用官方文档中的示例作为本作品测试成绩。

本提交目录仍为 text-only Skill 资源，不附 PPTX/PDF/PNG、正式案例、平台分数或原始运行日志。`selftest.py` 的 PPTX/PDF/PNG 仅在临时目录运行时合成，用于验证 OOXML 和导出行为；LibreOffice/Poppler 结果不能替代 PowerPoint、屏幕阅读器、科学内容或人工视觉验收。脚本不 OCR 图片，不判断图内文字对比度，也不判断 alt text 的语义正确性。
