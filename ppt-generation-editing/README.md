# weekly-skill：学术 PPT 生成与编辑

本作品针对 challenge `ppt-6ad93034`，将论文主线、页级证据、图表插入、演讲备注、模板约束和版本迭代组织为一个可执行 Skill。与只做整稿生成的方案不同，它把**既有 PPTX 的保模板局部编辑**作为一等操作，并让每次修改都能由 manifest、diff 和渲染预览复核。

## 文件

| 文件 | 作用 |
|-|-|
| `SKILL.md` | 运行时输入输出、完整工作流、异常处理、最小示例和边界 |
| `scripts/ppt_workbench.py` | `scaffold/build/inspect/edit/diff/render/validate/map` |
| `SUBMISSION.md` | 按题面要求说明好任务、好作品、好效果 |
| `GITHUB_URL.txt` | 公开作品链接 |

## 方法

1. **主线与页结构**：每页一个主张，覆盖问题、方法、结果、结论，必要时加入局限；短要点替代段落搬运。
2. **证据映射**：每页记录图/表/章节/页码/数据的 `type/ref/source`，数字、单位、图注不改写。
3. **视觉绑定**：`original` 引用真实原图，`redraw` 必须绑定数据列/行，`schematic` 与实验数据明确分离。
4. **保模板编辑**：`inspect` 记录页序、形状、备注、图片和模板哈希；`edit` 只做局部文本、备注、图片操作，并验证母版/版式/主题不变。
5. **版本可复核**：`diff` 比较文本、备注和图片来源目标；每版保存 spec、PPTX、manifest、预览和变更原因。
6. **真实预览**：LibreOffice 转 PDF、pdftoppm 出 PNG，逐页检查裁切、溢出、字体和引用。

## 依赖

- 建/改 PPTX：Python 标准库，无第三方 Python 包。
- 预览：LibreOffice (`soffice`) 与 `pdftoppm`。
- 读取论文/原图：运行时的 `pdf-text-tool`、`ocr-tool`、`pdf-render-tool`；缺失时按异常规则报告。

## 调用示例（示意）

```bash
python3 scripts/ppt_workbench.py scaffold --out deck.schema.json
python3 scripts/ppt_workbench.py inspect starting.pptx --out base_manifest.json
python3 scripts/ppt_workbench.py edit starting.pptx edits.json --out deck.pptx
python3 scripts/ppt_workbench.py validate deck_spec.json --out validate.json
python3 scripts/ppt_workbench.py map deck_spec.json --out mapping.json
python3 scripts/ppt_workbench.py inspect deck.pptx --out manifest.json
python3 scripts/ppt_workbench.py render deck.pptx --out-prefix deck
python3 scripts/ppt_workbench.py diff starting.pptx deck.pptx --out diff.json
```

`edits.json` 的操作类型为 `replace_text`、`set_notes`、`insert_image`。完整字段见 `SKILL.md`。

## 已做的本地冒烟测试（非平台成绩）

- 合成五页 spec：`validate` 的主线、证据、备注、视觉绑定检查通过。
- 新建 PPTX 后局部改标题、设备注、插入两张真实 PNG：输出可由 LibreOffice 打开并渲染，页数保持 5，模板哈希保持不变。
- `inspect/diff` 能同时报告文本、备注和图片来源变化。
- 对无备注的起始包新增备注后可渲染；对 LibreOffice 往返转换的包局部编辑后可渲染。
- 非 PPTX 输入会被渲染前置检查拒绝，不将文本转换结果冒充演示稿预览。

这些测试只验证工具行为，不是组织方固定案例结果，也不代表对照增益或最终分数。

## 限制与自查

- 普通文本形状可精确替换；表格、SmartArt、嵌入图表等复杂对象需专用 Office 工具。
- 局部编辑不增删页、不改母版；超出此范围须明确 `partial` 或使用可核验的 Office 自动化流程。
- 新建模式为最简 16:9 骨架，不冒充给定模板。
- 模板哈希不变只证明文件结构未被破坏，不能替代科学内容与渲染质量检查。

交付前检查：`result.json` 是否含 `case_id` 和全部 `output_contract` 字段；是否有可编辑 PPTX、PDF/PNG、mapping、manifest、diff；每页是否有证据与独立备注；原图/重绘/示意图是否区分；是否未编造数字、案例答案、测试成绩或日志。