---
name: weekly-skill
description: Academic PPT template and format adaptation with real template-only instantiation. Resolves slide→layout→master→theme inheritance, preserves template parts, edits starting decks, fits sourced figures proportionally, writes notes and alt text, audits reading order/solid-color contrast deterministically, produces fresh PDF/PNG, and finalizes every output_contract field with completion-first explicit fallbacks. Use for paper-to-template academic presentations, template adaptation, accessibility-oriented format repair, and repeatable PPTX/PDF/PNG delivery.
---

# 学术 PPT 模板与格式适配 Skill

把真实论文材料组织为可编辑、可放映、可逐页复核的学术演示稿。模型负责论文主线、事实、页级主张、替代文本和预览复核；脚本负责确定性 OOXML 操作与检查。**普通新建 PPTX 不算套用模板；只保留母版文件但页面没有实际 layout 关系也不算。**

## 1. 调用边界

适用于：指定模板整稿生成、起始 deck 局部修改、占位符填充、主题字体/颜色核查、图表等比插入、阅读顺序/替代文本/纯色对比度检查、批量一致性修复和 PDF/PNG 验收。不用于论文精读、统计方法选择、科研绘图算法或 PPT 软件开发。

## 2. 运行时输入与交付

读取 `/input/case.json`、`/input/task.md` 和 `/input` 中的实际材料，不依据文件名或领域标签猜内容。工作文件放 `/app/work`，最终文件放 `/app/output`。

| 输入 | 处理路径 |
|-|-|
| 起始 deck（可另有模板） | `inspect → edit`，在原文件上局部编辑 |
| **只有真实模板，没有起始 deck** | `profile → instantiate`，从实际 layout 创建 deck |
| 无模板且题面允许新建 | `build` 最简骨架；不得用于要求模板的案例 |

最终至少交付：

- `result.json`：`case_id`、原 `output_contract` **全部字段**，以及状态、来源、不确定性、异常、警告和变更；
- `deck.pptx`、`deck.pdf`、`deck-1.png … deck-N.png`；
- `mapping.json`、`validation.json`、`manifest.json`、`template_profile.json`、`template_audit.json`、`accessibility_audit.json`、`render.json`、`diff.json`；
- 有视觉复核时交付 `visual_review.json`；模板实例化时保留 `instantiation.json`。

提交包只含文本 Skill 资源；上述二进制文件只在运行时生成。无模板/起始 deck 时，相应 template/diff 文件可以不生成；失败或 `--no-render` 也必须留下明确的 `result.json` 和可用的阶段报告。

## 3. 依赖

- 四个 Python 脚本只用标准库；模板工具复用同目录 `ppt_workbench.py`，无障碍工具由模板审计和 finalization 调用。
- `soffice`/`libreoffice`、`pdftoppm` 是真实 PDF/PNG 导出的必需工具；`pdfinfo`、`pdffonts` 存在时用于页数和字体记录。
- `fc-match` 存在时报告实际字体解析；缺失字体工具不等于可以声称字体正常。
- PDF/OCR/图像工具用于读取原论文和原图。插入支持真实 PNG/JPEG；PDF/SVG 先渲染，矢量比例不能自动核验时必须人工看 PNG。

## 4. 内容规格：先写证据，再排页面

可用 `ppt_workbench.py scaffold` 生成规格模板。每页至少包含：

- `id`、`section`、单一页主张 `title`、短 `bullets`；
- `evidence[].type/ref/source`：真实图、表、章节、页码、公式或数据定位；
- 独立 `speaker_notes`：转场、强调和备询证据，不复制页面、不少字敷衍；
- `layout`（精确名称/part）或 1-based `layout_index`；省略时按占位符类型确定性选择；
- `visuals[]`：真实 `image`、来源 `source`、`ref`、`kind` 和容器；原图/重绘还需逐字 `caption`，重绘还需 `data_source`；
- 信息性视觉尽量给简洁 `alt_text`，说明内容和用途；省略时依次以 `caption/ref/source` 明确降级。只有真正不传递信息的装饰可设 `decorative:true`。

示意图不得冒充实测图，数字和单位不得凭印象补齐。页数写入 `constraints.slide_count`（精确，也接受 `exact_slides/target_slides`）或 `max_slides`；超限/不符为硬失败。保存 `/app/work/deck_spec.json` 后先检查：

```bash
python3 /skills/weekly-skill/scripts/ppt_workbench.py validate /app/work/deck_spec.json --out /app/work/validation.json
```

## 5A. 有起始 deck：保留原稿局部编辑

```bash
python3 /skills/weekly-skill/scripts/ppt_workbench.py inspect /input/starting.pptx --out /app/work/base_manifest.json
python3 /skills/weekly-skill/scripts/ppt_workbench.py edit /input/starting.pptx /app/work/edits.json --out /app/work/deck.pptx
```

把 `base_manifest.json` 的 `template_hashes` 写入 `edits.json.expected_template_hashes`。支持：

- `replace_text`：原文精确且唯一匹配；
- `set_notes`：写独立多段备注；
- `insert_image`：默认 `fit:"contain"`，必须有非空 `source`，可给 `alt_text`；
- `set_alt_text`：按对象 name/id 写入 `cNvPr/@descr`；
- `set_reading_order`：`order` 必须按 name/id 恰好列出该页全部对象；它调整 `spTree` 文档顺序，也可能改变重叠对象的视觉层叠，必须重新渲染。

编辑后页数和 master/layout/theme 哈希不得变化。相同输入与操作原子、确定性写包。

## 5B. 只有模板：真实模板实例化

```bash
python3 /skills/weekly-skill/scripts/template_workbench.py profile /input/template.pptx --out /app/output/template_profile.json
python3 /skills/weekly-skill/scripts/template_workbench.py instantiate /input/template.pptx /app/work/deck_spec.json \
  --out /app/work/deck.pptx --report /app/output/instantiation.json
```

`instantiate` 会：

1. 复制真实模板包并移除模板示例页及其 notes 关系；保留所有 slide master、layout、theme 部件字节不变；
2. 每页建立选中的实际 `slideLayout` relationship，克隆其中可编辑 `<p:sp>` 占位符；写入标题、正文、额外 `placeholder_text` 和独立备注；
3. 按 slide→layout→master→theme 解析关系。profile/audit 对缺失几何使用 layout→master 占位符回退并记录 `geometry_source/inheritance_chain`，不把“文件里存在母版”误当成“页面已继承”；
4. 将占位符按 title→subtitle→body→other 稳定排列，再追加视觉，形成确定的 `spTree` 阅读顺序；
5. 按 PNG/JPEG 原始像素等比 contain 插图，来源存入 `cNvPr/@title`，替代文本存入 `@descr`，并记录源图 SHA-256、请求容器和实际容器；
6. 原子写出并验证 ZIP、presentation 关系和页数；相同输入/操作可字节复现。

### 缺槽位的完成优先降级

默认保留真实 layout 关系，并用普通文本框补齐缺失的 title/body/额外槽位；每个页/角色写入 `textbox_fallbacks`，`placeholder_inheritance_complete=false`，但 `native_layout_inheritance_complete` 仍可独立为真。该降级是明确警告，**不会仅因存在回退就把整份交付降为 partial**，也不得把回退框称为占位符继承。

需要严格原生槽位时，在 deck 或单页设置 `require_native_placeholders:true`；此时缺槽失败且不写 deck。也可用 `allow_textbox_fallback:false` 禁止回退。不要为满足表面检查而伪造 placeholder 标签。

## 6. 图表适配、继承与无障碍审计

新插图默认等比，无需二次拉伸。已有变形图用 `fit-images`：

```bash
python3 /skills/weekly-skill/scripts/template_workbench.py fit-images /app/work/deck.pptx /app/work/fit_rules.json --out /app/work/deck_fitted.pptx
python3 /skills/weekly-skill/scripts/template_workbench.py audit /app/work/deck_fitted.pptx --template /input/template.pptx --out /app/work/template_audit.json
# 也可单独生成无障碍报告
python3 /skills/weekly-skill/scripts/accessibility_workbench.py /app/work/deck_fitted.pptx --out /app/work/accessibility_audit.json
```

规则示例：`{"operations":[{"slide":3,"picture":"Fig 3A","left":1,"top":1.5,"width":5,"height":3}]}`。工具在容器内等比缩放并居中，不自动裁切；源关系缺失、尺寸不可读或越界会失败。

**硬检查**：模板部件增删/变化、画布尺寸、逐页 layout 链接、对象边界、图片关系、裁切修正后的图片比例、notes 关系与备注覆盖。**复核项**：显式字号下限、CJK/Latin 溢出估计、autofit 缩字、占位符缺失/孤立、标题位置一致性、页脚/页码和字体回退。硬检查通过不证明科学内容或视觉质量。

### 确定性阅读顺序

`accessibility_audit.json` 按 `spTree` 文档顺序（对象加入顺序）列出阅读序列，排除 decorative 和空占位符，同时给出 title-first、0.25 英寸行带、再按 x/y/原顺序稳定排序的空间建议。标题不在首位或与建议不同会标为 review finding；它不会擅自重排已有 deck。Microsoft Selection Pane 的旧式顺序与 Reading Order pane 展示方式不要混为一谈，最终以 PowerPoint 和屏幕阅读器实测为准。

### 替代文本

非 decorative 且没有可读形状文本的 `sp/pic/graphicFrame/grpSp/cxnSp` 需要非空 `cNvPr/@descr`。装饰对象通过 Microsoft decorative extension 识别并跳过。审计只检查存在性，不能判断替代文本是否准确、简洁或重复周围文字。

### 对比度

按 WCAG 2.2 SC 1.4.3 的 sRGB 相对亮度公式计算，正常文本至少 4.5:1；≥18 pt 或 ≥14 pt bold 至少 3:1。阈值判断使用未舍入比值，显示值才保留六位小数。颜色按 slide→layout→master→theme 和 `clrMap` 解析，支持 solid sRGB/sys/scheme 及常见 lum/tint/shade 变换。渐变、图片背景、透明合成、效果和图内文字列为 `unverified`，不伪造通过。

## 7. 一键 finalization 与完整 `output_contract`

```bash
python3 /skills/weekly-skill/scripts/ppt_workbench.py finalize \
  --case /input/case.json --deck /app/work/deck.pptx --spec /app/work/deck_spec.json \
  --template /input/template.pptx --instantiation /app/output/instantiation.json --out-dir /app/output
# 有起始 deck 时加：--base /input/starting.pptx
```

该命令复制并检查可编辑 deck，生成 mapping/validation/manifest/profile/audit/accessibility/diff，逐页比较规格与实际标题、要点、备注和图来源，再使用独立 LibreOffice 用户配置和全新临时目录导出，核对 PDF 页数=PPTX 页数=PNG 数。旧 PDF/PNG 不能冒充新导出。`--instantiation` 的 `output_sha256` 应匹配当前 deck；后续编辑导致不匹配时会明确警告，不静默冒充当前实例化证明。

未知/案例特有 contract 字段用 JSON 对象通过 `--overrides /app/work/result_overrides.json` 提供；`case_id`、计算所得 `status`、机器生成的 artifact/check 字段不可覆盖。所有字段都会出现；未填字段保留 `null` 并进入 `exceptions`，状态为 `partial`，不能编造。

### 状态策略：核心失败才降级，警告不被隐藏

- `success`：可编辑 deck、内容/页数/规格对齐、所需模板硬检查和真实 PDF/PNG 均完成，contract 无未填字段；`delivery_complete=true`。
- `partial`：上述核心项失败、必要字段未填、输入/覆盖文件错误，或指定了严格条件但未满足；PPTX 等可用成果仍保留。
- `failed`：没有可读取、可编辑的 deck 等最低交付。
- 文本框回退、字体/溢出风险、阅读顺序/alt/contrast review findings、未提供人工视觉复核，默认写入 `warnings/uncertainty/compliance_checks`，**不单独强制 partial**。

因此 `success` 只表示交付契约完成，不等于科学内容、无障碍或人工视觉质量已获认证。`visual_review_status` 明确为 `not_provided/issues_found/passed`。

### 可选严格视觉复核

逐页打开 `/app/output/deck-N.png`，核对文字/乱码、字体替换、裁切、比例、图号/单位、页脚和模板样式。写 `/app/work/visual_review.json`：

```json
{"deck_sha256":"<manifest.json 的 deck_sha256>","slides":[{"slide":1,"png":"/app/output/deck-1.png","pass":true,"issues":[]}]}
```

复核必须绑定当前 deck SHA-256，每张当前 PNG 都必须有匹配路径和结论。重跑 finalize 时加 `--review /app/work/visual_review.json`。题面强制人工复核时再加 `--require-review`；缺少、失配或未通过才会因此保持 `partial`。自动测试不得伪造视觉复核。

## 8. 异常处置

| 异常 | 行为 |
|-|-|
| 模板版本哈希不符、无 layout、严格模式缺槽位 | 停止；保留输入和错误，不新建通用骨架冒充 |
| 默认模式缺槽位 | 保留真实 layout，文本框补齐并逐槽报告；继续渲染和审计 |
| 文本溢出/标题过长 | 先删减、换行、换版式或调容器；不靠不可读缩字，复核 PNG |
| 字体回退 | 记录 `fc-match` 与 `pdffonts` 实际结果；必要时改用可用字体并重新渲染 |
| 图片缺失/失真/越界 | 缺源硬失败；contain/fit-images 修复；不支持自动测比例的类型标为复核项 |
| 缺图号/caption/data_source、缺证据/备注、页数不符 | 内容硬校验失败，最终 `partial` |
| 阅读顺序、alt 或对比度发现 | 明确列出页/对象/数值；修复后重跑，不把未验证项写成通过 |
| LibreOffice/pdftoppm 缺失、超时、无新 PDF、页数/PNG 数不符 | `render.json` 记录失败阶段及可用 stdout/stderr；保留 PPTX，最终 `partial` |
| deck 不可读/不存在 | 尽早写 `result.json.status=failed`，不声称已有可编辑交付 |

## 9. 最小示意与自查

```bash
python3 /skills/weekly-skill/scripts/selftest.py
```

自测在临时目录生成自己的合成模板、规格和 PNG，不是正式案例或成绩。覆盖真实 master/layout/placeholder 继承、实例化/编辑重复性、等比插图、阅读顺序/alt/contrast、完成优先回退、完整 contract、真实 PDF/PNG 和重复渲染。交付前确认：模板真实继承、页数正确、每页证据/备注/图号一致、图片未拉伸、所有 contract 字段有值或明确异常、PDF/PNG 属于当前 deck、版本 diff 与不确定性齐全。

限制与官方规则的精确应用见 `REFERENCES.md`。SmartArt、嵌入图表、复杂组合对象和母版改写不由局部编辑器处理；复杂模板若槽位语义不明，应由模型依据 profile/预览选择。LibreOffice 渲染不保证与每台 PowerPoint 环境完全相同，因此保留字体和预览记录。
