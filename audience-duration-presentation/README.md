# 按听众与时长组织学术汇报

将已有论文/研究材料组织成可讲、可查、可编辑、可实际渲染的学术演示。核心是 `目标/听众 → 页数与时间约束 → 候选页取舍 → 页级证据和不确定性 → 备注/QA → PPTX → PDF/PNG → 逐页审图 → result.json`，而不是按论文目录搬段落。

## 文件

| 文件 | 作用 |
|-|-|
| `SKILL.md` | 完整运行时说明、输入输出、执行门禁、异常处理和最小示例 |
| `scripts/presentation_planner.py` | `presentation-planner/2.0`：`scaffold/allocate/validate/map/qa/to-deck/case` |
| `scripts/ppt_workbench.py` | `ppt-workbench/3.0`：PPTX 新建/检查/编辑/diff、真实渲染、布局检查、review scaffold 和完整结果 |
| `tests/test_planner.py` | 合成约束、证据、时间、QA、contract 和端到端测试 |
| `tests/test_workbench.py` | 合成 OOXML、模板保留、结构编辑、真实生成/编辑渲染和失败处理测试 |
| `SUBMISSION.md` | 提交清单、验证方式、维护说明和边界 |
| `GITHUB_URL.txt` | 已有公开作品地址；本地修订不执行上传 |

## 实现要点

### 1. 可检验的听众/时间/页数约束

- 目标、听众类型、先验知识和关注点都是硬校验项。
- `duration_min - qa_min - buffer_min = talk_minutes`；问答和缓冲不会被分给正文页。
- `slide_count`/`exact_slides` 是精确页数，`min_slides`/`max_slides` 是边界；嵌套或别名冲突会报错。
- `required → high → optional` 依次选择，同优先级溢出时用 0–3 的 `audience_relevance` 取舍；最终页序仍按候选叙事顺序。
- 未入选页保留为 `reserve_slides`，含来源、备注和取舍原因，不静默删除。
- 时间采用 0.01 分钟精度、带正数下限的最大余数法；逐页有时长、秒数、起止时间，合计精确等于净讲述时间。

### 2. 页级证据、强度和不确定性

每页具有一个主主张、显式 `claims[].evidence_ids`、证据 `id/type/ref/source/locator/verification`、听众理由、强度标签、独立备注和必需的 `uncertainty` 列表。空列表表示没有额外披露项，缺失该键则不能通过。

`verified` 只能由实际对照来源后填写。未核实内容会进入错误/不确定性，流程可保留可编辑 `partial` 稿，但不能成功收尾。重绘必须绑定 `data_source` 和 `data_mapping`；示意图必须有明确图注，不能冒充实测结果。

### 3. 备注、问答和备查边界

`to-deck` 将计划时间、证据定位、不确定性、过渡和 QA 提示写入真实演讲备注。备注会检查缺失、过短和与页面高度重复；`note_load` 只作负载提示，不冒充实测语速。

`qa.json` 可引用入选页或 reserve 页。reserve 会标为 `reserve_only_not_in_fixed_deck`，避免把尚未加入 PPTX 的备询内容说成现成页面。

### 4. 真实生成、保模板编辑和可复现版本

- 无起始 deck：标准库直接写 OOXML，生成真实文本框、图片、备注和最简 16:9 网格。
- 有起始 deck：编辑实际 PPTX，支持文本、备注、图片、复制、删除和移动；使用源文件 SHA-256、模板哈希和最终页数锁。
- 已有母版/版式/主题部件保持字节不变；新增备注基础设施会单独记录。
- 相同规格/编辑使用固定 ZIP 元数据，便于复核哈希和再次运行审图门。
- `inspect`、`diff`、`layout` 和 `render` 分别保留结构、修改、几何/文字和实际导出记录。

## 依赖

- Python 3.9+，脚本仅使用标准库。
- 真实导出：LibreOffice (`soffice`)、Poppler (`pdfinfo`、`pdftoppm`)；可选 `pdftotext`、`pdffonts` 提供额外记录。
- 源 PDF/OCR/图片处理使用运行环境实际提供的工具；插入图片必须是真实 PNG/JPEG。

## 快速调用

先依据真实材料填写计划：

```bash
python3 scripts/presentation_planner.py scaffold --out work/planner.schema.json
```

首轮完整执行：

```bash
python3 scripts/presentation_planner.py case \
  --case /input/case.json --task /input/task.md --plan work/plan.json \
  --out /app/output --work /app/work
```

有起始 deck 或自定义 contract 值时添加：

```text
--base /input/starting.pptx --edits work/edits.json --values work/output_values.json
```

首轮未审图时为 `partial`，并生成 `/app/output/review_scaffold.json`。实际打开每一页 PNG，保留哈希、填写观察和检查后重跑：

```bash
python3 scripts/presentation_planner.py case \
  --case /input/case.json --task /input/task.md --plan work/plan.json \
  --out /app/output --work /app/work --review work/review.json
```

也可分步运行：

```bash
python3 scripts/presentation_planner.py allocate work/plan.json --out output/timed_plan.json
python3 scripts/presentation_planner.py validate output/timed_plan.json --out output/plan_validation.json
python3 scripts/presentation_planner.py map output/timed_plan.json --out output/plan_mapping.json
python3 scripts/presentation_planner.py qa output/timed_plan.json --out output/qa.json
python3 scripts/presentation_planner.py to-deck output/timed_plan.json --out work/deck_spec.json
python3 scripts/ppt_workbench.py case --case /input/case.json --task /input/task.md \
  --spec work/deck_spec.json --out /app/output --work /app/work
```

完整字段、编辑操作和审图 JSON 见 `SKILL.md`。

## 输出与完成定义

`/app/output/result.json` 包含实际 `case_id`、原始 `output_contract` 以及 contract 的全部顶层结果字段，并记录状态、来源哈希、不确定性、修改、错误和产物路径。JSON Schema 形式的 contract 会处理全部 `properties`。

成功必须同时满足：计划与 deck 校验、证据核实、页数/时间、真实 PDF/PNG、页数一致、布局检查、逐页哈希绑定审图、完整 contract，且无未解决错误。缺审图或缺 contract 值不会仅因 PPTX 存在就报成功。

## 测试

在本目录运行：

```bash
python3 -m py_compile scripts/presentation_planner.py scripts/ppt_workbench.py
python3 -m unittest discover -s tests -v
```

覆盖：

- 精确/最小/最大页数冲突、别名冲突、必需页溢出、重复/畸形页、非法数值；
- 净时间不足、极小预算、舍入总和、正数下限和连续时间线；
- 证据定位/核实、claim ID、备注重复、逐页不确定性、重绘绑定、QA 和 reserve；
- 真实 PNG 尺寸/长宽比、PPTX 可打开性、备注和图片、可复现 SHA-256；
- 起始 deck 文本/备注编辑、复制/删除/移动、模板哈希和乐观锁；
- 新建及起始 deck 编辑后的真实 PDF/逐页 PNG；
- 未审图、错误版本哈希、陈旧预览、缺输入和 contract 字段的诚实状态。

测试只使用合成材料和临时目录；没有渲染工具时相关测试明确跳过。它们验证软件行为，不构成科学结论、正式案例结果或对照结论。

## 已知限制

- 科学判断、证据核实和实际审图不能由结构脚本代替。
- 最简新建网格不替代组织方模板；复杂 SmartArt、动画、嵌入对象或公式可能需专用 Office 工具。
- 几何启发式、PDF 文本和字体记录不能保证无视觉问题，因此仍需逐页 PNG 审阅。
- reserve 默认不在固定页数 PPTX 中；如需实际备询页，必须在明确约束下加入并重跑所有门禁。
