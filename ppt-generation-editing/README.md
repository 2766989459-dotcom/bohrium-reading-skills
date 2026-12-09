# weekly-skill：学术 PPT 生成与编辑

面向论文到学术演示稿、既有 PPTX 局部修改和模板约束导出。重点不是增加提示词，而是把科学内容判断与可确定复核的文件操作连起来：**claim → evidence locator → visual → notes → final PPTX → PDF/PNG → review → result.json**。

## 文件

| 文件 | 作用 |
|-|-|
| `SKILL.md` | Harbor 输入输出、科学阅读要求、一条命令流程、review/result 格式和失败处理 |
| `scripts/ppt_workbench.py` | 标准库 OOXML workbench：`case/build/inspect/edit/diff/render/layout/validate/map/scaffold` |
| `tests/test_workbench.py` | 运行时生成合成文本和 PNG 的回归测试，不含二进制 fixture 或正式案例 |
| `SUBMISSION.md` | 好任务、好作品和实际测试证据；不宣称平台增益 |
| `GITHUB_URL.txt` | 作品公开链接 |

## 本次实质修订

针对旧版只“文档承诺”而缺少可靠执行闭环的问题，新增了：

1. **一条命令案例流水线**：`case` 自动选择新建或源 deck 编辑，保存 mapping/manifest/diff，真实渲染、布局检查并原子更新 result；在耗时操作前即写 honest partial。
2. **完整合同生成**：保留原始 `output_contract`，逐字段填实际路径/来源/不确定性/变更；案例特有字段由 values JSON 提供，缺值进入 `missing_output_fields`，不会报 success。
3. **页级科学证据**：claim 的 `evidence_ids`、实际 `source + locator + verification + supports + quote`、页级 uncertainty、重绘 `data_source + data_mapping`、图片 hash 和独立备注都进入 mapping。
4. **真实可用的新建版式**：标题、正文、视觉栏、图注和来源页脚分离；直接插入真实 PNG/JPEG，读取像素尺寸并保持纵横比；每页最多两个视觉元素。
5. **模板结构编辑**：除精确文本、备注、图片操作外，支持显式 duplicate/delete/move 和 shape slot 填充；源文件 SHA-256 乐观锁及 master/layout/theme 前后 hash 防止误改模板。
6. **spec 与成品一致性**：检查最终 PPTX 的页数、标题、备注和图片数量，避免 spec/mapping 描述的是另一版。
7. **真实渲染门槛**：强制 LibreOffice + pdfinfo + pdftoppm，使用隔离 profile，清除同前缀旧预览，核对 PDF 页数、PNG 数量和文件头，记录命令、字体、文本页与 hashes。
8. **视觉复核门禁**：几何/文本估算和 PDF 标题存在性只是辅助；Agent 必须实际查看每页 PNG，提交带当前 PNG hash 的五项检查记录后才可能 success。

## 快速调用

安装到 Harbor 后：

```bash
WB=/skills/weekly-skill/scripts/ppt_workbench.py
python3 "$WB" scaffold --out /app/work/deck.schema.json
```

根据实际论文和模板写 `deck_spec.json`；不要保留尖括号占位符。新建模式：

```bash
python3 "$WB" case \
  --case /input/case.json --task /input/task.md \
  --spec /app/work/deck_spec.json \
  --values /app/work/output_values.json \
  --work /app/work --out /app/output
```

有起始 deck/模板时必须编辑原包：

```bash
python3 "$WB" inspect /input/starting.pptx --out /app/work/base_manifest.json
python3 "$WB" case \
  --case /input/case.json --task /input/task.md \
  --spec /app/work/deck_spec.json --base /input/starting.pptx \
  --edits /app/work/edits.json --values /app/work/output_values.json \
  --work /app/work --out /app/output
```

首次运行生成 `deck-1.png ... deck-N.png`。逐页实际看图并修复问题后，按 `SKILL.md` 格式写 review，再运行同一命令并追加：

```bash
--review /app/work/review.json
```

只有验证、最终 PPTX/spec 一致性、真实渲染、布局、逐页 review 和全部合同字段均通过时，状态才是 `success`。工具缺失、来源未核实、缺图、缺字段或未看图均保留 `partial` 及具体原因。

## 主要数据结构

每条证据至少包含：

```json
{"id": "s4e1", "type": "figure", "ref": "Fig 3A", "source": "/input/paper.pdf",
 "locator": "PDF page 8, panel A", "quote": "<可选短原文>",
 "verification": "verified", "supports": "<所支持的 claim>"}
```

编辑操作：`set_text`、`replace_text`、`set_notes`、`insert_image`、`duplicate_slide`、`delete_slide`、`move_slide`。坐标单位为英寸。结构操作按列表顺序改变后续页码；复制页必须另写备注。

## 依赖和边界

- Python 3 标准库可完成建/改/校验；成功预览另需 `soffice`、`pdfinfo`、`pdftoppm`。
- `pdftotext`/`pdffonts` 可用时增加 PDF 文本与字体记录。
- 普通文本 shape 可精确编辑；SmartArt、嵌入图表、复杂组合对象和动画不静默重建。
- 新建模式是简洁 16:9 网格，不冒充给定模板；有模板时必须走编辑模式。
- 模板 hash 证明指定部件未变，不证明科学正确或视觉合格；后两者分别依赖证据核对和真实 PNG 逐页复核。

## 本地合成回归（非平台成绩）

```bash
python3 /skills/weekly-skill/tests/test_workbench.py
```

测试运行时生成合成论文文本、六页 spec 和真实 PNG，不含组织方案例或预制答案。当前六个测试覆盖：证据验证、图像比例、模板结构编辑/hash 防冲突、未核实来源、失败结果的完整合同壳、转换失败时清除旧预览，以及 LibreOffice 可用时的真实六页 PDF/PNG 和 review gate。

另一次持久合成运行逐页查看了六张实际 PNG，随后以匹配 hash 的 review 重跑，`result.json` 为 success 且合同无缺字段；结构编辑后的另一个六页 PPTX 也实际导出为六页 PDF/PNG，模板 hash 不变。上述只证明工具行为和运行可复核性，不是固定案例结果、对照实验、效率提升或分数预测。

交付自查：每页 claim 是否有 locator？未核实项是否标出？备注是否在成品中且不重复？原图/重绘/示意是否区分？模板 hash 是否不变？PDF/PNG 是否本次生成且页数一致？是否逐页看图？result 是否包含全部原合同字段？不得编造日志、案例答案、比较或成绩。
