---
name: weekly-skill
description: Audience-, duration-, page- and evidence-aware academic presentation planning and delivery. Use when paper or research materials must become a source-traceable slide narrative for a stated goal and audience under exact/min/max slide and talk/Q&A constraints. Selects and times slides without losing reserves, binds every claim to verified source locators, records per-slide uncertainty and Q&A, writes independent timed speaker notes, generates or edits an editable PPTX while preserving supplied template parts, and gates completion on real PDF/PNG rendering plus hash-bound per-page visual review.
---

# 按听众与时长组织学术汇报

把**已有论文/研究材料**组织成面向特定听众、符合固定时长和页数、逐页可追溯且可实际交付的演示稿。模型负责科学判断；`presentation_planner.py` 负责确定性的约束、取舍、时间和结构校验；`ppt_workbench.py` 负责 OOXML 生成/局部编辑、备注、图片、检查、真实渲染和结构化结果。

## 1. 适用范围与边界

适用于组会、开题/中期、答辩、项目评审、合作者汇报和面向非专业听众的研究介绍。输入应当已有可读取的研究内容和任务约束。

不替代论文精读、统计分析、学术写作成稿或科研素材生产。不根据文件名、领域标签或常识补造实验、数字、图表、引用、模板状态或渲染结果。`verified` 是对“已对照真实来源”的记录，不是对研究真伪的保证。

## 2. 运行时输入与输出

| 路径 | 用途 |
|-|-|
| `/input/case.json` | 读取 `case_id`、原始 `output_contract`、材料/起始 deck/模板和约束 |
| `/input/task.md` | 读取报告目标、听众、时长、页数、编辑指令和导出要求 |
| `/input` 中实际材料 | PDF、文本、数据表、图片、起始 PPTX 等事实依据 |
| `/app/work` | `plan.json`、编辑操作、合并后的 contract 值和中间规格 |
| `/app/output` | 最终 PPTX/PDF/PNG、计划、证据映射、QA、检查记录和 `result.json` |

脚本安装后的典型路径为 `/skills/weekly-skill/scripts/`。本地开发时将下文路径替换为当前 `weekly-skill/scripts/`。

### 必交付文件

- `result.json`：含正确 `case_id`、原始 `output_contract`、其要求的**每一个字段**、`status`、哈希化 `sources`、`uncertainty`、`changes`、`errors` 和 `artifacts`；
- `deck.pptx`：真实可编辑文本、图片和逐页备注；
- `deck.pdf` 与 `deck-1.png … deck-N.png`：由最终 PPTX 实际导出，页数一致；
- `timed_plan.json`、`plan_validation.json`、`audience_strategy.json`、`qa.json`；
- `deck_spec.json`、`mapping.json`、`manifest.json`、`diff.json`、`layout.json`、`render.json`、`run_report.json`；
- 起始 deck 模式另有 `base_manifest.json`；首轮未审图时另有 `review_scaffold.json`。

## 3. 依赖与诚实降级

- 两个脚本均只使用 Python 标准库；新建/编辑 PPTX 不依赖 `python-pptx`。
- 真实导出需要 `soffice`/LibreOffice、`pdfinfo`、`pdftoppm`；若存在 `pdftotext`、`pdffonts`，还记录渲染文字和字体信息。
- PDF 正文、扫描页、原图和字体应使用运行时实际可用的 PDF/OCR/渲染/字体工具读取。图片插入只接受真实 PNG/JPEG；PDF/SVG 先渲染。
- 缺工具、缺材料、缺图或导出失败时保留已完成文件并标 `partial`/`failed`，不得把旧预览、空白文件或预期路径冒充满血交付。

## 4. 不可跳过的完成门槛

只有同时满足以下条件，`status` 才能为 `success`：

1. 目标、听众类型、先验知识和关注点明确；
2. 精确/最小/最大页数、总时长、问答与缓冲约束无冲突；
3. 问题—方法—结果—结论主线完整，页级取舍和 reserve 原因可复核；
4. 每页主张、显式 claims、证据 ID、实际 `source`、细粒度 `locator`、`verification`、独立备注和 `uncertainty` 列表齐全；
5. 所有用于成功交付的证据均为 `verified`，图表文件真实存在，重绘和示意图有明确标识；
6. PPTX 页数、标题、备注、图片与规格一致，起始模板已有母版/版式/主题部件未改变；
7. 最终 PPTX 产生真实 PDF 和逐页 PNG，PDF 页数等于 PPTX 页数，几何/文字检查无错误；
8. 每页 PNG 均被实际打开检查，review 与 PPTX/PNG 哈希一致且观察记录完整；
9. `output_contract` 所有字段有非空的有效值，`missing_output_fields=[]`，且无未解决错误。

计划内容/证据校验失败时，流程可继续保留一个 `partial` 可编辑稿，但报告门会阻止成功。目标/听众不足而无法判断时为 `unjudgeable`；结构性约束或运行错误导致没有 deck 时为 `failed`。

## 5. 执行流程

### 第 0 步：读取实际输入并冻结约束

先读真实 `case.json`、`task.md` 和材料，不从标签推断科学内容。记录：

- **目标**：汇报后听众应理解、认可或决定什么；
- **听众**：类型、已知内容、术语背景、关注点、可能质疑和语言；
- **时间**：`duration_min` 含问答，`qa_min` 为问答，`buffer_min` 为换页/开场等不讲授缓冲；
- **页数**：`slide_count`/`exact_slides` 为精确值，`min_slides`、`max_slides` 为边界；
- **交付**：起始 deck、模板、指定编辑页、字体/配色/导出要求和原始 contract。

$$T_{talk}=T_{duration}-T_{QA}-T_{buffer}$$

若同一约束的别名或嵌套值互相冲突，明确报错，不自行选择一个值。真实总时长相等但表述不同（如 `duration_min` 与 `total_minutes`）也会检查一致性。

生成完整字段骨架：

```bash
python3 /skills/weekly-skill/scripts/presentation_planner.py scaffold --out /app/work/planner.schema.json
```

### 第 1 步：写带来源的候选页计划

写 `/app/work/plan.json`。候选页可以多于最终页数。每页至少填写：

| 字段 | 要求 |
|-|-|
| `id`, `section` | 唯一字符串 ID；`title/outline/question/method/result/conclusion/limitation` |
| `claim`, `key_points` | 一页一个可讲主张；短要点保留原始数字、单位和条件 |
| `claims` | 显式主张数组；必须包含主主张，每项以 `evidence_ids` 绑定本页证据 |
| `priority` | `required/high/optional`；必需页超过容量会失败 |
| `audience_relevance` | 0–3；只在同一优先级溢出时用于取舍，不重排最终叙事顺序 |
| `audience_reason` | 说明此页如何服务该目标和听众，而非“因为论文有这一节” |
| `minutes` | 相对时间权重；分配器归一化到净讲述时间 |
| `claim_strength` | `established/supported/preliminary/speculative` |
| `evidence_strength` | `direct/inferential/background`；强度对齐规则只是保守结构检查 |
| `evidence` | 每项含 `id/type/ref/source/locator/quote/verification/supports`；无原文短引时可留空 `quote`，但不能省略定位 |
| `visuals` | 实际图片及来源定位；`redraw` 必须有 `data_source` 和 `data_mapping`，`schematic` 必须有明确示意图图注 |
| `speaker_notes` | 至少 20 字符，提供强调、过渡、限定和备查定位，不照抄页面 |
| `uncertainty` | **每页必须有此键**；未知时可填具体事项，无额外事项则用 `[]` |
| `qa` | 问题、`concern`、回答要点、实际 source/locator、可选 backup slide |

`source` 应是实际文件或可解析输入，`locator` 应是 PDF 页码/面板、章节、表行、公式、段落等。只有实际对照后才能标 `verified`；否则用 `unverified` 或 `missing`，并写清不确定性。

### 第 2 步：确定性取舍与时间分配

```bash
python3 /skills/weekly-skill/scripts/presentation_planner.py allocate /app/work/plan.json --out /app/output/timed_plan.json
python3 /skills/weekly-skill/scripts/presentation_planner.py validate /app/output/timed_plan.json --out /app/output/plan_validation.json
```

规则：

1. 先选全部 `required`，再选 `high`、`optional`；同优先级容量不足时按 `audience_relevance` 降序、原顺序稳定决胜；
2. 入选页最后恢复候选计划中的原顺序，避免为了相关性数值打乱叙事；
3. 未入选页进入 `reserve_slides`，保留内容、证据和 `reserve_reason`，不静默消失，也不自动突破固定页数；
4. 精确页数、最小/最大页数、候选页数量和必需页数量必须可同时满足；
5. 使用带最小 0.01 分钟约束的最大余数法分配，避免把舍入误差全压到最后一页；每页输出 `planned_minutes`、`planned_seconds`、`start_min`、`end_min`；
6. 若净时长不足以让每页至少 0.01 分钟，明确失败；`timing_warnings` 标出过短/过长页；
7. `note_load` 是备注负载提示。只有 `verbatim_notes=true` 时才按配置启发式检查逐字稿是否超过时间容量，不把提示当成实测演讲速度。

`validate` 返回非零退出码时读取 `plan_validation.json` 定位；不要只看 shell 是否执行过。

### 第 3 步：生成听众策略、证据映射与问答

```bash
python3 /skills/weekly-skill/scripts/presentation_planner.py map /app/output/timed_plan.json --out /app/output/plan_mapping.json
python3 /skills/weekly-skill/scripts/presentation_planner.py qa /app/output/timed_plan.json --out /app/output/qa.json
```

`map` 同时保留入选页与 reserve 的主张、证据、视觉、备注、时间和不确定性。`qa` 至少两条有来源的问题；backup 可引用入选页或 reserve 页，但 reserve 会明确标成 `reserve_only_not_in_fixed_deck`，不得谎称已经在 PPTX 中。若允许增加备询页，必须在明确页数约束下另行编辑并重新检查总页数。

### 第 4 步：生成或编辑真实 PPTX

适配规格：

```bash
python3 /skills/weekly-skill/scripts/presentation_planner.py to-deck /app/output/timed_plan.json --out /app/work/deck_spec.json
```

适配器把每页证据、显式 claims、不确定性、听众理由和时间全部带入 deck；备注追加时间线、证据备查、不确定性和 QA 提示。

**有起始 deck/模板**：必须编辑实际包，不得新建一个近似模板替代。使用 `inspect` 读取槽位，准备 `edits.json` 或在 plan 的 `edit_operations` 中给出明确操作。支持 `replace_text`、`set_text`、`set_notes`、`insert_image`、`duplicate_slide`、`delete_slide`、`move_slide`。`case` 自动加入起始文件 SHA-256、模板哈希和最终页数锁。已有母版/版式/主题部件必须字节不变；若原文件没有备注基础设施，新增 notes master 会列入 `template_parts_added`。

**没有起始 deck**：`build` 生成最简 16:9 可编辑网格，真实插入 PNG/JPEG 并写备注。不能把此骨架冒充组织方模板。

### 第 5 步：一条命令运行并先保存诚实结果

推荐用规划器统一执行；它会先写计划/校验，再调用工作台，始终尽量留下 `result.json`：

```bash
python3 /skills/weekly-skill/scripts/presentation_planner.py case \
  --case /input/case.json --task /input/task.md --plan /app/work/plan.json \
  --out /app/output --work /app/work
```

按需添加：

```text
--base /input/starting.pptx --edits /app/work/edits.json
--values /app/work/output_values.json
--review /app/work/review.json
```

`plan.output_values` 与 `--values` 都可提供 case-specific contract 字段；后者覆盖前者。标准产物路径会按字段名填入，但 `summary`、特定结论等字段必须由模型依据真实结果提供。首轮没有 `--review` 时，即使其他检查通过也只能是 `partial`，并生成 `review_scaffold.json`。

### 第 6 步：实际审阅每一页 PNG，再重跑门禁

打开所有 `deck-N.png`，同时对照 PDF 文本、manifest、源文件与任务。逐页检查：

- 文本溢出/遮挡、图表裁切、字体缺字/符号替换、可读性、来源标签；
- 标题是否仍是原主张，数字/单位/公式/图号是否一致；
- 模板配色/母版/版式、图像长宽比和页数是否符合要求；
- 备注是否提供页面之外的过渡、限制与备查定位，时间是否可讲。

从 `review_scaffold.json` 复制为 `/app/work/review.json`，保留 `pptx_sha256`、每页 `png` 和 `png_sha256`，在实际查看后填写：

```json
{
  "pptx_sha256": "<from scaffold>",
  "slides": [{
    "slide": 1,
    "png": "/app/output/deck-1.png",
    "png_sha256": "<from scaffold>",
    "inspected": true,
    "checks": {"text_overflow": true, "figure_cropping": true,
                "font_glyphs": true, "legibility": true, "source_labels": true},
    "pass": true,
    "issues": [],
    "observations": "<具体看到的标题、图表、来源与版面状态>"
  }]
}
```

这里 `true` 表示该项**检查通过**，不是“存在溢出/裁切”。必须为每页写非空 `observations`。缺页、重复页、额外页、未 inspection、错误哈希、缺检查项或未通过均会失败。不得未看图就批量填 `true`。

随后使用同一 plan 重跑并加 `--review /app/work/review.json`。相同规格使用固定 ZIP 元数据，PPTX 哈希可复现；任何内容/图片/模板变化都必须生成并审阅新预览，不能复用旧 review。

## 6. `result.json` 规则

结果至少具有：

```json
{
  "case_id": "<case.json 的实际 case_id>",
  "status": "success|partial|failed|unjudgeable",
  "output_contract": "<原始对象>",
  "sources": [{"path": "<实际输入>", "bytes": 0, "sha256": "<actual>"}],
  "uncertainty": ["<deck/page/运行不确定性>"],
  "changes": [{"op": "create_slide", "slide": 1, "reason": "<actual reason>"}],
  "errors": [],
  "missing_output_fields": [],
  "artifacts": {"deck": "/app/output/deck.pptx"}
}
```

此外，原始 contract 的每个字段都作为顶层字段出现。若 contract 是 JSON Schema，则处理其全部 `properties`，不只处理 `required`。空 `changes` 可表示无修改；`uncertainty` 可为空，但失败/警告会如实汇入。任何其他必需产物为 `null`、空字符串或缺失路径时列入 `missing_output_fields` 并阻止成功。

## 7. 异常处理

| 情况 | 处理 |
|-|-|
| 目标/听众/先验知识/关注点不足 | `unjudgeable`，列出缺失字段，不臆测 |
| 精确页数与边界冲突、必需页超容量、净时间不为正 | `failed` 并指出冲突；先修改计划或请求约束调整 |
| 低优先级页溢出 | 进入 reserve，保留原因；不静默删除、不自动计入净时间 |
| 证据未核实、claim 绑定错误、备注/QA 不合格 | 可生成 `partial` deck；planning gate 和 uncertainty/errors 阻止成功 |
| 缺图、低分辨率、位图无法取数 | 尽量真实渲染/OCR；仍不能确认则 `unverified/missing`，不造数字或曲线 |
| 结论强度与证据类型不匹配 | 降低措辞或补充真实证据；结构规则不代替科学审查 |
| 起始 deck 版本/模板哈希变化 | 拒绝覆盖；重新 inspect 并生成明确 edits |
| 字体/公式/符号丢失、版面溢出 | 修复后重渲染；保留 warning/error 和版本记录 |
| LibreOffice/Poppler 缺失、超时、页数不一致 | 保留 PPTX/计划并标 `partial`；无真实 PDF/PNG 不得成功 |
| 缺 visual review 或 contract 值 | 保持 `partial`，列出具体缺失项 |

## 8. 最小调用示例（合成接口示意）

> 以下仅说明接口，不是正式案例、研究结论或测评结果。完整可运行合成输入见测试中的计划构造器。

```bash
python3 /skills/weekly-skill/scripts/presentation_planner.py scaffold --out planner.schema.json
# 按真实材料填写 plan.json 后：
python3 /skills/weekly-skill/scripts/presentation_planner.py case \
  --case case.json --task task.md --plan plan.json --out output --work work
```

单页字段片段：

```json
{
  "id": "s4", "section": "result", "priority": "required", "audience_relevance": 3,
  "claim": "Synthetic claim 4",
  "claims": [{"text": "Synthetic claim 4", "kind": "quantitative", "evidence_ids": ["s4e1"]}],
  "key_points": ["Synthetic support 4 with 2.5 mg"], "minutes": 1.4,
  "audience_reason": "Synthetic evidence needed for the stated decision",
  "claim_strength": "preliminary", "evidence_strength": "direct",
  "evidence": [{"id": "s4e1", "type": "figure", "ref": "Synthetic Fig 1",
                 "source": "/app/work/synthetic.txt", "locator": "paragraph 4",
                 "quote": "Synthetic statement 4.", "verification": "verified",
                 "supports": "Synthetic claim 4"}],
  "visuals": [], "speaker_notes": "Explain the synthetic boundary and use paragraph 4 for backup.",
  "uncertainty": [], "qa": []
}
```

首轮示意状态为 `partial`，原因是尚未实际审图；真实 PNG 审阅并传入 `--review` 后，仍须所有其他门禁和 contract 字段通过才可能为 `success`。

## 9. 自查、测试与已知限制

```bash
python3 -m unittest discover -s /skills/weekly-skill/tests -v
```

测试使用合成文本/图片和临时目录；有 LibreOffice/Poppler 时执行真实 PDF/PNG 测试，否则明确跳过。它们验证软件行为，不验证论文科学结论。

已知限制：最简新建模板不等于精美设计；复杂 SmartArt、嵌入对象、动画和公式可能需专用 Office 工具；几何和文本提取不能代替逐页审图；计划时间不是实测计时；reserve 默认可审计但不在固定页数 PPTX 中；证据强度标签不能替代实验设计、统计和因果审查。
