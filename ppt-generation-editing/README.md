# weekly-skill：学术 PPT 生成与编辑

本作品将论文主线、唯一句式页主张、来源证据、真实图表、图片替代描述、独立演讲备注、模板约束、可访问性代理审计和真实渲染组织为一个可执行 Skill。核心是**既有 PPTX 的保模板局部编辑**：不是重新生成一个近似模板，而是在原包上修改并验证 master/layout/theme 哈希。

本版以 v2 的生成/编辑、证据、备注、diff 和模板保护为基线，选择加入渲染完整性与结果契约；未保留“缺机器复核记录就全部 partial”的严格门控。普通有效运行可以 `success`，可访问性/视觉复核限制仍明确记录。

## 文件

| 文件 | 作用 |
|-|-|
| `SKILL.md` | 输入输出、生成/编辑工作流、状态、审计、异常与示例 |
| `scripts/ppt_workbench.py` | `scaffold/build/inspect/edit/diff/validate/map/audit/render/case` |
| `tests/test_workbench.py` | 临时合成 PPTX/edit/render/accessibility 回归测试 |
| `REFERENCES.md` | 官方来源的精确代码应用及 search-text-only limitation |
| `SUBMISSION.md` | 任务、作品与可检查效果说明 |
| `GITHUB_URL.txt` | 原有公开作品链接，本次未修改 |

## 主要能力

1. **句式断言与来源**：内容页标题表达一个断言，标题唯一；每页有 `type/ref/source`，可用 `claims[].evidence_ids` 精确绑定。句式检查是提示，不冒充科学审读。
2. **视觉证据与 alt**：区分 `original/redraw/schematic/table`；重绘必须绑定数据。插入或修改实际 PNG/JPEG，并将有意义的视觉描述写入图片 `descr`。
3. **真实模板编辑**：`inspect` 解析页级 layout/master；`edit` 支持 `set_text/replace_text/set_notes/insert_image/set_alt_text/set_reading_order`，保持页数及母版/版式/主题不变，可用 `expected_sha256` 防止覆盖新版本。
4. **确定性可访问性代理**：检查实际 PPTX 标题、图片 alt、直接 shape-tree 阅读顺序代理和可解析纯色的 WCAG 对比度；明确不替代 Reading Order pane、屏幕阅读器或完整合规评估。
5. **版本可复核**：`diff` 比较文本、备注、图片来源目标和模板哈希；每版保留 spec、PPTX、manifest 和预览。
6. **真实预览**：隔离 LibreOffice profile 转 PDF，验证 PDF 与页数，再由 Poppler 生成每页 PNG；失败时清除同前缀 stale 预览。
7. **完整结果**：`case` 原子写 `result.json`，保留原始 `output_contract` 和每个声明字段；缺真实产物/合同值为 partial/failed，普通 warning 不再一律强制 partial。

## 快速调用

```bash
WB=scripts/ppt_workbench.py
python3 "$WB" scaffold --out deck.schema.json
python3 "$WB" inspect starting.pptx --out base_manifest.json
python3 "$WB" edit starting.pptx edits.json --out deck.pptx
python3 "$WB" validate deck_spec.json --out validation.json
python3 "$WB" map deck_spec.json --out mapping.json
python3 "$WB" audit deck.pptx --out accessibility.json
python3 "$WB" render deck.pptx --out-prefix deck --out render.json
python3 "$WB" diff starting.pptx deck.pptx --out diff.json
```

完整案例：

```bash
python3 "$WB" case --case case.json --task task.md --spec deck_spec.json \
  --base starting.pptx --edits edits.json --values output_values.json --out output
# 必须让全部可访问性代理项通过时追加：--strict-accessibility
```

新建模式省略 `--base`；spec 含 visuals 时必须向 `case` 提供 `--edits` 插入真实图片。完整字段与限制见 `SKILL.md`，来源依据见 `REFERENCES.md`。

## 依赖与测试

- PPTX：Python 3 标准库，无第三方 Python 包。
- 渲染：LibreOffice (`soffice`) 与 Poppler (`pdfinfo`, `pdftoppm`)。

```bash
python3 tests/test_workbench.py
```

合成测试覆盖：六页 PPTX 构建，断言/唯一标题/claim 绑定，原包文本/备注/图片编辑与 optimistic lock，layout/master/theme 保留，图片 alt 和阅读顺序，重复标题/缺 alt/低对比度检测，失败时完整结果 shell，stale preview 防护，以及工具可用时六页真实 PDF/PNG 和正常 success。测试不包含正式案例、平台成绩或预置二进制 fixture。

## 限制与交付自查

- 普通文本形状和图片可安全局部编辑；表格、SmartArt、嵌入图表、复杂组合对象、增删页或改母版需专门 Office 工具。
- 新建模式是最简 16:9 骨架，不冒充给定模板。
- 阅读顺序审计是 OOXML 代理；对比度只覆盖可解析纯色。必须在 PowerPoint/Reading Order pane 和实际 PNG 中复核。
- 模板哈希不变证明相关包部件未被改写，不证明科学内容、视觉质量或可访问性完全合格。
- 交付前检查 `result.json` 的全部合同字段、可编辑 PPTX、真实 PDF/PNG、mapping/manifest/diff/audits、每页证据与独立备注，以及原图/重绘/示意图区分；不得编造数字、案例答案、成绩或日志。
