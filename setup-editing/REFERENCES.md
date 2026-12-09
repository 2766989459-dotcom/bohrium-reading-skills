# REFERENCES：布局与可读性方法来源

记录日期：2026-12-09（UTC）。这些公开资料只指导通用布图、可读性和导出方法，不为任何科学案例提供实体、接口、方向、步骤或数值。科学内容仍须绑定 `/input` 中的逐字来源。

## 检索与访问边界

本次通过 `web_search` 获得下列官方页面的**搜索摘要文本**，并尝试用 `web_fetch` 读取原页。四个原页的抓取均未返回可读全文：Graphviz 页面报告抽取内存配置问题，备用抓取报 HTTP 402；Nature 与 W3C 页面也未取得可读全文。因此，本文件只声称应用了摘要中可见的原则，**不声称完成全文审阅、视觉资产检查或完整规范符合性认证**。这是 search-text-only（仅搜索文本）限制。运行工具本身不联网，也不依赖 Graphviz 安装。

## 精确来源与应用

1. **Graphviz — `rankdir`**  
   官方 URL：<https://graphviz.org/docs/attrs/rankdir/>  
   辅助官方类型页：<https://graphviz.org/docs/attr-types/rankdir/>。  
   搜索摘要可见信息：默认图为自上而下；方向类型对应 `TB/BT/LR/RL`。  
   实际应用：`layout.rankdir` 接受 `LR/RL/TB/BT`，默认 `LR`；拓扑层级仍排除 `recycle` 回边，四个方向只改变几何映射，不改变科学方向。合成回归覆盖 `TB`。

2. **Graphviz — `splines`**  
   官方 URL：<https://graphviz.org/docs/attrs/splines/>  
   搜索摘要可见信息：`polyline` 使用折线，`curved` 使用曲线弧；官方属性摘要还列出 `ortho/spline`。  
   实际应用：`layout.splines` 接受 `ortho/polyline/spline/curved/true/false`，默认 `ortho`。本工具用自己的确定性 Matplotlib 路径实现这些**布局语义**，不是 Graphviz 的逐点复现：`ortho` 使用可见网格 A*、节点障碍、弯折/交叉/重叠代价；`polyline` 为端口间直线；`spline/curved` 为确定性弧。`true/false` 分别归一到 spline/polyline。正交与曲线模式均运行真实 SVG/PNG/PDF 回归。

3. **Nature Research Figure Guide — Building and exporting figure panels**  
   官方 URL：<https://research-figure-guide.nature.com/figures/building-and-exporting-figure-panels/>  
   搜索摘要可见信息：高对比文字（摘要写明 `>4.5 contrast ratio`）有助于阅读；同站相关官方摘要建议以可编辑矢量图导出线条、箭头和文字。  
   实际应用：保留真实 SVG `<text>` 和语义图层；提高默认节点、边标签、端口和图例字号；采用深色高对比调色板；PNG/PDF 从同一 Matplotlib 图导出并实际打开检查。未声称满足特定期刊排版或尺寸规范。

4. **W3C WAI — Understanding WCAG 2.2 Success Criterion 1.4.3: Contrast (Minimum)**  
   官方 URL：<https://www.w3.org/WAI/WCAG22/Understanding/contrast-minimum.html>  
   搜索摘要可见信息：普通文字和文字图像的视觉呈现至少为 `4.5:1`，大字有例外。  
   实际应用：为避免依赖字号例外，所有默认文字统一按更保守的 `4.5:1` 阈值检查。脚本实现 sRGB 相对亮度与对比度计算；节点底色被源数据改为深色时自动选择白色或深色文字；`render_report.json` 保存每个节点/边标签的前景色、背景色、比值和阈值，低对比为真实验证错误。

## 方法边界

- Graphviz 的 `rankdir/splines` 名称用于清晰的配置兼容语义；本项目不调用 `dot`，不保证与 Graphviz 像素一致。
- 自动路由避免非关联节点并惩罚交叉/重叠，但任意显式坐标、复杂拓扑或用户指定直线模式仍可能留下交叉。残余边交叉、边/节点、文字/文字、边标签/节点几何发现是**警告**，供模型打开预览复核，不单独把完整案例降为 `partial`；未知端口、未渲染边、文字溢出和低对比仍是错误。
- 对比度计算只覆盖程序知道前景/背景对的默认文字；外部 SVG 编辑不会因此获得完整的视觉可访问性证明。
- 确定性指新建图在同一运行环境、同一工具/字体版本、同一输入下跨进程 SVG/PNG/PDF 字节 SHA-256 稳定；不承诺不同操作系统、Matplotlib 或字体版本间字节一致。外部 SVG 转换器只记录实际哈希，不保证跨进程字节稳定。
