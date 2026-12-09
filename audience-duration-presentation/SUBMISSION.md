# 提交说明：按听众与时长组织学术汇报

## 交付范围

本目录只包含 Skill 文本资源、可复跑脚本和合成测试，不包含预写的科研案例答案、测评白板、二进制演示稿或渲染产物。实际运行时读取 `/input/case.json` 与 `/input/task.md`；真实论文、图片、起始 PPTX 和模板均以实际输入为准。

运行结果写入 `/app/output`，中间计划和编辑记录写入 `/app/work`。每次运行应交付可编辑 PPTX、真实 PDF/逐页 PNG、时间与听众计划、证据映射、QA、manifest/diff/layout/render 记录，以及含原始 `output_contract` 全部字段的 `result.json`。

## 组件

- `SKILL.md`：Agent 执行协议和完成门禁。
- `README.md`：独立调用、依赖、分步命令和限制。
- `scripts/presentation_planner.py`：约束规范化、候选页取舍、精确时间分配、证据/备注/不确定性/QA 校验、听众策略、deck 适配和统一 `case` 入口。
- `scripts/ppt_workbench.py`：可复用的 `ppt-workbench/3.0` OOXML 工作台；负责新建与源保留编辑、图片和备注、结构 diff、真实导出、布局检查、审图 scaffold 和结果发布。
- `tests/test_planner.py`、`tests/test_workbench.py`：仅含合成数据的回归与真实渲染测试。

规划器原有 `scaffold/allocate/validate/map/qa/to-deck` 接口保留；新增能力通过扩展字段和 `case` 编排接入，没有用另一套页面规划器替代它。工作台独立 `case --spec ...` 入口也保留，便于已有 deck 规格复用。

## 可复核的不变量

1. `talk = duration - QA - buffer`，净讲述时间必须为正。
2. 精确页数与 min/max、候选页数和 required 页数必须相容；冲突显式失败。
3. 页级选择可解释，reserve 不丢失且不冒用固定页数。
4. 每页时间均为正，按 0.01 分钟精确分配，起止时间连续且总和等于净讲述时间。
5. 每个显式 claim 都有本页有效 evidence ID；证据具有实际 source 和 locator。
6. 每页有独立备注和显式 uncertainty 列表；只有真实对照后才标 verified。
7. 起始 PPTX 用哈希锁编辑，已有 master/layout/theme 部件保持字节不变；新增 notes 部件单独披露。
8. PDF 页数必须等于 PPTX 页数，PNG 必须来自该次 PDF；失败转换会清除同前缀陈旧预览。
9. 审图记录绑定 PPTX SHA-256 和每页 PNG SHA-256；缺页、重复页、错误哈希、无观察或未通过均阻止成功。
10. `result.json` 包含原始 contract 的全部字段；缺有效值时列入 `missing_output_fields` 并阻止成功。

## 本地验证

在 `weekly-skill` 目录：

```bash
python3 -m py_compile scripts/presentation_planner.py scripts/ppt_workbench.py
python3 -m unittest discover -s tests -v
```

当前开发复核执行了 15 项测试，全部通过。测试覆盖约束冲突、极小时间预算、精度舍入、未核实证据、claim 绑定、备注、uncertainty、reserve QA、contract 完整性、可复现 PPTX 哈希、结构编辑、模板保留、陈旧预览清理，以及新建和编辑后的真实 PDF/PNG。无 LibreOffice/Poppler 时，真实渲染测试会标记跳过而不是伪造通过。

另进行一次六页合成材料的开发冒烟运行：首轮因未审图保持 `partial`；实际打开并记录六页 PNG 后，第二轮通过版本绑定审图门，`result.json` 为 `success`、`missing_output_fields=[]`。这些记录仅证明合成软件链路运行，不代表科研内容质量或任何正式测评结果。

## 维护与复用

- 两个脚本只依赖 Python 标准库；JSON 均为 UTF-8，路径和哈希均由运行时实际文件产生。
- 新页面字段应同时进入 planner scaffold、`to-deck`、workbench mapping/validation 和文档，避免只存在于中间计划。
- 新门禁必须提供失败详情，并区分：可保留 deck 的 `partial`、无 deck 的 `failed`、目标/听众不足的 `unjudgeable`。
- 修改 PPTX 内容、图片、模板或编辑操作后，必须重新 inspect/render/layout，并实际审阅新 PNG；不得复用旧 review。
- 新增测试只使用合成输入，不复制组织方材料或预制答案。

## 限制

- 脚本不会自动理解论文，也不能证明科学论断；模型必须阅读实际来源并记录不确定性。
- 新建模式是功能性的最简 16:9 网格，不是复杂视觉设计系统。
- 复杂 SmartArt、动画、嵌入对象、特殊公式或字体仍可能需要专用 Office 工具；当前布局启发式不能替代逐页视觉检查。
- 真实 PDF/PNG 依赖本机 LibreOffice/Poppler。依赖缺失或导出失败时只保留诚实部分结果。
- reserve 默认只是可审计备查计划，不在固定页数 PPTX 中；需要实际备询页时必须显式修改页数计划并重新交付。
