# weekly-skill：按听众与时长组织学术汇报

本作品针对 challenge `challenge-20870c35`，把「报告目标—听众—时长—页级取舍—问答—可编辑交付」串成可复跑流程。它不是把论文段落机械压缩，而是先形成带证据和时间约束的汇报计划，再生成或保模板编辑 PPTX。

## 文件

| 文件 | 作用 |
|-|-|
| `SKILL.md` | 运行时契约、六步流程、异常处理、最小示例和边界 |
| `scripts/presentation_planner.py` | `scaffold/allocate/validate/to-deck/map/qa`：听众与时间规划 |
| `scripts/ppt_workbench.py` | `build/inspect/edit/diff/render/validate/map`：可编辑 PPTX 与渲染 |
| `GITHUB_URL.txt` | 公开作品链接 |

## 方法概述

1. **目标与听众**：记录汇报要达成的结果、听众先验知识、关注点和质疑；每页有 `audience_reason`，说明该页为何服务于此听众。
2. **页级取舍**：`required → high → optional` 选择主线页；超过页数上限的内容进入 `reserve_slides`，保留原因和证据，不静默丢失。
3. **时间预算**：以 $T_{talk}=T_{duration}-T_{QA}$ 为净讲述时间，将每页请求时间归一化为 `planned_minutes`，并检查总时长和过短页。
4. **证据与强度**：每页有图/表/章节/页码/数据来源，标注 `claim_strength` 和 `evidence_strength`，对明显不匹配作结构检查。
5. **问答准备**：至少两条有来源的问答，包含回答要点和备询页；备询页不占净讲述时间。
6. **可编辑交付**：规划器通过 `to-deck` 适配 PPTX 工作台；有起始 deck 时 `inspect → edit`，保留母版/版式/主题，无起始 deck 时才 `build`，再插入真实图片、写备注、渲染和 diff。

## 依赖

- 两个脚本均只依赖 Python 标准库。
- LibreOffice (`soffice`) 与 `pdftoppm` 用于 PDF/PNG 预览。
- 运行时 PDF/OCR/图像工具用于读取真实材料；不能用占位图替代原图或数据图。

## 调用方式

```bash
python3 scripts/presentation_planner.py scaffold --out planner.schema.json
python3 scripts/presentation_planner.py allocate plan.json --out timed_plan.json
python3 scripts/presentation_planner.py validate timed_plan.json --out plan_validate.json
python3 scripts/presentation_planner.py map timed_plan.json --out mapping.json
python3 scripts/presentation_planner.py qa timed_plan.json --out qa.json
python3 scripts/presentation_planner.py to-deck timed_plan.json --out deck_spec.json
python3 scripts/ppt_workbench.py build deck_spec.json --out deck_base.pptx
python3 scripts/ppt_workbench.py edit deck_base.pptx edits.json --out deck.pptx
python3 scripts/ppt_workbench.py inspect deck.pptx --out manifest.json
python3 scripts/ppt_workbench.py render deck.pptx --out-prefix deck
python3 scripts/ppt_workbench.py diff deck_base.pptx deck.pptx --out diff.json
```

有起始 deck 时，将 `build` 替换为 `inspect /input/starting.pptx`，再对原文件执行 `edit`；完整操作字段见 `SKILL.md`。

## 最小示例（示意）

```json
{
  "goal": "Help reviewers judge the claimed effect",
  "audience": {"type": "defense", "prior_knowledge": "field-level", "concerns": ["replication"]},
  "duration_min": 10, "qa_min": 2, "max_slides": 6,
  "slides": [{
    "id": "s4", "section": "result", "claim": "Treatment lowers the readout",
    "priority": "required", "minutes": 1.4,
    "audience_reason": "Primary evidence for the decision",
    "claim_strength": "preliminary", "evidence_strength": "direct",
    "evidence": [{"type": "figure", "ref": "Fig 3B", "source": "paper p8"}],
    "speaker_notes": "Give the magnitude only from the source table.",
    "qa": [{"question": "Is replication available?", "answer_points": ["Not yet shown"], "source": "paper p10"}]
  }]
}
```

该片段仅为接口示意，不是正式案例或答案。

## 本地冒烟测试（非平台成绩）

- 合成答辩计划：总时长 10 min、问答 2 min，分配净讲述 8.0 min；6 页入选、2 页进入备询，规划校验通过。
- 计划转成 deck 后插入真实 PNG 并渲染：6 页 PPTX 可打开，结果页图片和计划时间备注存在，PDF/PNG 均实际生成。
- 必需页超过页数、问答时间占满总时长、论断强度不匹配等输入均能被校验识别。
- PPTX 工作台的保模板编辑、无备注补写、图片 diff 和无效输入拒绝已在前一版本测试中复核。

这些测试只验证脚本行为，不是组织方固定案例、白板或最终分数。

## 限制与自查

- 规划器不代替论文科学审查；结论强度、图表含义和问答口径仍需模型依据原文判断。
- 时间分配是计划约束，不是实测演讲速度；`timing_warnings` 需人工复核。
- 局部 PPTX 编辑固定页数、不改母版；复杂嵌入对象需专用 Office 工具。
- 有起始模板时不能用以新建文件替代；模板哈希不变不代表内容和版式已经合格。

交付前检查：`result.json` 是否含 `case_id` 与全部 `output_contract` 字段；是否有 timed plan、可编辑 PPTX、PDF/PNG、mapping、qa、manifest、diff；是否保留备询页和取舍原因；是否未编造论文内容、数字、案例答案、测试成绩或日志。