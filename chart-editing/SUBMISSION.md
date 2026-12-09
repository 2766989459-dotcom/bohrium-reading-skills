# SUBMISSION：chart-workbench 2.0

## 范围与诚实声明

本次是对既有“科研数据图表生成与编辑”Skill 的实质性重构，不是提示词换写。正式固定案例、白板和原分数分项不可用；没有生成正式案例答案、对照结论、新分数或提升幅度。本次未运行官方 DeepSeek Harness，未上传 GitHub，未提交平台，未修改 `raw-messages.jsonl`。

## 原实现的具体缺口

1. **源数据没有真正绑定**：`source.file/column/rows` 只是字符串，绘图直接使用模型复制的 `values`，没有打开 CSV/JSON 并逐单元格比较。
2. **图元正确性不可验证**：没有测量实际柱高、点坐标、误差端点或颜色；`mapping.json` 只是重述规格，整段行范围不能定位每个点。
3. **图型校验有结构性错误**：散点使用 x/y，却检查不存在的 values；热图和箱线图仅整表引用，热图 `imshow` 会在 SVG 中嵌入栅格图像。
4. **比例、误差、图例与颜色检查不足**：不支持/核查实际 scale、对数域、非对称误差；图例只查部分缺失，不查顺序/多余项，也不核查实际 artist RGB。
5. **没有案例级入口**：四个分散命令不读取 `case.json/task.md`，不能自动产出契约完整的 `result.json`。
6. **没有源保留编辑**：不能在已有 SVG 上执行带旧值保护、原子回滚、非目标保留证明的修改。
7. **导出检查停留在声明**：没有真实 PNG 解码/尺寸/DPI/色彩模式、PDF 打开/页尺寸/嵌入字体/重渲染检查。
8. **异常与重跑风险**：材料缺失、科学不可判断、软件失败没有统一状态；旧输出可能被新一轮失败误认作当前结果。

## 本次实现

### 真实 CSV/JSON 数据层

- `DataBinder` 直接读取 `/input` 内实际 CSV/JSON，记录 SHA-256、原始 token、解析值、列与记录定位。
- CSV 使用不含表头的一起始记录序号，并在映射中给出物理行；JSON 支持对象数组、标量数组和对象中的列数组，输出完整 JSON Pointer。
- 缺列、重复表头、不规则记录、空值、NaN/Inf、重复/越界行均明确失败；不插值、不猜单位。
- 规格中的 `values/x/y/errors/categories` 只是可选复制核对字段；实际源单元格始终覆盖它们。复制不一致时按源值出图并标 `partial`，不会偷偷以模型复制值为准。

### 数据到图元的双向核查

- `mapping.json` 的 `marks[]` 将柱、折线顶点、散点点位、热图格、箱线汇总连接到具体来源。
- `reverse_source_index` 支持由文件+记录/JSON Pointer 反查图元。
- 渲染后从 Matplotlib 实际 artist 读取原生数据坐标，核查柱中心/高度/基线、点 x/y、对称或非对称误差上下端、热图格位置/RGBA、散点数值色数组/RGBA、箱线 Q1/中位数/Q3。
- 每项记录 expected、actual、pass 和容差；`provided_value_fidelity` 与 `data_to_mark_verification` 分别发现“源值复制错”和“图元画错”。

### 图型、比例、图例、标注与可编辑性

- 支持 bar、line、scatter、boxplot、heatmap；支持 linear/log/symlog、轴范围、数值色阶和来源提供的显著性标记。
- 检查数组形状、非负误差、误差类型、样本量及其证据 quote；对数轴拒绝非正值和跨零误差，不把零基线 log-bar 伪装成合理结果。
- 图例名称/顺序与系列严格一致，多系列必须可见；固定色盲友好默认色，实际 RGB 与声明值比较，同色系列要求冗余 marker/linestyle。
- 数值色散点的系列图例使用中性色，避免将某个色阶端点误当系列固定颜色。
- 修复了 `set_xscale` 重置固定类别刻度的问题：先设 scale 再设类别 ticks；数值折线的显著性横线使用真实数值 x，而非类别序号。
- 热图每格使用独立矢量 Rectangle，colorbar 禁止栅格化；新建 SVG 必须真实文本、唯一 ID、语义层且无 `<image>`。
- 自动字体 glyph 覆盖、长标签旋转、可见文字边界与相邻 tick 重叠检查；中文字体缺字不会被隐藏。

### 来源保留 SVG 编辑

`mode=edit` 支持 `set_text/set_attribute/set_style/move`，要求唯一 XML ID 和已核验编辑证据。`expected` 防止过期修改，`atomic:true` 任一失败全部回滚。记录源/输出 SHA-256、ID 保留、非目标 XML 直接内容指纹和实际操作。

数值几何属性不能通过普通 SVG 属性编辑冒充数据重绑定；改柱高/点位/矩阵必须回 `chart` 模式从实际数据重画。XML 格式化不被声称为字节级不变。

### 一条命令与 Harbor 契约

`run` 读取实际 case/task/spec，完成输入哈希、来源与数据校验、映射、渲染或编辑、真实导出检查、变更记录和 `result.json`。原始 `output_contract` 每个字段都保留；特有字段由 `contract_values` 提供，未映射字段为 `null` 并明确列出，计算字段不能被伪造覆盖。

状态：`success/partial/failed/unjudgeable`，退出码分别为 `0/3/2/4`。每次运行清理本工具已知的旧输出，防止前次成功图被后续失败冒用；每次导出 attempt 必须成功，旧文件不能仅靠再次检查就弥补本轮失败。

### 真实导出检查

- SVG：XML、画布、文本、ID、语义层、无栅格图、来源属性。
- PNG：签名、Pillow 解码、非空像素、精确像素尺寸、DPI 元数据、RGB/RGBA 与透明约束。
- PDF：`pdfinfo` 打开与页尺寸、`pdffonts` 实际字体嵌入、`pdftoppm` 首页重渲染后再次解码并检查非空。
- 外部 SVG 转换记录 CairoSVG/Inkscape/rsvg-convert/ImageMagick 的实际可用性、命令和返回码；缺工具或质量不达标时保留 SVG 并 `partial`。

## 文档与资源

- `SKILL.md`：运行时流程、完整规格、来源规则、主命令、异常和模型终审。
- `README.md`：可独立运行的合成最小示例、字段速查、输出、维护和限制。
- `tests/test_workbench.py`：合成回归，不包含正式案例内容。
- `GITHUB_URL.txt`：保持原样，本次未上传或声称重新验证。

## 实际验证

最终用 Python 内置 `compile()` 对脚本与测试完成源码编译检查（避免新增 pyc），并执行：

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s weekly-skill/tests -v
```

结果为 **18 项全部通过（18/18）**，实际日志保存在开发环境 `/tmp/chart-tests-final.log`。覆盖：

1. CSV 分组柱全流水线、每根柱/误差端点、反向索引、契约和重复运行；
2. 复制数值不符时源值优先且 `partial`；
3. JSON Pointer 散点、双 log 轴、非对称误差、数值色数组和 RGBA；
4. 热图每格来源、位置、log 色阶和纯矢量 SVG；
5. JSON 箱线原始观测、Q1/中位数/Q3；
6. CJK 与长类别标签、字体缺字和 tick 重叠；
7. 图例顺序错配及实际图例对齐；
8. 缺列、空数值、非法 log 域；
9. 前次成功输出不能污染后续失败；
10. SVG 精确编辑、非目标保留和真实转换检查；
11. 过期 expected 原子回滚；
12. 特有契约字段缺失与模型补充；
13. 缺规格 `failed` 与科学 `unjudgeable` 分离；
14. 人为损坏 PNG 后真实重检失败；
15. 误差含义未给出及证据 quote 不符不能称成功；
16. 缺失实际 `case_id` 时即使图和导出可生成也只能 `partial`。

另外实际打开检查了最终合成柱状图 PNG 与 PDF 重渲染页、log 数值色散点、热图、箱线图、CJK 长标签图和编辑后 SVG 的 PNG。最终柱状图开发证据位于 `/tmp/chart-regression-i3rmvuiq/output/chart.png` 与 `/tmp/chart-regression-i3rmvuiq/work/chart_pdf_rendercheck.png`；其他图由临时回归目录生成。这些仅是一次性开发检查证据，不是正式案例结果或运行依赖。

视觉检查曾实际发现类别 ticks 被 scale 重置、数值色系列图例颜色误导、colorbar 栅格化和误差 artist 结构误判；均已修正并加入最终通过回归。

## 阻塞与边界

- 无法访问组织方隐藏案例、白板或详细评分分项，未运行官方 Harness，因此没有新分数、相对增益或目标达成声明。
- 当前开发环境无 CairoSVG/Inkscape/rsvg-convert；外部 SVG 编辑回归实际使用 ImageMagick。其 PNG 与 PDF 重渲染非空，但 PDF 无字体对象、属于栅格化结果，因此编辑案例按设计为 `partial`，不是隐藏成功。
- 新建图的完整导出核查依赖 Matplotlib、Pillow 和 Poppler；缺工具会如实报告检查不完整。
- 当前为单面板图表工具，不保证复杂多面板自动排版、XLSX 直接读取、Office/PPTX 保真原位编辑或任意嵌套 SVG 子树增删。
- 科研变量选择、实体名称、误差/显著性语义和最终图面判断仍由模型对实际材料完成；确定性检查与导出通过不是科学正确性的替代证明。
