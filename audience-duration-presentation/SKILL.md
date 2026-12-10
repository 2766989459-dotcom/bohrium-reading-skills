---
name: weekly-skill
description: Audience- and duration-aware academic presentation organization. Converts paper material into an evidence-bound slide plan tailored to a stated goal, audience prior knowledge and concerns; reserves Q&A time, selects required/high-priority slides within a slide limit, normalizes per-slide speaking time, labels claim and evidence strength, prepares sourced Q&A and backup slides, then generates or locally edits an editable PPTX with speaker notes and real PDF/PNG previews. Use when a presentation must be organized for a specific audience and fixed duration rather than copied from paper sections.
---

# 按听众与时长组织学术汇报 Skill

把论文或研究材料组织成**面向特定听众、适配固定时长、每页有证据、可上台讲解**的学术汇报。工作对象是内容组织与交付，不是重新做论文精读或科研绘图。

本 Skill 分两层：

- `presentation_planner.py`：确定报告目标、听众适配、页级取舍、时间分配、证据强度和问答准备；
- `ppt_workbench.py`：将计划转成可编辑 PPTX，保留起始模板，插入真实图表，写备注并渲染预览。

模型负责从真实材料作科学判断；脚本负责确定性的选择、计时、结构校验和文件操作。

## 1. 适用与不适用

**适用**：组会、开题/中期、答辩、项目评审、基金申请、合作者汇报；尤其适合同一研究需要按听众和时长重新取舍的场景。

**不适用**：论文精读结论生成、学术写作成稿、科研绘图素材生产、统计分析本身。

## 2. 输入与输出（运行时契约）

| 路径 | 含义 |
|-|-|
| `/input/case.json` | `case_id`、`output_contract`、论文/材料、起始 deck、模板、报告目标、听众、时长、问答时间和页数约束 |
| `/input/task.md` | 汇报场景、具体编辑指令和导出要求 |
| `/input/*.pdf/.md/.txt/.csv/.json` | 事实底稿、图表与数据表 |
| `/app/work` | 计划、备询页、图片处理、manifest、diff 和校验记录 |
| `/app/output` | 最终演示稿、预览、证据映射和 `result.json` |

最终交付至少包括：

- `/app/output/result.json`：`case_id`、`output_contract` 全部原字段，以及 `status`、`sources`、`uncertainty`、`changes`；
- `/app/output/deck.pptx`：可编辑演示文件，含真实文本框、实际图片和演讲备注；
- `/app/output/deck.pdf`、`deck-*.png`：真实渲染预览；
- `/app/output/timed_plan.json`：入选页、备询页和逐页时间；
- `/app/output/mapping.json`、`qa.json`、`manifest.json`、`diff.json`：证据、问答、版本和模板完整性记录。

提交给平台的作品只含 Skill 文本资源；PPTX/PDF/PNG 是运行固定案例时生成的结果，不预置在提交包中。

## 3. 依赖

- `scripts/presentation_planner.py`、`scripts/ppt_workbench.py`：Python 标准库。
- `soffice`/LibreOffice 和 `pdftoppm`：真实 PDF/PNG 预览。
- `pdf-text-tool`、`ocr-tool`、`pdf-render-tool`：读取论文、扫描件和原图；`font-discovery` 处理字体。
- 插入图片必须为真实 PNG/JPEG；PDF/SVG 先渲染，不能用占位图或凭空生成的曲线替代原图。

## 4. 执行步骤

### 第 0 步：读真实材料和冻结约束

```bash
cat /input/case.json && cat /input/task.md && ls /input
python3 scripts/presentation_planner.py scaffold --out /app/work/planner.schema.json
```

读取实际论文，不从文件名或领域标签补造内容。明确：

- 报告目标：希望听众理解、认可或决定什么；
- 听众：类型、先验知识、关注点、可能质疑和语言；
- 时间：总时长、问答预留、净讲述时间；

  $$T_{\mathrm{talk}}=T_{\mathrm{duration}}-T_{\mathrm{QA}}$$

- 页数上限、起始 deck、模板和导出要求。

### 第 1 步：形成听众适配的页级计划（模型判断）

写 `/app/work/plan.json`。每页包含：

- `section`、`claim`、`key_points`：一页一个主张，使用短要点而非段落；
- `priority`：`required`、`high` 或 `optional`，用于取舍；
- `minutes`：希望分配的讲述时间；
- `audience_reason`：为什么该听众需要此页；
- `claim_strength`：`established/supported/preliminary/speculative`；
- `evidence_strength`：`direct/inferential/background`；
- `evidence`：图、表、章节、页码、公式或数据的 `type/ref/source`；
- `visuals`：原图、数据绑定重绘、示意图或表格的来源和实际图片；重绘必须有 `data_source`；
- `speaker_notes`：过渡、强调和备查证据，不重复页面文字；
- `qa`：可能问题、回答要点、来源和可选 `backup_slide`。

结论强度不得超出材料支持范围；示意图不能写成实验结果，预备性结论不能用确定性措辞。

### 第 2 步：按页数和净讲述时间分配

```bash
python3 scripts/presentation_planner.py allocate /app/work/plan.json --out /app/output/timed_plan.json
python3 scripts/presentation_planner.py validate /app/output/timed_plan.json --out /app/work/plan_validate.json
```

分配规则：

1. 先选 `required`，再选 `high`、`optional`；
2. 超过 `max_slides` 的页进入 `reserve_slides`，保留理由，不静默删除；
3. 必需页超过上限、净讲述时间不为正或优先级非法时失败；
4. 将入选页的 `minutes` 按比例归一化到 $T_{\mathrm{talk}}$，输出 `planned_minutes`，并检查四舍五入后的总时长；
5. 每页仍需有来源、听众理由、强度标签和备注；至少准备两条有来源的问答。

### 第 3 步：生成问答与证据映射

```bash
python3 scripts/presentation_planner.py map /app/output/timed_plan.json --out /app/output/mapping.json
python3 scripts/presentation_planner.py qa /app/output/timed_plan.json --out /app/output/qa.json
```

`mapping.json` 保存每页主张、时间、听众理由、主张/证据强度和来源；`qa.json` 保存问题、回答要点、来源和备询页。备询页不计入净讲述时间，但应能在问答时直接调用。

### 第 4 步：转成 deck 规格并保留模板

```bash
python3 scripts/presentation_planner.py to-deck /app/output/timed_plan.json --out /app/work/deck_spec.json
```

若提供起始 deck：

```bash
python3 scripts/ppt_workbench.py inspect /input/starting.pptx --out /app/work/base_manifest.json
python3 scripts/ppt_workbench.py edit /input/starting.pptx /app/work/edits.json --out /app/output/deck.pptx
```

`edits.json` 使用 `replace_text`、`set_notes`、`insert_image`；将 `base_manifest.json` 的 `template_hashes` 填入 `expected_template_hashes`。只改指定页，母版、版式、主题和页数必须保持。

若没有起始 deck：

```bash
python3 scripts/ppt_workbench.py build /app/work/deck_spec.json --out /app/work/deck_base.pptx
python3 scripts/ppt_workbench.py edit /app/work/deck_base.pptx /app/work/edits.json --out /app/output/deck.pptx
```

有 `starting_deck` 时 `build` 会拒绝执行，防止以新文件替代真实模板。

### 第 5 步：渲染、复核和版本记录

```bash
python3 scripts/ppt_workbench.py validate /app/work/deck_spec.json --out /app/work/deck_validate.json
python3 scripts/ppt_workbench.py inspect /app/output/deck.pptx --out /app/output/manifest.json
python3 scripts/ppt_workbench.py render /app/output/deck.pptx --out-prefix /app/output/deck
python3 scripts/ppt_workbench.py diff /app/work/deck_base.pptx /app/output/deck.pptx --out /app/output/diff.json
```

逐页检查：页序是否服务于听众目标、时间是否可讲、数字/单位/图注/引用是否与原文一致、备注是否独立、字体和配色是否合规、图片是否裁切、是否超出页数。每轮保存计划、deck、manifest、diff 和预览；回退到已保存版本，不凭记忆反向修改。

### 第 6 步：写结构化结果

`result.json` 字段名以 `output_contract` 为准，至少包含：

```json
{
  "case_id": "<来自 case.json>",
  "<output_contract 每个字段>": "...",
  "status": "success | partial | failed | unjudgeable",
  "sources": ["第4页 Fig 3B ← paper p8；计划时间 2.11 min"],
  "uncertainty": ["结果仅基于单一实验，结论标为 preliminary"],
  "changes": ["为答辩听众保留方法对照页；将两个次要结果移至备询；净讲述 8 min，问答 2 min"]
}
```

## 5. 异常处理

| 情况 | 处置 |
|-|-|
| 总时长不大于问答时间 | `allocation/time_budget` 失败，要求调整约束，不生成虚假可用计划 |
| 必需页超过页数上限 | 失败并指出冲突，不将必需页静默降级 |
| 时间不足或页数过多 | 低优先级页进入备询；记录取舍理由和剩余风险 |
| 听众/目标不明 | 标 `unjudgeable` 或 `partial`，不臆测听众背景 |
| 缺图、图分辨率不足、位图无法取数 | 用渲染/OCR尽量读取；不能确认就标 `uncertainty`，不编造数字 |
| 结论强度超过证据 | `strength_alignment` 标出，降级措辞或补充真实证据 |
| 模板槽位不足、公式/符号丢失、字体缺失 | 保留源文件，调整或回退工具，并在 `changes/uncertainty` 说明 |
| 导出失败或超时 | 保留可编辑稿和已完成计划，`partial/failed` 写明定位；无实际 PDF 不得报成功 |

## 6. 最小调用示例（示意）

> 以下为接口示意，不是正式案例、白板或成绩。

```bash
python3 scripts/presentation_planner.py scaffold --out planner.schema.json
python3 scripts/presentation_planner.py allocate plan.json --out timed_plan.json
python3 scripts/presentation_planner.py validate timed_plan.json --out plan_validate.json
python3 scripts/presentation_planner.py map timed_plan.json --out mapping.json
python3 scripts/presentation_planner.py qa timed_plan.json --out qa.json
python3 scripts/presentation_planner.py to-deck timed_plan.json --out deck_spec.json
python3 scripts/ppt_workbench.py build deck_spec.json --out deck_base.pptx
python3 scripts/ppt_workbench.py edit deck_base.pptx edits.json --out deck.pptx
python3 scripts/ppt_workbench.py render deck.pptx --out-prefix deck
```

示意计划片段：

```json
{
  "goal": "Help reviewers assess the evidence for the claimed effect",
  "audience": {"type": "defense", "prior_knowledge": "field-level", "concerns": ["replication"]},
  "duration_min": 10, "qa_min": 2, "max_slides": 6,
  "slides": [{
    "id": "s4", "section": "result", "claim": "Treatment lowers the readout",
    "key_points": ["Magnitude is reported in Fig 3B"], "priority": "required", "minutes": 1.4,
    "audience_reason": "Primary evidence for the decision",
    "claim_strength": "preliminary", "evidence_strength": "direct",
    "evidence": [{"type": "figure", "ref": "Fig 3B", "source": "paper p8"}],
    "speaker_notes": "Give the magnitude only from the source table.",
    "qa": [{"question": "Is replication available?", "answer_points": ["Not yet shown"], "source": "paper p10"}]
  }]
}
```

示意分配结果：`talk_minutes=8.0`，入选页不超过 6 页，超出页进入 `reserve_slides`；最终由 PPTX 工作台生成可编辑文件和真实预览。

## 7. 已知限制

- 规划器只处理结构和时间，不判断论文科学结论是否真实；模型必须保留来源与不确定性。
- 时间归一化是计划约束，不是实际演讲计时；过短页的 `timing_warnings` 需要人工或模型重新取舍。
- `strength_alignment` 是结构性规则，不能替代对实验设计、统计显著性和因果证据的深入审查。
- PPTX 局部编辑固定页数，不增删页、不改母版；复杂嵌入对象需要专用 Office 工具。
- 新建模式是最简 16:9 骨架；真实模板存在时必须使用 `inspect → edit`。模板哈希不变不等于科学内容或版面质量已合格。