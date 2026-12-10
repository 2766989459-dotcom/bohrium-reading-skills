# weekly-skill：论文转学术 PPT Skill

围绕「论文转学术 PPT」（ppt-c7b80f0d）开发的、可被 Agent 调用的 Skill。它把固定论文/研究材料走通「读材料 → 抽主线 → 定页结构与图表引用 → 生成可编辑 PPT + 讲稿/备注 → 渲染预览 → 校验」，产出**主线与论文贡献一致、每页可回溯、可打开可编辑可复跑**的学术汇报。

---

## 1. 文件与作用

| 文件 | 作用 |
|-|-|
| `SKILL.md` | Skill 本体：运行时 I/O、五步流程、deck schema、最小示例 |
| `scripts/ppt_workbench.py` | `scaffold`（schema）、`build`（标准库写 PPTX）、`render`（LibreOffice 预览）、`validate`、`map` |
| `SUBMISSION.md` | 提交说明（好任务/好作品/好效果） |
| `README.md` | 本说明：方法、依赖、限制、自查 |

---

## 2. 方法概述

1. **论文主线提取**——`section` ∈ title/outline/question/method/result/conclusion/limitation，一页一主张；`narrative_coverage` 强制四主线页齐备。
2. **页级证据映射**——每页 `evidence[]` 定位图/表/章节/公式/数据，`evidence_mapping` 强制每页有来源，编号/单位照抄原文。
3. **讲解备注分离**——`speaker_notes` 写过渡/强调/备查证据，不重复页面文字。
4. **零依赖建 deck**——`build` 仅用标准库写最小 OOXML（真实文本框 + notesSlide），产出可编辑 PPTX。
5. **渲染预览 + 复跑**——`render` 用 LibreOffice 转 PDF、pdftoppm 出 PNG；`build` 是 spec 纯函数，同输入复跑同版式。

---

## 3. 依赖

- 建 PPTX：Python 标准库（无第三方依赖）。
- 渲染：`soffice`（LibreOffice）+ `pdftoppm`（运行时 office-renderer 提供）。

---

## 4. 调用方式

```bash
python3 scripts/ppt_workbench.py scaffold --out deck.schema.json
python3 scripts/ppt_workbench.py build deck_spec.json --out deck.pptx
python3 scripts/ppt_workbench.py render deck.pptx --out-prefix deck
python3 scripts/ppt_workbench.py validate deck_spec.json --out validate.json
python3 scripts/ppt_workbench.py map deck_spec.json --out mapping.json
```

完整运行时流程见 `SKILL.md` 第 4 节。

---

## 5. 最小调用示例（示意）

> 以下为**示意输入输出，非正式案例结果**。

示意 `deck_spec.json`（节选）：

```json
{"slides": [{"id": "s3", "section": "result", "title": "Inhibition reduces tumor growth by 60%",
             "bullets": ["Proliferation down 60%", "p < 0.01"],
             "evidence": [{"type": "figure", "ref": "Fig 3B", "source": "paper p8"}],
             "speaker_notes": "Emphasize the 60% effect size and significance."}]}
```

示意 `build` 输出：`deck.pptx`（可编辑，含演讲备注）；`render` 输出：`deck.pdf` + `deck-*.png`。

示意 `validate.json`（节选）：

```json
{"pass": true,
 "checks": [{"name": "narrative_coverage", "pass": true},
            {"name": "slide_count", "pass": true},
            {"name": "evidence_mapping", "pass": true},
            {"name": "speaker_notes", "pass": true}]}
```

---

## 6. 限制与自查清单

**已知限制（诚实声明）**

- 主线抽取、页结构与图表引用由模型完成，脚本只做确定性构建、渲染与结构校验；
- 内置为最简 16:9 版式（标题+要点+证据行+备注），套用给定 master/layout 模板需模型按占位符改写版式；
- 最小 OOXML 不含动画与复杂母版样式；渲染预览依赖 LibreOffice 与运行时字体。

**提交前自查**

1. `result.json` 是否含 `case_id` 与 `output_contract` 全部字段；
2. 是否交付 `deck.pptx`（可编辑）+ `deck.pdf`/`deck-*.png`（渲染预览）+ `mapping.json`；
3. 四主线页是否齐备；每页是否有图/表/章节证据；数字单位是否照抄原文；
4. 演讲备注是否与页面文字分离、补充过渡与备查；
5. 未编造论文内容、数值、单位、测试成绩或运行日志。