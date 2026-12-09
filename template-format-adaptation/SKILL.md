---
name: weekly-skill
description: Academic PPT template and format adaptation with genuine template-only deck instantiation. Profiles real PPTX masters, layouts, placeholders, theme fonts/colors; creates new slides from actual template layouts or edits the supplied starting deck while preserving template bytes; fits sourced figures proportionally; validates evidence, exact slide counts and speaker notes; audits layout/media/font/overflow/consistency risks; and finalizes output_contract/result.json with fresh PDF/PNG previews and per-slide visual review. Use for paper-to-template academic presentations, template adaptation, figure placement and batch format repair.
---

# 学术 PPT 模板与格式适配 Skill

把真实论文材料组织为可编辑、可放映、可逐页复核的学术演示稿。模型负责论文主线、事实、页级主张和预览复核；脚本负责确定性 OOXML 操作与检查。**普通新建 PPTX 不算套用模板。**

## 1. 调用边界

适用于：指定模板整稿生成、起始 deck 局部修改、占位符填充、主题字体/颜色核查、图表等比插入、批量一致性检查和 PDF/PNG 验收。不用于论文精读、统计方法选择、科研绘图算法或 PPT 软件开发。

## 2. 运行时输入与交付

读取 `/input/case.json`、`/input/task.md` 和 `/input` 中的实际材料，不依据文件名或领域标签猜内容。工作文件放 `/app/work`，最终文件放 `/app/output`。

| 输入 | 处理路径 |
|-|-|
| 起始 deck（可另有模板） | `inspect → edit`，在原文件上局部编辑 |
| **只有真实模板，没有起始 deck** | `profile → instantiate`，从实际 layout 创建 deck |
| 无模板且题面允许新建 | `build` 最简骨架；不得用于要求模板的案例 |

最终至少交付：

- `result.json`：`case_id`、原 `output_contract` **全部字段**，以及状态、来源、不确定性、异常和变更；
- `deck.pptx`、`deck.pdf`、`deck-1.png … deck-N.png`；
- `mapping.json`、`validation.json`、`manifest.json`、`template_profile.json`、`template_audit.json`、`render.json`、`diff.json`；
- 有视觉复核时交付 `visual_review.json`；模板实例化时保留 `instantiation.json`。

提交包只含文本 Skill 资源；上述二进制文件只在运行时生成。

## 3. 依赖

- 三个 Python 脚本只用标准库；`template_workbench.py` 复用同目录 `ppt_workbench.py`。
- `soffice`/`libreoffice`、`pdftoppm` 是真实 PDF/PNG 导出的必需工具；`pdfinfo`、`pdffonts` 存在时用于页数和字体记录。
- `fc-match` 存在时报告实际字体解析；缺失字体工具不等于可以声称字体正常。
- PDF/OCR/图像工具用于读取原论文和原图。插入支持真实 PNG/JPEG；PDF/SVG 先渲染，矢量比例不能自动核验时必须人工看 PNG。

## 4. 内容规格：先写证据，再排页面

可用 `ppt_workbench.py scaffold` 生成规格模板。每页至少包含：

- `id`、`section`、单一页主张 `title`、短 `bullets`；
- `evidence[].type/ref/source`：真实图、表、章节、页码、公式或数据定位；
- 独立 `speaker_notes`：转场、强调和备询证据，不复制页面、不少字敷衍；
- `layout`（精确名称/part）或 1-based `layout_index`；省略时按占位符类型确定性选择；
- `visuals[]`：真实 `image`、来源 `source`、`ref`、`kind` 和容器；原图/重绘还需逐字 `caption`，重绘还需 `data_source`。

示意图不得冒充实测图，数字和单位不得凭印象补齐。页数写入 `constraints.slide_count`（精确）或 `max_slides`；超限/不符为硬失败。保存 `/app/work/deck_spec.json` 后先检查：

```bash
python3 /skills/weekly-skill/scripts/ppt_workbench.py validate /app/work/deck_spec.json --out /app/work/validation.json
```

## 5A. 有起始 deck：保留原稿局部编辑

```bash
python3 /skills/weekly-skill/scripts/ppt_workbench.py inspect /input/starting.pptx --out /app/work/base_manifest.json
python3 /skills/weekly-skill/scripts/ppt_workbench.py edit /input/starting.pptx /app/work/edits.json --out /app/work/deck.pptx
```

把 `base_manifest.json` 的 `template_hashes` 写入 `edits.json.expected_template_hashes`。支持 `replace_text`、`set_notes`、`insert_image`；替换必须精确且唯一，页数和 master/layout/theme 哈希不得变化。图片默认 `fit:"contain"`，必须有非空 `source`。

## 5B. 只有模板：真实模板实例化（不是 Office 自动化空口建议）

```bash
python3 /skills/weekly-skill/scripts/template_workbench.py profile /input/template.pptx --out /app/output/template_profile.json
python3 /skills/weekly-skill/scripts/template_workbench.py instantiate /input/template.pptx /app/work/deck_spec.json \
  --out /app/work/deck.pptx --report /app/output/instantiation.json
```

`instantiate` 会：

1. 复制真实模板包并移除模板示例页及其 notes 关系；保留所有 slide master、layout、theme 部件字节不变；
2. 每页链接选中的实际 layout，克隆其中可编辑 `<p:sp>` 占位符及其样式/几何，写入标题、正文、额外 `placeholder_text` 和独立备注；
3. 按 PNG/JPEG 原始像素等比 contain 插图，记录源图 SHA-256、请求容器和实际容器；
4. 原子写出并验证 ZIP、presentation 关系和页数；相同输入/操作可字节复现。

缺 title/body/额外槽位时默认**失败且不写 deck**。只有明确接受降级时才在规格或单页设置 `allow_textbox_fallback:true`；回退框会列入 `textbox_fallbacks`，最终状态保持 `partial`，不得称为占位符继承。

## 6. 图表适配与整册审计

新插图默认等比，无需二次拉伸。已有变形图用 `fit-images`：

```bash
python3 /skills/weekly-skill/scripts/template_workbench.py fit-images /app/work/deck.pptx /app/work/fit_rules.json --out /app/work/deck_fitted.pptx
```

规则示例：`{"operations":[{"slide":3,"picture":"Fig 3A","left":1,"top":1.5,"width":5,"height":3}]}`。工具在容器内等比缩放并居中，不自动裁切；源关系缺失、尺寸不可读或越界会失败。

```bash
python3 /skills/weekly-skill/scripts/template_workbench.py audit /app/work/deck.pptx --template /input/template.pptx --out /app/work/template_audit.json
```

**硬检查**：模板部件增删/变化、画布尺寸、逐页 layout 链接、对象边界、图片关系、裁切修正后的图片比例、notes 关系与备注覆盖。**复核项**：显式字号下限、CJK/Latin 溢出估计、autofit 缩字、占位符缺失/孤立、标题位置一致性、页脚/页码和字体回退。profile 包含全部 theme、master→theme/layout 关系以及 EA/CS/脚本字体。硬检查通过不证明科学内容或视觉质量。

## 7. 一键 finalization 与 `output_contract`

```bash
python3 /skills/weekly-skill/scripts/ppt_workbench.py finalize \
  --case /input/case.json --deck /app/work/deck.pptx --spec /app/work/deck_spec.json \
  --template /input/template.pptx --out-dir /app/output
# 有起始 deck 时加：--base /input/starting.pptx
```

该命令复制并检查可编辑 deck，生成 mapping/validation/manifest/profile/audit/diff，逐页比较规格与实际标题、要点、备注和图来源，再使用独立 LibreOffice 用户配置和全新临时目录导出，核对 PDF 页数=PPTX 页数=PNG 数。旧 PDF/PNG 不能冒充新导出。无论后续视觉复核是否完成，都会写 `result.json`；缺少真实 deck 时为 `failed`，其余未决项为 `partial`。

未知/案例特有 contract 字段用 JSON 对象通过 `--overrides /app/work/result_overrides.json` 提供；`case_id`、计算所得 `status`、机器生成的 artifact/check 字段不可覆盖。未填字段保留 `null` 并进入 `exceptions`，不能编造。

### 逐页复核后才允许 success

打开每张 `/app/output/deck-N.png`，核对文字/乱码、字体替换、裁切、比例、图号/单位、页脚、模板样式和备注。写 `/app/work/visual_review.json`：

```json
{"deck_sha256":"<复制 manifest.json 的 deck_sha256>","slides":[{"slide":1,"png":"/app/output/deck-1.png","pass":true,"issues":[]}]}
```

复核必须绑定当前 deck SHA-256；每张当前 PNG 都必须有匹配路径和结论。然后重跑同一 `finalize` 命令并加 `--review /app/work/visual_review.json`。缺少复核、deck/路径不匹配、任何页未通过、规格与 PPTX 不一致、内容/硬审计/导出失败都会保持 `partial`。自动测试不得伪造视觉复核。

## 8. 异常处置

| 异常 | 行为 |
|-|-|
| 模板版本哈希不符、无 layout、缺请求槽位 | 停止；保留输入和错误，不新建通用骨架冒充 |
| 文本溢出/标题过长 | 先删减、换行、换版式或调容器；不靠不可读缩字，复核 PNG |
| 字体回退 | 记录 `fc-match` 与 `pdffonts` 实际结果；必要时改用可用字体并重新渲染 |
| 图片缺失/失真/越界 | 缺源硬失败；contain/fit-images 修复；不支持自动测比例的类型标为复核项 |
| 缺图号/caption/data_source、缺证据/备注、页数不符 | 内容硬校验失败，最终 `partial` |
| LibreOffice/pdftoppm 缺失、超时、无新 PDF、页数/PNG 数不符 | `render.json` 记录失败阶段及可用的 stdout/stderr；保留 PPTX，最终 `partial` |
| deck 不可读/不存在 | 尽早写 `result.json.status=failed`，不声称已有可编辑交付 |

## 9. 最小示意与自查

```bash
python3 /skills/weekly-skill/scripts/selftest.py
```

自测在临时目录生成自己的合成模板、规格和 PNG，不是正式案例或成绩。交付前确认：模板真实继承、页数正确、每页证据/备注/图号一致、图片未拉伸、所有 contract 字段有值或明确异常、PDF/PNG 属于当前 deck 且逐页看过、版本 diff 与不确定性齐全。

限制：SmartArt、嵌入图表、复杂组合对象和母版改写不由局部编辑器处理；复杂模板若槽位语义不明，应由模型依据 profile/预览选择，必要时 `partial`。LibreOffice 渲染不保证与每台 PowerPoint 环境完全相同，因此保留字体和预览记录。
