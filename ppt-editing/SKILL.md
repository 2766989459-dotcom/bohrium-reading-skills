---
name: weekly-skill
description: >-
  Convert actual papers or research materials into editable, audience-aware academic PPTX decks.
  Rebuild the paper into a one-claim-per-slide question→method→evidence→takeaway narrative;
  bind every visible claim to source/page/figure/table locators, verbatim quantitative evidence,
  visual provenance and independent speaker notes; respect exact slide/time limits and supplied
  master/layout/theme through hash-checked local edits; run real LibreOffice PDF/PNG export,
  geometry/spec consistency checks and final-PPTX/mapping/PNG-hash-bound human/agent review;
  always emit complete result.json with honest success/partial/failed status. Use for paper
  presentations, journal clubs, group meetings, thesis/conference talks and template-constrained
  revision of a supplied academic deck. Not for inventing scientific findings or beautifying data.
---

# 论文转学术 PPT：主线、证据、受众与可复核交付

模型负责**实际阅读与科学判断**；`scripts/ppt_workbench.py`（由已测试的 ppt-workbench 3.0 适配为 3.1-paper）负责确定性的 OOXML 构建/编辑、证据结构、时间/页数检查、模板保护、真实导出和结果合同。不得从文件名、领域标签、模板文字或本说明中的示例补造论文内容。

## 1. 完成标准与状态

读取 `/input/case.json`、`/input/task.md` 和实际材料；中间文件放 `/app/work`，最终文件放 `/app/output`。提交包只有文本；PPTX/PDF/PNG 均在案例运行时生成。

成功交付必须同时具备：

- `deck.pptx`：可编辑文字/图片和逐页独立备注，页数、页序、受众、时长和起始 deck/模板符合要求；
- `deck_spec.json`、`mapping.json`：主线、逐页 claims、精确 evidence locators、视觉归属、时间分配、备注与不确定性；
- 本次最终 PPTX 实际导出的 `deck.pdf` 和 `deck-1.png … deck-N.png`，页数一致；
- `manifest.json`、`diff.json`、`validation.json`、`layout.json`、`render.json`、`run_report.json`；编辑模式另有 `base_manifest.json`；
- 实际检查论文/任务和每一张当前 PNG 后的 review；几何通过不等于科学正确或视觉合格；
- `result.json` 含正确 `case_id`、原始 `output_contract` 及其中声明的**每个顶层字段**，并有真实 `status/sources/uncertainty/changes/artifacts`。

`success` 只在严格校验、真实渲染、版面/spec 一致性、hash-bound 内容+逐页复核、合同字段全部通过且无 errors 时成立。已有 deck 但存在未核实来源、缺图、渲染失败、未复核、合同缺字段或视觉问题时为 `partial`；没有可交付 deck 时为 `failed`。材料缺失、无法判断和运行异常分别写入 `uncertainty/errors`，不得用旧预览或确定措辞掩盖。

## 2. 依赖与入口

```bash
WB=/skills/weekly-skill/scripts/ppt_workbench.py
python3 "$WB" --help
```

- 构建、读取、局部编辑、校验：Python 3 标准库，无第三方 Python 包。
- 成功渲染：`soffice`/LibreOffice、`pdfinfo`、`pdftoppm`；可用时以 `pdftotext` 核对 PDF 文本、`pdffonts` 记录字体。实际版本和命令写入 `render.json`。
- 先读 `environment/resources.yaml` 和实际可用工具。PDF 正文用运行时 PDF 文本工具，扫描页用 OCR；原图从实际 PDF 页面渲染后裁剪。不要把不存在的工具、字体或软件状态写成已执行。

## 3. 先建立论文事实底稿，再组织页面

### 3.1 读输入和约束

1. 列出并读取实际输入，保留材料文件名、SHA-256（pipeline 自动记录）和 PDF 物理页码；物理页与论文印刷页不同时写清两者。
2. 从 case/task 提取：`case_id`、原始 `output_contract`、固定/最高页数、听众背景与目的、总时长、问答预留、语言、指定软件、起始 PPTX 和模板规则。冲突或缺失不得自行补成事实。
3. 通读摘要之外的正文、图注、表头/表注、方法、讨论/限制和必要补充材料。记录论文自己的研究问题、实际贡献、关键证据、结论边界。
4. 建立图表清单：图/表编号、panel、标题/图注、数值与单位、所在页、本文结果/本文示意/他人结果、可提取性。示意图不能当实验数据；位图不能反推出原数据。

如 PDF 加密、OCR 失败、公式只可读为图片或图中文字不可辨认，保留可核实部分并标 `unverified/missing + uncertainty`。不要用常识补齐。

### 3.2 先写贡献主线，不按论文段落切页

在 `/app/work/deck_spec.json` 的 `narrative` 中明确：

- `research_question`：论文自己的具体问题；
- `contribution`：论文实际做了什么，不写未经支持的“首次/领先”；
- `takeaway`：希望听众记住且被结果支持的结论；
- `audience_need`：该听众需要理解、评价或据此做什么；
- `key_result_slides`：承载决定性证据的页 ID，至少一页且必须对应 `section=result`。

页序通常采用 **question → method → result(s) → conclusion**，limitation 可放在结论前后，但不得掩盖边界；标题页若在则必须为第 1 页。结果按“支持结论的证据链”排序，而非按 Figure 1、2、3 机械复述。对于方法驱动的论文，也要让方法页服务于研究问题和后续结果解释。

受众适配是内容取舍而非换口号：跨学科听众只解释理解主张所必需的术语；同行听众优先实验设计、效应与限制；答辩/决策场景突出证据强度和边界，但不能把相关写成因果。固定页数不足时先合并目录/背景/次要方法，不删决定性证据和真实限制。

### 3.3 页级信息和时间预算

每页填写：

- `id/section/title/bullets`：标题是可支持的主张，一页一个主张；最多 5 条短要点，每条不超过 100 字符，标题不超过 100 字符、要点总字符不超过 450。建议更少，不能用自动缩小字体藏下长文。
- `duration_sec`：每页正数；所有页合计不得超过 `(duration_min-reserve_min)×60`。关键结果通常需要更多时间，标题/过渡页更少。
- `constraints.audience/duration_min/reserve_min/slide_count/max_slides/language`：与实际任务一致。若任务只给最高页数，不虚构 exact slide_count。
- `speaker_notes`：写“上一页→本页”的承接、口头强调、限制、可能追问及备查 locator；不只是朗读页面。脚本检查至少 20 字符和过度相似，但长度通过不代表备注有用。
- `uncertainty`：逐页记录未解决的来源、OCR、解释和材料问题；第二轮起 deck 级 `changes[]` 记录 `version/slide/reason/before/after`。

## 4. claim → evidence → visual：每页都可回溯

### 4.1 Claims 与定量保真

- `claims[]` 的 `text` 对应当前标题或要点，`kind` 为 `quantitative|factual|method|interpretation`，`evidence_ids` 指向本页证据。
- 若完全省略 `claims`，脚本可把标题/要点绑定到本页全部证据；**一旦显式提供，就必须逐条覆盖所有非空标题和要点**。严格模式中含数字的页面必须显式绑定，复杂结果页都应显式绑定。
- 每条 evidence 含唯一 `id/type/ref/source/locator/verification/supports`，`type ∈ figure|table|section|page|equation|data|supplement`。`source` 是实际文件，`locator` 精确到 PDF 页、panel、表行或章节段落，`supports` 说明支持关系。
- `quote` 是短原文/图注/表头/OCR 标签。定量 claim 必须链接含对应数值和单位的 quote；脚本逐项比对数字及常见单位，不能“按印象取整”。若数值是新计算，页面须标明派生属性，并在 `derivation` 写清公式和输入；仍需原始输入证据，derivation 不是绕过核对的借口。
- 只有逐项读原文后才标 `verified`；否则 `unverified` 或 `missing`，最终保持 partial。脚本的字符串/数字检查不能证明语义或因果解释正确，最后仍须内容 review。

### 4.2 图表和归属

`visuals[]` 每项包含：

- `kind=original|redraw|schematic|table`、保留原编号的 `ref`、实际 `source/locator/image/caption`；
- `evidence_ids`：连到同页证据，不允许“图在这里、证据在别处却无法对应”；
- `attribution=paper|external|author`：区分本文材料、他人材料和汇报者新绘；external/author 必须把 `credit` 原文放进可见 caption；
- original 使用真实论文裁剪图；redraw 必须有 `data_source + data_mapping`，缺列或映射就停止重绘；schematic 的 caption 必须明确写 `schematic/示意`，不能伪装为实验结果；
- 图片只接受真实 PNG/JPEG，PDF/SVG 先渲染。读取实际像素并默认 contain 保持纵横比；不得用占位图、臆造曲线或无边框拉伸掩盖缺失。

新建网格每页最多两个视觉元素；更复杂时调整叙事分页，但不得突破固定页数。模板模式下应使用真实槽位，而不是叠图遮挡旧内容。

## 5. 一条命令运行：新建与保模板编辑

先生成结构说明，再据实际论文写 spec；不要保留尖括号示例：

```bash
python3 "$WB" scaffold --out /app/work/deck.schema.json
```

### 5.1 无起始 deck/模板

```bash
python3 "$WB" case \
  --case /input/case.json --task /input/task.md \
  --spec /app/work/deck_spec.json \
  --values /app/work/output_values.json \
  --work /app/work --out /app/output
```

`output_values.json` 只填自动路径无法表达的合同字段，例如 `{"summary":"依据实际交付填写；未知不编造"}`。PPTX/PDF/PNG、mapping、spec、sources、status 等自动字段不能被手写假路径覆盖。

### 5.2 提供 starting deck 或模板时必须编辑原包

不得新建内置 16:9 文件冒充模板，也不得因槽位不足而静默放弃模板。先检查实际页面、shape 名称/ID、备注、图片、版本：

```bash
python3 "$WB" inspect /input/starting.pptx --out /app/work/base_manifest.json
```

编写 `/app/work/edits.json`，复制 inspect 的 `sha256` 和 `template_hashes` 为乐观锁。操作按顺序执行，结构操作后页码立即更新：

```json
{
  "expected_sha256": "<base_manifest 的实际 sha256>",
  "expected_template_hashes": {"<逐项复制实际部件路径>": "<实际 sha256>"},
  "expected_slide_count": 6,
  "operations": [
    {"op":"duplicate_slide", "slide":2, "position":3},
    {"op":"set_text", "slide":3, "shape":"Title 1", "text":"<新的页级主张>"},
    {"op":"replace_text", "slide":3, "shape":"Body 1", "old":"<唯一原文>", "new":"<短要点>"},
    {"op":"set_notes", "slide":3, "text":"<独立过渡、限制与备查 locator>"},
    {"op":"insert_image", "slide":3, "path":"/app/work/fig3a.png", "source":"paper.pdf p8 Fig 3A",
     "left":6.0, "top":1.5, "width":6.0, "height":3.4},
    {"op":"move_slide", "slide":3, "position":2},
    {"op":"delete_slide", "slide":6}
  ]
}
```

- `replace_text` 的原文必须匹配且唯一；`set_text` 的 shape 必须唯一，换行会成为真实段落并保留该槽位的段落/字符样式。
- duplicate 保留布局/形状/媒体关系但另建备注；delete 不传递删除共享媒体；move 只改页序。所有结构变化必须显式记录。
- insert_image 默认把给定矩形当 contain box；只有明确需要时才使用 `allow_distortion:true`，并须视觉复核。
- 最终 spec 必须描述**编辑后的实际 deck**。pipeline 会核对页数、标题、每条要点、备注及每个 spec 图片的 SHA-256 是否出现在对应最终页面。
- master/layout/theme 必须 byte-identical；起始 hash 不符、shape 歧义、图片越界会停止，不覆盖他人新版本。

```bash
python3 "$WB" case \
  --case /input/case.json --task /input/task.md \
  --spec /app/work/deck_spec.json --base /input/starting.pptx \
  --edits /app/work/edits.json --values /app/work/output_values.json \
  --work /app/work --out /app/output
```

流水线先写 partial，再原子发布 deck，并保存 spec/mapping/manifest/diff。不要等所有美化结束才首次运行；有可讲草稿就先拿到真实预览和可回退结果。

## 6. 两轮复核：看论文，也看每一张 PNG

首次 `case` 即使其他检查通过，也会因没有 review 而保持 partial，并生成绑定当前文件的 `/app/output/review.template.json`。

1. **内容复核**：逐项对照实际论文、任务与 mapping。检查问题/贡献是否忠实，关键结果是否支撑 takeaway，页序是否适合听众与时间，claim/evidence 是否对应，数字/单位/panel 是否一致，他人结果/示意是否标明，备注是否有承接和备查而非重复。
2. **逐页视觉复核**：实际打开每张 `deck-N.png`，检查文本溢出/异常缩小/乱码/字体替换，图片拉伸/裁切/遮挡/分辨率，标题与要点可读性，图号/图注/单位/来源标签，以及模板配色、页脚和页面边界。
3. 有问题就改 spec/edits 并重跑；不能仅修改 review 让问题消失。几何和 PDF 标题检查只是辅助。
4. 实际完成后，把**最新** review template 复制为 `/app/work/review.json`，只在真实检查后把相应字段设为 true；保留当前 `pptx_sha256/mapping_sha256/png_sha256`。所有判断的初始值都是 false，不得批量盲填。

review 顶层包含：

```json
{
  "pptx_sha256": "<template 中当前 PPTX hash>",
  "mapping_sha256": "<template 中当前 mapping hash>",
  "narrative_review": {
    "inspected": true, "pass": true, "issues": [],
    "checks": {"mainline_fidelity":true, "audience_time_fit":true,
               "claim_evidence_fidelity":true, "number_unit_fidelity":true,
               "notes_transitions":true}
  },
  "slides": [{
    "slide":1, "inspected":true, "png":"/app/output/deck-1.png",
    "png_sha256":"<template 中当前 PNG hash>", "pass":true, "issues":[],
    "checks":{"text_overflow":true,"figure_cropping":true,"font_glyphs":true,
              "legibility":true,"source_labels":true}
  }]
}
```

最后在同一命令追加 `--review /app/work/review.json`。相同 spec/起始包/操作的 PPTX ZIP 元数据是确定性的，未变内容的 hash 可复跑；任何内容或渲染变化都必须重新看图并更新 review。工具只验证 attestations 的完整性和 hash 绑定，不声称自动理解科学或图像。

## 7. result.json 与异常处理

`case` 原样保留 output_contract，并自动填常见字段：deck/spec/mapping/PDF/PNG、manifest/diff/layout/validation/render/run/review、sources/uncertainty/changes。案例特有字段由 values 提供；空值或占位文本进入 `missing_output_fields`，不能 success。

| 情况 | 处置 |
|-|-|
| PDF 加密、OCR 不可读、缺图、位图无法取数 | 尝试实际渲染/OCR；仍不能确认则 missing/unverified + uncertainty + partial |
| 定量 quote 不含页面数值/单位 | 回原文修正；确为计算值才写 derivation 和输入证据，不取整数掩盖 |
| 重绘缺数据列/映射 | 不生成伪数据；改用真实原图或 partial |
| 起始文件/模板 hash 不符 | 重新 inspect 并显式解决版本差异，不覆盖 |
| 槽位不足、shape 不唯一、文字溢出、图片越界 | 定位具体页/shape，改显式操作/内容；不静默重建或自动缩成不可读小字 |
| 页数或时间超限 | 合并次要内容、重新分配 duration_sec；必须服从固定上限 |
| 字体缺失、中文方框、图被裁 | 使用实际可用字体/几何修正，重渲染并重新看图；字体表不能替代看图 |
| LibreOffice/pdfinfo/pdftoppm 缺失或失败 | 保留可编辑 PPTX 和完整 partial；旧 PDF/PNG 会被清理，不得 success |
| SmartArt、嵌入图表、复杂组合/动画无法安全编辑 | 保留原对象并写 partial/uncertainty；不声称已修改，或用真实 Office 自动化后复核 |

## 8. 最小示例、独立命令与回归

以上 JSON 均为接口示意，不是正式案例答案、白板、比较结果或成绩。常用独立命令：

```bash
python3 "$WB" validate /app/work/deck_spec.json --case /input/case.json --strict --out /app/work/validation.json
python3 "$WB" build /app/work/deck_spec.json --out /app/work/deck.pptx
python3 "$WB" render /app/work/deck.pptx --out-prefix /app/work/deck --out /app/work/render.json
python3 "$WB" map /app/work/deck_spec.json --pptx /app/work/deck.pptx --out /app/work/mapping.json
python3 /skills/weekly-skill/tests/test_workbench.py
```

合成回归在临时目录生成文本、PPTX 和真实 PNG，不含组织方案例或二进制 fixture。它验证工具行为，不替代固定案例上的科学质量、效率或公平对照。

**边界**：普通文本 shape 和 PNG/JPEG 可精确编辑；复杂对象不静默重建。LibreOffice 预览不能证明另一版本 PowerPoint 完全相同；若任务指定其他软件而环境无法实际验证，须记录限制。主线和解释是否正确仍取决于模型对实际论文的阅读及最终 review。
