# weekly-skill：学术 PPT 模板与格式适配

本作品针对 challenge `ppt-710fbc72`，解决论文内容进入真实 PPT 模板后的母版继承、占位符映射、字体颜色、图表比例、整册一致性和导出复核问题。

## 文件

| 文件 | 作用 |
|-|-|
| `SKILL.md` | 运行时输入输出、模板适配流程、异常处理、最小示例与限制 |
| `scripts/template_workbench.py` | `profile/audit/fit-images`：模板剖析、格式审计和等比图片适配 |
| `scripts/ppt_workbench.py` | 文本/备注/图片局部编辑、manifest、diff 和 PDF/PNG 渲染 |
| `SUBMISSION.md` | 按题面要求说明好任务、好作品、好效果 |
| `GITHUB_URL.txt` | 公开作品链接 |

## 方法

1. **模板真实继承**：`profile` 读取母版、版式、占位符、主题字体和颜色；编辑前后比较模板哈希，并核对每页实际 layout 关系。
2. **内容与槽位映射**：模型将页主张、证据和图表放入模板指定占位符，保留页级来源和独立演讲备注。
3. **版式约束**：检查页面边界、文本溢出风险、字号下限、跨页标题/页脚/留白一致性；不靠不可读缩字硬塞。
4. **图表适配**：读取原图像素宽高，在容器内等比缩放并居中；原图、数据绑定重绘和示意图分别记录。
5. **批量复核**：输出 profile、audit、manifest、diff 和 PDF/PNG，逐页检查字体替换、图片裁切、图号与单位。

## 依赖

- 两个脚本均只依赖 Python 标准库；模板工具复用同目录 `ppt_workbench.py`。
- LibreOffice (`soffice`) 和 `pdftoppm` 用于真实预览。
- 运行时的 PDF/OCR/图像工具用于读取材料，`font-discovery` 用于字体核查。

## 调用示例（示意）

```bash
python3 scripts/template_workbench.py profile template.pptx --out template_profile.json
python3 scripts/ppt_workbench.py inspect starting.pptx --out base_manifest.json
python3 scripts/ppt_workbench.py edit starting.pptx edits.json --out deck.pptx
python3 scripts/template_workbench.py fit-images deck.pptx fit_rules.json --out deck_fitted.pptx
python3 scripts/template_workbench.py audit deck_fitted.pptx --template template.pptx --out template_audit.json
python3 scripts/ppt_workbench.py render deck_fitted.pptx --out-prefix deck
python3 scripts/ppt_workbench.py diff starting.pptx deck_fitted.pptx --out diff.json
```

有起始 deck 时必须走 `inspect → edit`；只有模板而没有起始 deck 时，应使用 Office 自动化基于实际版式创建，不能用普通新建骨架冒充模板套用。

## 本地冒烟测试（非平台成绩）

- 对合成模板生成 profile：识别 16:9 画布、母版、Blank 版式、Calibri 主题字体和主题色。
- 对编辑稿审计：模板继承、layout 链接和页面边界通过，并发现一张图片的源宽高比为 1.6、页面宽高比为 1.7333。
- `fit-images` 后该图片按原比例适配，复审四项硬检查通过，LibreOffice 成功生成 PDF/PNG。
- JPEG 图片尺寸读取与比例审计也已测试；无效 PPTX 由渲染前置检查拒绝。

这些测试只验证工具行为，不是组织方固定案例、白板或最终成绩。

## 限制与自查

- 普通文本、备注和 PNG/JPEG 图片可局部编辑；SmartArt、嵌入图表、复杂组合对象、增删页和母版改写需专用 Office 工具。
- 模板哈希一致不代表科学内容或渲染质量合格；字体/溢出/占位符问题仍需逐页预览。
- `fit-images` 不自动修复原图内部文字的可读性。
- 新建最简骨架不具备指定模板继承关系。

交付前检查：`result.json` 是否含 `case_id` 与全部 `output_contract` 字段；是否交付可编辑 PPTX、PDF/PNG、profile、audit、mapping、manifest、diff；是否真实套用模板、保留证据和备注、未拉伸图表；是否未编造论文内容、数字、案例答案、测试成绩或日志。