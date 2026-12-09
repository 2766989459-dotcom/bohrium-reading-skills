# 学术 PPT 生成与编辑 Skill：提交说明

## 好任务

学术 PPT 的真实难点是把连续论文叙述重排成有主线的页级表达，同时不丢失证据、模板和版本边界。常见失败包括整段搬入页面、数字和单位凭印象改写、占位图或臆造曲线替代原图、备注重复页面、改一页破坏母版、导出后文字/图片裁切，以及多轮修改后无法确认交付版。

本题值得做成工具化 Skill，因为这些问题可以被拆开处理：模型做实际论文阅读和科学判断；确定性程序做 PPTX 编辑、来源结构、模板 hash、真实导出和结果合同。最终既要“能讲”，也要让第三方从页级证据、源文件、diff、实际预览和运行记录独立复核。

## 好作品

本作品由 `SKILL.md`、`scripts/ppt_workbench.py` 和合成回归测试组成，支持两种模式：

- **新建**：从论文/材料写 deck spec，生成独立标题、正文、视觉栏、图注、来源页脚和演讲备注；真实 PNG/JPEG 按原始宽高比插入。
- **保模板编辑**：在实际起始 PPTX 上按 shape 精确替换/填槽、写备注、插图，并显式复制、删除、移动页面；源文件 SHA-256 及 master/layout/theme hash 不一致就停止，不用新文件冒充模板。

两种模式统一使用一条 `case` 命令。流水线先写 partial `result.json`，再生成可编辑 deck、mapping、manifest、diff，调用 LibreOffice/pdfinfo/pdftoppm 产出真实 PDF/PNG，检查几何、文本容量、PDF 标题和 spec/成品一致性。Agent 逐页查看 PNG 后提供带当前图片 hash 的 review；最后原子写完整 `result.json`。

页级记录包括 claims 与 evidence_ids、实际 source/locator/quote/verification、视觉类别及图片 hash、重绘数据来源和映射、独立备注及 uncertainty。缺数据时不反推，原图/重绘/示意图不混淆。未核实来源、缺失材料、渲染失败、视觉问题和合同缺字段都会保留明确原因和 partial/failed 状态。

输出至少包括：

- `deck.pptx`、`deck.pdf`、`deck-N.png`；
- `mapping.json`、`manifest.json`、`base_manifest.json`（编辑模式）、`diff.json`；
- `validation.json`、`layout.json`、`render.json`、`review.json`（提供复核时）、`run_report.json`；
- 含原始 `output_contract` 全部字段、case_id、sources、uncertainty、changes、artifacts 和 missing_output_fields 的 `result.json`。

依赖、参数、操作顺序、review 格式、最小示例、已知限制及异常处置见 `SKILL.md`；快速使用见 `README.md`。提交包只有 UTF-8 文本资源，运行时才生成二进制交付物。

## 好效果

本次修订针对旧版的可执行缺口增加了实际能力，而非仅增加说明：

1. 从分散命令升级为可复跑 case pipeline，并保证异常时也留下合同完整的结构化结果。
2. 从“每页 type/ref/source”升级为 claim 级绑定、精确定位、核实状态、页级不确定性和图片 hash。
3. 从标题与要点挤在同一文本框升级为独立版式区域、真实图片直接插入及纵横比保护。
4. 从固定页数的局部编辑升级为显式结构编辑，同时保持模板部件 byte-identical。
5. 从可能缺 PNG/接受旧输出升级为本次真实 PDF/PNG、页数一致性、命令/字体/hash 记录及逐页 review 门禁。

实际本地合成测试中，六个 unittest 全部通过；其中真实渲染测试由 LibreOffice 生成六页 PDF 和六张 PNG，缺 review 时保持 partial，缺失案例特有字段会明确列出，模拟转换失败时同前缀旧 PDF/PNG 会被清除而不能复用。另一次持久合成运行逐页查看六张 PNG 后重跑，success 且 `missing_output_fields=[]`。结构编辑回归还实际执行 duplicate/delete/move/set_text/set_notes，导出六页 PDF/PNG，页数保持六页，模板 hash 不变，布局检查无错误。

这些证据只验证合成输入上的工具行为，不是组织方三个固定案例的结果，也不是与基础 Agent 的公平对照。未据此宣称质量/效率增益、创新分或最终成绩；正式比较由平台在相同输入和运行条件下生成。
