# SUBMISSION：diagram-workbench 2.0

## 范围与诚实声明

本次是对既有“科研示意图生成与编辑”Skill 的实质性重构，不是提示词换写。没有使用或生成正式固定案例答案、白板、基准日志或预测分数；没有运行官方 DeepSeek Harness，没有平台提交或 GitHub 上传。所有新增测试材料均为明确标注的合成输入。

## 原实现的具体缺口

1. `source` 只是非空字符串，不解析真实文件，无法验证页码、quote、版本或数值单位。
2. 只有分离的 `scaffold/render/validate`，没有读取实际 case/task 的一案例一命令入口，也不能保证原始 `output_contract` 字段完整。
3. 图例校验把 `FancyArrowPatch` 的 arrowstyle 与声明的 `arrow/bar/line` 直接比较，实际使用类型可能被判缺图例；渲染器又固定只画三种图例，和数据映射脱节。
4. 关系可从中心到中心，方向、对称 binding、包含与双向语义约束弱；复杂环路布局可能错误迭代，错误端点会被静默跳过。
5. 只检查逻辑节点框，未检查实际文字框、文字互相遮挡、组包含、边穿节点、边交叉或位图裁边。
6. 没有源保留 SVG 编辑、旧值保护、原子回滚、非目标 XML 保留和关系符号语义编辑。
7. PNG/PDF 主要凭 `savefig` 与 rcParams 声称合格，没有真实解码、DPI/页尺寸、字体嵌入和 PDF 重渲染检查。
8. 缺材料、科学不可判断、部分结果和软件失败没有统一的诚实输出。

## 本次实现

### 案例级流水线与契约

新增 `run`：读取实际 `case.json/task.md` 和模型编写的 `diagram_spec.json`，一次完成来源验证、映射、结构校验、生成/编辑、导出、真实检查和结果组装。即使失败也尽量写 `result.json` 并保留可用 SVG。

`result.json` 包含实际 `case_id`、原始 `output_contract` 全部顶层字段、主结果、artifacts、sources、uncertainty、changes、validation、export_checks、人工确认和科学判断边界。自动映射无法覆盖的特有字段由 `contract_values` 提供，否则保留 `null`、列入 unmapped 并标 `partial`。状态区分 `success/partial/unjudgeable/failed`，退出码分别为 0/3/4/2。

### 来源绑定与科学对象/箭头语义

- 来源注册解析 `/input` 内真实文件，防路径逃逸，记录字节数和 SHA-256，可校验声明版本。
- 支持文本、CSV 行范围、JSON Pointer、实际 PDF 页抽取；quote 采用空白规范化后的逐字子串匹配。
- 实体、关系、组、注释、数据映射、编辑操作都需来源；显示标签/注释和替换文字也要在自己的 quote 中出现。
- 数据值、单位、类别、显示名逐项在自身 quote 中核对；数值按实际数字比较而非仅查文件存在。
- `from/to` 固定为作用者到靶点；激活/催化/磷酸化/运输等为靶端箭头，抑制为靶端 T 形，binding 为无方向线。
- 禁止含糊 backward；双向仅限明确 flow/transport；相互调控拆成独立来源边。包含只能由 `groups[].contains` 表达，支持 parent 嵌套及环检测。
- 科学正确性仍明确留给模型/复核者；技术通过不自动宣称生物医学判断正确。

### 可编辑生成、数据映射与布局

- 生成真实 `<text>`、稳定 XML id、实体/关系/组/注释/图例图层；关系组记录 `data-from/to/type/direction`。
- 文字保留所选真实字体 family，PDF 使用嵌入 TrueType；记录实际字体路径、回退和缺字。
- 标签换行但不截断；按有向拓扑自动分层，支持显式/归一化坐标、自动扩展和 feedback 曲线。
- 数据通道支持实体/边标签、节点/边颜色、线宽缩放。图例从实际关系、对象 kind 和数据类别同源性生成；声明图例或类别颜色冲突会失败。
- 几何检查覆盖节点越界/重叠、文字实测越界/重叠、标签溢出、组包含、漏画边、边穿无关节点、非关联边交叉和注释坐标。

### 源保留编辑

新增 `edit` 模式：`set_text/set_attribute/set_style/move/set_relation_type`。支持 expected 旧值前置条件、默认原子回滚、源/输出哈希、元素/id 保留和非目标直接 XML 指纹检查。序列化空白变化不被冒充为字节级不变。

关系语义编辑直接切换本工具语义 SVG 的箭头/T 形/无向线。除 display/visibility/opacity 外，还对隐藏几何显式设置 `fill/stroke:none`，防止 ImageMagick 等宽松转换器把隐藏箭头重新画出。`move` 明确不自动重连入边；需要拓扑重连时回到生成规格。

### 真实导出与像素检查

- SVG：实际 XML 解析、唯一 id、文本 inventory、图层和关系元数据。
- PNG：真实签名/解码、像素尺寸、DPI、通道、非空、非白内容框和边缘裁切。
- PDF：实际 `pdfinfo` 打开、页尺寸、`pdffonts` 字体嵌入、`pdftoppm` 首页重渲染后再次 PNG 解码和非空检查。
- 外部 SVG 转换记录实际转换器、命令、返回码和错误；缺工具或栅格 PDF 不会伪装成完整向量/字体成功。

输出还包括 `figure_spec.json`、`mapping.json`、`source_manifest.json`、`validation.json`、`render_report.json`、`export_checks.json` 和 `changes.json`。

## 文档与复用

- 重写 `SKILL.md`：实际输入、两种模式、受控关系语义、数据映射、一命令入口、契约/退出码、异常和最终科学+视觉复核。
- 重写 `README.md`：独立使用、依赖、输出、合成测试、维护与限制。
- 新增 `tests/test_workbench.py`：18 个真实子进程合成回归。
- `GITHUB_URL.txt` 保持原样；未上传或声称重新验证链接。

## 实际验证

最终执行：

```bash
python3 -m py_compile weekly-skill/scripts/diagram_workbench.py weekly-skill/tests/test_workbench.py
python3 -m unittest discover -s weekly-skill/tests -v
```

结果：**18 项全部通过**。覆盖：

1. 新生成完整流水线、契约、来源映射、SVG 图层/真实文字、关系元数据、PNG/PDF 和重复运行布局稳定；
2. activation、靶端 inhibition T 形、无向 binding、feedback、Cytosol 包含、panel label、对象/数据图例；
3. 实际 CSV 行定位和数值/单位绑定；
4. 实际创建 PDF 后重新抽取文字并验证页内 quote，不依赖预抽取答案层；
5. 实际 SHA-256 版本通过及不匹配失败；
6. quote 不符、无来源显示标签、错误方向、binding 方向、contains 误用；
7. 数据值/单位和图例不一致；
8. 节点重叠、重合端点漏画、非关联边交叉、非法注释坐标；
9. 损坏 PNG 被真实检查拒绝；
10. SVG 文本/属性/样式/移动/activation→inhibition 编辑、非目标保留和原子回滚；
11. 编辑后实际 PNG 像素中隐藏箭头不出现、靶端 T 形出现；
12. 特有契约字段缺失和显式补充；
13. 缺 spec 的 failed 契约结果和材料不可判断的 unjudgeable 分离。

另外实际打开并检查：

- 复杂合成图的 `figure.png`；
- 由该图真实 PDF 重渲染得到的 `work/figure_pdf_rendercheck.png`；
- 源保留编辑后的 `figure.png`。

最终复杂合成图技术状态为 success：PNG 为 1920×1200、声明 160 DPI 检查通过且未触边；PDF 为 864×540 pt、一页、Noto 字体嵌入、首页重渲染非空；所有 21 项来源/结构/布局检查通过。以上仅是合成软件回归证据，不是正式案例成绩。

视觉检查实际促成并验证了额外修复：

- SVG 可编辑文字曾未写所选 Noto family，已同时设置真实 family/file；
- 两条直线恰在采样端点相交时原严格跨积检测漏报，已改为闭线段相交；
- ImageMagick 曾忽略隐藏关系组的 display/opacity，PNG 中复活两端箭头，已改为实际路径 paint none，并新增像素回归；
- 靶端 T 形原被节点覆盖，已调整绘制层级并在 PNG/PDF 重渲染图中复核。

## 阻塞与边界

- 无法访问组织方固定案例、白板或分项反馈，未运行官方 Harness，因此没有质量增益幅度或新分数声明。
- 未上传 GitHub、未提交平台；按要求未修改 `raw-messages.jsonl`。
- 开发环境无 CairoSVG/Inkscape/rsvg-convert；外部 SVG 编辑测试使用实际 ImageMagick。PNG 可检查且语义像素回归通过，但其 PDF 为无嵌入字体的栅格 PDF，因此编辑案例诚实为 `partial`。
- 新建图完整检查依赖 Matplotlib、Pillow、pypdf/Poppler；缺工具会标明验证不完整。
- 纯图片/扫描件没有可抽取文本时，不能把目视转录伪装成逐字绑定；需额外 OCR/人工证据并保留不确定性。
- 自动布局不是复杂图的全球最优布线；严格检查可能要求显式坐标或拆图。任意外部 SVG 不保证有真实文字或本工具关系元数据，`move` 不重连边。
- 科学关系选择、上下游和包含含义仍须模型对实际原文和最终渲染逐条复核。
