# weekly-skill：论文转学术 PPT

把真实论文/研究材料转成**有贡献主线、适合指定听众与时长、逐页可回溯、可编辑且实际渲染复核**的学术演示稿。核心链路不是“段落切块”，而是：

`论文事实底稿 → 贡献/受众主线 → claim/evidence/visual/notes → 新建或保模板编辑 → PDF/PNG → 内容与逐页看图 → 完整 result.json`

## 文件

| 文件 | 作用 |
|-|-|
| `SKILL.md` | Agent 执行规范：输入、科学阅读、叙事、证据、模板、两轮 review、状态与异常 |
| `scripts/ppt_workbench.py` | 标准库 workbench 3.1-paper：`case/scaffold/build/inspect/edit/diff/render/layout/validate/map` |
| `tests/test_workbench.py` | 运行时生成合成文本和 PNG 的 unittest；无正式案例、预制答案或二进制 fixture |
| `SUBMISSION.md` | 好任务、好作品、实际合成验证及边界 |
| `GITHUB_URL.txt` | 原有公开链接配置；本次本地修订未执行上传 |

## 从旧版到当前实现的实质变化

当前代码复用了已实际测试的 workbench 3.0，而不是继续修补 21KB 旧脚本，并针对“论文转学术 PPT”增加了：

1. **主线和受众合同**：deck 级 `research_question/contribution/takeaway/audience_need/key_result_slides`，检查核心页覆盖与 question→method→result→conclusion 顺序。
2. **时间预算**：每页 `duration_sec`，检查听众字段、固定/最高页数以及 `(duration_min-reserve_min)` 可用时间。
3. **更严格的 claim 绑定**：显式 claims 必须覆盖全部非空标题/要点；含数字页面必须显式绑定；证据 ID 不可重复，source 必须可读，严格模式要求 locator/supports。
4. **定量保真**：定量 claim 必须有 verbatim quote；比对数值和常见单位。真实派生值须说明公式/输入，不能只改 verification 标签。
5. **视觉证据和归属**：visual 连接同页 `evidence_ids`，区分 `paper/external/author`；external/author credit 必须出现在 caption，schematic 必须明确标示意，redraw 必须记录数据映射。
6. **成品/spec 一致性**：除页数、标题和备注外，还检查每条 bullet 和每个 spec 图片的 SHA-256 是否落在对应最终 PPTX 页面。
7. **双层 hash-bound review**：每页 PNG 五项视觉检查，加 deck 级主线、受众/时间、证据、数字单位、备注五项内容检查；绑定当前 PPTX、mapping 和每张 PNG 的 hash。
8. **可复跑与失败安全**：PPTX ZIP 条目使用固定元数据，相同输入可保持 hash；原子发布 deck；缺工具或转换失败会清理同前缀旧预览，失败重跑不会遗留旧 deck/mapping 冒充本次结果。
9. **模板局部编辑改进**：多行 `set_text` 生成真实段落并保留槽位样式；插图默认 contain 保持原始纵横比，只有显式 `allow_distortion:true` 才允许拉伸。
10. **合同收尾**：自动输出 `deck_spec.json`、mapping、manifest/diff、render/layout/run 等；手写 values 不能覆盖真实生成路径，缺字段和占位文本保持 partial。

## 依赖

- Python 3 标准库可完成新建、读取、局部编辑、校验和结构化结果；本次实际测试使用 Python 3.12.4。
- 真实预览要求 `soffice`、`pdfinfo`、`pdftoppm`；可选 `pdftotext`/`pdffonts` 增加文本与字体记录。
- 本次实际渲染环境为 LibreOffice 24.2.7.2、Poppler 24.02.0。缺少渲染工具时测试会明确 skip，case 不会因此报 success。
- 论文 PDF 正文/OCR/裁剪由运行时实际工具完成；脚本不会假装自动理解 PDF 科学内容。

## 快速调用

Harbor 安装后：

```bash
WB=/skills/weekly-skill/scripts/ppt_workbench.py
python3 "$WB" scaffold --out /app/work/deck.schema.json
```

按 `SKILL.md` 读实际论文和任务，生成 `/app/work/deck_spec.json`。无起始 deck 时：

```bash
python3 "$WB" case \
  --case /input/case.json --task /input/task.md \
  --spec /app/work/deck_spec.json \
  --values /app/work/output_values.json \
  --work /app/work --out /app/output
```

有 starting deck/模板时，不得绕开原包：

```bash
python3 "$WB" inspect /input/starting.pptx --out /app/work/base_manifest.json
python3 "$WB" case \
  --case /input/case.json --task /input/task.md \
  --spec /app/work/deck_spec.json --base /input/starting.pptx \
  --edits /app/work/edits.json --values /app/work/output_values.json \
  --work /app/work --out /app/output
```

首次运行读取实际 `deck-1.png … deck-N.png` 和 `review.template.json`。修复问题后，依据真实论文/任务复核内容并逐页看图，把最新 template 复制到 `/app/work/review.json`，仅在真实检查后填写通过项。最后对同一命令追加：

```bash
--review /app/work/review.json
```

相同 spec/base/操作的 PPTX hash 稳定；内容变化后必须重新检查并采用最新 template。不要直接把所有布尔值批量改为 true。

## 核心数据结构

deck 级主线：

```json
{"narrative":{"research_question":"论文实际问题","contribution":"论文实际贡献",
 "takeaway":"被结果支持的听众收获","audience_need":"受众需求",
 "key_result_slides":["s4"]}}
```

证据与定量 claim（字段示意，不是论文答案）：

```json
{"claims":[{"text":"Synthetic endpoint: 2.5 mg","kind":"quantitative",
            "evidence_ids":["s4e1"],"derivation":null}],
 "evidence":[{"id":"s4e1","type":"section","ref":"Synthetic section 4",
              "source":"/input/paper.pdf","locator":"PDF page 8, paragraph 2",
              "quote":"<包含该数值与单位的实际原文>","verification":"verified",
              "supports":"该 claim 的支持关系"}]}
```

每个 visual 还需 `kind/ref/evidence_ids/attribution/source/locator/image/caption`；external/author 加可见 `credit`，redraw 加 `data_source/data_mapping`。编辑支持 `set_text/replace_text/set_notes/insert_image/duplicate_slide/delete_slide/move_slide`，坐标单位英寸，结构操作按列表顺序改变后续页码。

## 输出与状态

运行输出至少包括：

- `deck.pptx`、`deck.pdf`、`deck-N.png`；
- `deck_spec.json`、`mapping.json`、`manifest.json`、`diff.json`；
- `validation.json`、`layout.json`、`render.json`、`review.template.json`、`run_report.json`；
- 编辑模式的 `base_manifest.json`，提供 review 后的 `review.json`；
- 含原合同全部字段、实际 sources/uncertainty/changes/artifacts 的 `result.json`。

`success` 要求无 errors、所有合同字段已填、严格验证/渲染/layout 通过，以及当前 hash 的内容和逐页视觉 review 均通过。其他已有 deck 的情形为 `partial`；无可交付 deck 为 `failed`。科学限制可以保留在 uncertainty 中，但缺证据、未复核或技术失败不能写成成功。

## 本地合成验证（不是平台成绩）

在 Skill 根目录运行：

```bash
python3 tests/test_workbench.py
```

当前共 13 项测试，覆盖主线/顺序/受众/时间、数字与单位、claim 覆盖、视觉归属、来源缺失、确定性 PPTX hash、图片比例、多行模板编辑、结构操作、乐观锁、review hash、partial/failed 合同壳和 stale 清理；工具可用时实际生成新建及模板编辑两条六页 PPTX→PDF→PNG 流水线。

本次环境中 13 项均实际执行通过、无 skip。另对持久合成六页 deck 逐张打开 PNG、对照合成 source/task/mapping 后提交当前 hash 的 review，重跑得到 `success`、`errors=[]`、`missing_output_fields=[]`，PPTX hash 在重跑前后不变。这些只证明合成输入上的工具行为与可复核性，不是组织方案例结果、基础 Agent 对照、效率提升或分数预测。

## 已知边界与自查

- 自动校验能发现结构缺失、路径/hash 漂移及部分数字/单位不一致，不能证明语义、因果或科研解释正确。
- 数值/单位检查是保守辅助；派生值、特殊单位和图内文字仍需实际内容 review。
- 普通文本 shape 和 PNG/JPEG 可安全处理；SmartArt、嵌入图表、复杂组合和动画不静默重建。
- 内置新建网格简洁，不冒充指定模板；有模板时必须编辑原包。
- LibreOffice 实际预览不能替代指定 PowerPoint 版本的跨机测试；无法测试须记录。

交付前逐项问：主线是否来自论文？关键证据是否优先？听众/时长/页数是否满足？每页 claim 是否有精确 locator？定量 quote 是否匹配？视觉是否标归属？备注是否独立？模板 hash 是否不变？PDF/PNG 是否本次生成且页数一致？是否真正逐页看图？result 是否含全部合同字段？不得编造案例答案、日志、比较或成绩。
