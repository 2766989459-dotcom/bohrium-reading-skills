# 论文转学术 PPT Skill — 提交说明

## 好任务

论文是连续叙述，学术 PPT 是页级离散表达：一页一主张，主张要挂靠论文里的图、表或结论，还要在给定模板里排得下、讲得通、打开就能放映。现有 Agent 最常见的失败不是"生成不出幻灯片"，而是产出了"像 PPT 却进不了真实科研流程"的产物——按段落顺序贴正文导致主线丢失、图表编号与正文引用错位、示意图被当实验数据、长句溢出页面、备注只是重复页面文字、换机打开字体崩坏。

本 Skill 解决的是这段转换的结构重写：从论文抽出"问题→方法→结果→结论→局限"主线，做成页级主张 + 页级证据映射 + 独立演讲备注，并交付**可编辑、可渲染、可复跑**的 PPTX。判断做对与否的三件事：主线是否与论文贡献一致；每页能否回溯到论文图/表/章节/数据；成品能否在指定模板与软件版本中正常打开、播放、编辑。

## 好作品

**怎么用**：Agent 按 `SKILL.md` 五步流程执行——读论文 → 抽主线定页结构 → 生成 PPTX → 渲染预览 → 校验/映射 → 写 `result.json`。

**确定性核心 `scripts/ppt_workbench.py`**（五命令）：

- `scaffold`：deck 大纲 schema；
- `build deck_spec.json --out deck.pptx`：**仅用 Python 标准库**（zipfile+xml）写最小 PresentationML，产出含真实文本框与每页演讲备注（notesSlide）的可编辑 PPTX，零第三方依赖；
- `render deck.pptx --out-prefix deck`：LibreOffice headless 转 PDF，pdftoppm 出 PNG 预览；
- `validate deck_spec.json`：查 `narrative_coverage`（四主线页齐备）、`slide_count`、`evidence_mapping`（每页有图/表/章节来源）、`speaker_notes`；
- `map deck_spec.json`：产出每页→来源的页级证据映射。

**输入输出**：输入论文材料（PDF/文本）与约束（听众/时长/页数）；输出 `deck.pptx`（可编辑）+ `deck.pdf`/`deck-*.png`（渲染预览）+ `mapping.json`（证据映射）+ `result.json`（case_id/output_contract/status/sources/uncertainty/changes）。

**适用条件**：组会、答辩、基金、会议等把论文转成可讲汇报的场景；需要 LibreOffice 做渲染（建 PPTX 本身不依赖）。

## 好效果

与"不加载 Skill 的基础 Agent"对照，本 Skill 带来可核验的增益：

1. **主线与证据可回溯**：每页带 `evidence`（图/表/章节/页定位），`validate` 强制每页都有来源、四主线页齐备；基础 Agent 往往按段落贴正文、图表编号错位、无来源记录。
2. **可编辑 + 可复跑**：PPTX 是真实文本框（非截图/位图），演讲备注独立成页；`build` 是 spec 的纯函数，同输入同模板同版本复跑得到同一版式；渲染预览让溢出/乱码在交付前可见。
3. **零依赖建 deck**：只用标准库即可产出可打开可编辑的 PPTX，不依赖 pptx 库是否安装，降低运行失败率。
4. **失败可定位**：`validate` 输出结构化检查（缺主线页/缺证据/缺备注/超页数），渲染预览暴露版面问题，失败不整张重画。

（说明：正式案例、白板与对照结果由平台运行生成；本提交不附带预制答案或成绩。）
