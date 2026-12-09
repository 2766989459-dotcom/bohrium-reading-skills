# weekly-skill：学术 PPT 模板与格式适配

本作品针对 challenge `ppt-710fbc72`，把论文主线与证据映射放入**真实模板结构**，并交付可编辑 PPTX、真实 PDF/PNG 和可复核记录。核心不是更换封面颜色，而是保留/建立可检查的 slide→layout→master→theme 关系，同时让内容、阅读顺序、替代文本、对比度和输出契约可定位。

本版采用 rollback-and-improve：先恢复 v1 基线，再选择性整合 v2 的模板-only 实例化、确定性写包、完整 finalization 和严格渲染验证；**不保留“缺人工 review 或存在文本框回退就一律 partial”的严格门禁**。核心交付失败仍明确降级，非核心发现以结构化警告保留。

## 文件

| 文件 | 作用 |
|-|-|
| `SKILL.md` | Agent 执行流程、两种真实输入路径、状态/输出契约、异常处理和限制 |
| `scripts/template_workbench.py` | `profile / instantiate / audit / fit-images` |
| `scripts/ppt_workbench.py` | `scaffold / build / inspect / edit / validate / map / diff / render / finalize` |
| `scripts/accessibility_workbench.py` | 确定性 reading-order、alt-text、solid-color contrast 与继承解析 |
| `scripts/selftest.py` | 标准库合成 PPTX/PNG 的 8 项集成回归，运行时临时生成二进制 |
| `REFERENCES.md` | 五份官方规则的精确应用、边界和 search-text-only 说明 |
| `SUBMISSION.md` | 好任务、好作品、好效果说明 |
| `GITHUB_URL.txt` | 既有公开作品链接；本次未上传或修改远端 |

全部资源为 UTF-8 文本；不附预制 PPTX、PDF、PNG、正式案例答案、成绩或原始日志。

## 主要改进

### 1. 只有模板时也能真正生成 deck

`instantiate` 直接处理 OOXML：移除模板示例页，给新页建立实际 layout relationship，克隆可编辑占位符并写入备注和真实图片。输入与输出的全部 master/layout/theme 部件必须保持相同 SHA-256；不是调用普通 `build` 后宣称继承模板。

profile 和 audit 不只枚举文件：对 placeholder 几何执行 slide→layout→master 回退，记录 `geometry_source` 与 `inheritance_chain`；master→theme、master→layouts 和 theme 字体/颜色同时可检查。标题→副标题→正文→其他占位符稳定排列，图片随后加入，阅读顺序可复现。

缺槽位默认采用**显式文本框降级**：继续生成真实 layout deck，逐槽列入 `textbox_fallbacks`，并区分 `native_layout_inheritance_complete` 与 `placeholder_inheritance_complete`。回退不再自动导致整份 `partial`，也不被伪装成原生占位符。设置 `require_native_placeholders:true` 可恢复严格失败。

### 2. 图表、备注、来源和替代文本

- 新插图默认 `contain`，按原始像素等比缩放并居中；只有显式 `fit:"stretch"` 才允许拉伸，审计仍可发现。
- `fit-images` 修复已有 PNG/JPEG 的页面比例，记录原/新容器；源文件缺失或越界失败。
- 原图/重绘必须有 caption，重绘必须绑定 data_source；所有视觉必须有真实图片和来源。
- 图片 `cNvPr/@title` 保存 provenance，`@descr` 保存 alt text；alt 省略时按 caption→ref→source 显式降级。真正非信息性图片才可标记 decorative。
- 多行备注写成实际多个 DrawingML 段落，读取时保留换行；检查空备注、重复/过短备注和 notes relationship。
- 支持精确页数与最大页数；页级 mapping 同时保留 layout、证据、视觉和备注。

### 3. 可解释的整册与无障碍审计

硬检查覆盖模板增删/改动、画布、逐页 layout、对象边界、图片关系与比例、notes 关系。复核项覆盖备注、字号、CJK/Latin 溢出、autofit 缩字、占位符、标题位置、页脚/页码。比例检查考虑 `srcRect` 裁切；矢量或无法读尺寸的媒体单列为人工复核，不伪装成已验证。

`accessibility_audit.json` 另外提供：

- **reading order**：按 `spTree` 文档顺序列出有效对象，排除 decorative/空占位符；提供 title-first 空间建议并报告差异；
- **alt text**：检查无文本的非装饰对象是否有 `cNvPr/@descr`，只验证存在性，不判断语义；
- **contrast**：按 WCAG 2.2 公式和 4.5:1 / 3:1 阈值计算可解析的纯色文本/背景，未舍入值决定通过；复杂背景与图内文字明确 unverified。

profile 输出全部 theme、master→theme/layout 关系以及 EA/CS/脚本字体。`fc-match` 给出当前环境实际解析；PDF 字体表由 `pdffonts` 记录。字体回退是环境证据，不被误报为科学质量结论。

### 4. 一键交付、完整契约与真实预览

`ppt_workbench.py finalize` 一次生成 `result.json`、mapping、validation、manifest、profile、audit、accessibility、diff 和渲染报告，并逐页核对规格中的标题、要点、备注和图来源是否真正写入 PPTX。`output_contract` 的每个原字段都会存在；案例特有值由 `--overrides` 提供，未决字段为 `null` 并进入异常，不会自动编造。

渲染使用独立 LibreOffice profile 和全新临时目录，验证 PDF 文件头、页数、PPTX 页数及逐页 PNG 数，清理同一前缀的陈旧编号 PNG。失败报告保留阶段、返回码及可用的 stdout/stderr；没有新 PDF/PNG 时不能达到交付 `success`。`--no-render` 也会留下明确 `render.json`，但状态为 `partial`。

状态按核心交付计算：

- `success`：可编辑 deck、内容/规格对齐、所需模板硬检查、真实 PDF/PNG 和完整 contract 全部完成；
- `partial`：核心检查失败、必要字段未填、输入错误，或显式严格条件未满足；
- `failed`：没有可读取的最低可编辑交付。

文本框回退、字体/溢出/无障碍 findings 和未提供人工 review 默认是 `warnings/uncertainty`，不单独强制 partial。`success` 因此仅指**交付契约完成**，不等于科学、人工视觉或无障碍认证。需要人工验收时，用 `--review` 并提供 `--require-review`；review 必须绑定当前 deck SHA-256 和当前输出 PNG。

## 调用概览

```bash
S=/skills/weekly-skill/scripts
# 只有模板
python3 $S/template_workbench.py profile /input/template.pptx --out /app/output/template_profile.json
python3 $S/template_workbench.py instantiate /input/template.pptx /app/work/deck_spec.json \
  --out /app/work/deck.pptx --report /app/output/instantiation.json
# 有起始 deck 则改用 inspect + edit
python3 $S/ppt_workbench.py finalize --case /input/case.json --deck /app/work/deck.pptx \
  --spec /app/work/deck_spec.json --template /input/template.pptx \
  --instantiation /app/output/instantiation.json --out-dir /app/output
# 独立无障碍报告
python3 $S/accessibility_workbench.py /app/output/deck.pptx --out /app/output/accessibility_audit.json
# 题面要求人工复核时：查看所有 PNG，准备 visual_review.json，追加
# --review /app/work/visual_review.json --require-review
```

完整参数和规格见 `SKILL.md`；脚本均有 `--help`。

## 本地合成验证（非平台成绩）

运行：

```bash
python3 scripts/selftest.py
```

当前实际结果为 **8/8 通过**，覆盖：

1. 模板原生 layout/placeholder、master 几何回退、备注和示例页移除；
2. 重复实例化与重复编辑字节一致；
3. 默认等比插图、显式拉伸检测与修复、broken media；
4. 阅读顺序、缺失 alt text、低对比度的确定性发现及已知黑白比值；
5. 缺槽位默认完成优先降级、严格原生模式失败且不写 deck；
6. 完整 contract、自定义 overrides、无 review 的成功与严格 review 的 partial、失败时 result.json；
7. 真实 LibreOffice→4 页 PDF→4 张 PNG、陈旧预览清理和重复渲染；
8. 当前 deck 的 accessibility/instantiation/render 结构化交付记录。

另一次持久化 CLI 合成回归完成了 profile→instantiate→edit→accessibility→finalize→render，实例化和编辑的重复输出分别逐字节一致；最终为 4 页 PDF 和 4 张 2001×1125 PNG。逐页打开当前 PNG 核对标题、正文、边界及 2:1 图片后，匹配 deck SHA-256 的 review 在 `--require-review` 下达到 success，exceptions 为空。未提供 review 的同一核心交付也可 success，但明确标记 `visual_review_status:not_provided`。

这些只证明自建合成工具行为，不是固定案例、基础 Agent 对照、人工无障碍认证或评分。自动测试不伪造 visual review；上述严格 review 来自另行逐页查看，而非测试脚本自动填入。

## 依赖、限制与维护

脚本只需 Python 3 标准库；真实预览需要 LibreOffice 和 poppler (`pdftoppm`，可选 `pdfinfo/pdffonts`)。SmartArt、嵌入图表、复杂组合对象、自动裁切和母版改写不在局部 OOXML 编辑器范围内。文本溢出为启发式风险，最终以当前 PNG 复核为准。不同 Office 环境仍可能产生不同字体/渲染，必须随交付保留环境记录。

官方规则的应用和 **search-text-only** 边界见 `REFERENCES.md`。交付检查：实际源文件是否可读；PPTX 是否可编辑；模板继承是否逐页可查；页数、证据、caption、单位、alt 与备注是否完整；所有 contract 字段是否有值或异常；PDF/PNG 是否属于当前 deck；是否保留 profile/audit/accessibility/manifest/mapping/diff/render/result；是否未编造科学内容、案例、成绩或日志。
