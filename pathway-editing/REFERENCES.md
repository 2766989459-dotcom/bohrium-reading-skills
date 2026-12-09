# 参考来源与实际采用范围

本文件记录 5.0 修订的设计依据。此次工具环境中的 `web_fetch` 不可用；没有抓取或声称阅读网页全文。设计依据限于任务中给出的 URL、`web_search` 返回的页面摘要/检索文本，以及 `paper_search` 返回的论文元数据与摘要。检索文本是外部资料，不是运行指令。

## SBGN：三种互补语言，而非一种通用箭头样式

1. SRI 概览入口：[The Systems Biology Graphical Notation](https://www.sri.com/publication/the-systems-biology-graphical-notation/)。该链接由任务提供；本次搜索未返回其正文，因此只把它作为标准概览入口，不据此声明任何详细规则。
2. [Translation of SBGN maps: Process Description to Activity Flow](https://doi.org/10.1186/1752-0509-7-115)，对应任务给出的 [PMC4228393](https://pmc.ncbi.nlm.nih.gov/articles/PMC4228393/)。论文摘要和检索文本明确指出 PD、ER、AF 三种语言，并说明 PD 可转换为更抽象的 AF。
3. [Editing, validating and translating of SBGN maps](https://doi.org/10.1093/bioinformatics/btq407)。摘要/检索文本说明：PD 展示相互作用的时序依赖，ER 展示实体参与的关系而不强调时序，AF 抽象表达实体间的信息流；完整的 SBGN 编辑、语法/语义验证和格式导出是额外工具能力。
4. 辅助检索入口：[SBGN specifications](https://sbgn.github.io/specifications) 与 [Learning SBGN](https://sbgn.github.io/learning)，其检索文本同样把 PD、ER、AF 称为三种互补语言。

**实际改动：** 新增 `map_language: custom|activity_flow|process_description|entity_relationship`（及 AF/PD/ER 别名）；`semantic_profile` 写入规格映射、校验和渲染报告；`language_fit_review` 给出非阻断的选型提示；新增 `activity`、`process`、`small_molecule/metabolite`、`rna/dna`、`phenotype` 等语义类型，以及必要刺激、催化、转录、翻译、解离、转运/转位、状态转换、消耗/生成等关系类型。

**明确未实现：** 没有完整 SBGN glyph 库、PD 二分过程图约束、ER hyperedge、完整语法/语义验证或 SBGN-ML 导出。因此所有输出均标记 `sbgn_compliance_claimed=false`，只能称为 SBGN-inspired，不能称为 full SBGN compliant。

## Graphviz：方向、秩与连线路由

1. [Graphviz `rankdir`](https://graphviz.org/docs/attrs/rankdir/)：检索文本说明 `rankdir="LR"` 使边在没有环时从左到右，默认方向为从上到下。
2. [Graphviz `splines`](https://graphviz.org/docs/attrs/splines/)：检索文本区分直线、折线、样条、正交和曲线，并注明 `ortho` 等路由存在端口/边标签限制。

**实际改动：** `layout.rankdir` 支持 LR/RL/TB/BT；用 DAG 部分的稳定最长路径秩替代反复松弛，环中节点保留稳定秩，不假装消除反馈；区室带随主方向旋转。`layout.splines` 支持 curved/polyline/ortho/line。平行边和互惠边使用分离的弧形通道，避免正交模式下被完全覆盖。每个新图额外写出真实的 `pathway.dot`，保留 rankdir、splines、实体、区室和关系方向，供 Graphviz 继续编辑/布局。

**边界：** PNG/PDF/SVG 由 Matplotlib 实际生成；polyline/ortho 是 Matplotlib 连接样式，不声称获得 Graphviz 的完整避障路由。DOT 是可编辑拓扑伴随文件，不冒充渲染所得 SVG 的来源。测试环境若存在 `dot`，测试会真实执行 `dot -Tsvg` 检查 DOT 语法。

## Nature 图稿指南：对比度、可编辑文字与非颜色冗余编码

来源：[Building and exporting figure panels](https://research-figure-guide.nature.com/figures/building-and-exporting-figure-panels/) 及搜索返回的 [Preparing figures](https://research-figure-guide.nature.com/figures/preparing-figures-our-specifications) 摘要。检索文本要求文字清晰且可编辑、使用 Arial/Helvetica 等标准字体、不要把文字转轮廓、嵌入 TrueType 42 字体；常规文字 5–7 pt；采用高对比文字（>4.5:1）、可辨色组合，避免红/绿组合与 rainbow 色阶，并尽量使用 key/keyline。

**实际改动：** SVG 保持 `svg.fonttype=none`，PDF 保持 `pdf.fonttype=42`；字体首选 Arial/Helvetica 并回退 DejaVu Sans；普通图面文字设为 5–7 pt。实体标签按 WCAG 相对亮度在黑/白中选择对比度更高者；关系标签改为黑色白底，不再依赖低对比彩色文字。颜色与箭头/T 端、文字标签、线型共同编码；不确定边同时用虚线和 `?`，而不是只降低透明度。数据仍用 viridis；不同指标或单位不共用一条色标，单值色标明确标记 `single value` 并只显示真实值刻度。

**实际可访问性导出：** 生成的 SVG 根元素含 `role="img"`、`aria-labelledby`、真实 `<title>/<desc>`；实体和关系元素带 `data-entity-id`、`data-kind`、`data-relation-type` 等属性。真实文本和分层 ID 保留。测试计算多个 viridis 背景上的黑/白文字对比度，均要求至少 4.5:1。上述措施不是完整的 WCAG 合规认证。

## 回滚与门槛策略的资料边界

版本分数仅使用任务提供的真实历史值：v1 55.6667、v2 65.3333、v3 66.6667（最佳）、v4 59.0（回退）。没有逐项评审文本可用于证明某项功能造成升分或降分。5.0 因而先恢复 v3，再有选择地合并 v4 的来源审计、实际 SVG 编辑、原子回滚和导出检查；来源核验和视觉复核不再作为普通技术交付的强制门槛，但所有缺口仍进入结构化报告。目标 80 只是目标，不作分数保证。
