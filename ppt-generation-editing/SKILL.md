---
name: weekly-skill
description: Academic presentation generation and editing. Extracts a paper's question, method, results and limitations into a one-claim-per-slide narrative; binds every slide to figure/table/section/page evidence and distinguishes original figures, data-bound redraws and schematics; edits a supplied starting PPTX locally while preserving its master, layouts and theme; inserts real PNG/JPEG figures and independent speaker notes; produces per-slide version diffs and LibreOffice PDF/PNG previews. Use for editable, evidence-traceable academic PPT creation or revision with template and slide-count constraints.
---

# 学术 PPT 生成与编辑 Skill

将论文或研究材料转换为**可讲、可核验、可编辑、可复跑**的学术演示稿，或在既有演示稿上完成可追溯的局部编辑。核心不是复制段落，而是保留「主线—页主张—图表证据—讲解备注—模板—版本」这条链路。

本 Skill 采用「模型负责科学内容与编辑判断，脚本负责确定性的 PPTX 操作、证据结构校验、模板完整性检查和渲染」。**若提供起始 deck 或模板，必须在原文件上编辑，不得用新建文件替代原模板。**

## 1. 适用与不适用

**适用**：组会、开题/中期、答辩、项目评审、基金申请等学术汇报的整稿生成、单页改写、图表插入、备注补写和多轮迭代。

**不适用**：论文精读结论生成、文献综述、科研绘图算法本身、学术写作润色、PPT 软件开发。

## 2. 输入与输出（运行时契约）

| 路径 | 含义 |
|-|-|
| `/input/case.json` | `case_id`、`output_contract`、论文/材料、起始 deck、模板、受众/时长/页数约束 |
| `/input/task.md` | 具体生成或编辑指令、模板槽位和导出要求 |
| `/input/*.pdf/.md/.txt/.csv/.json` | 事实底稿、图表和数据表 |
| `/app/work` | 中间稿、图片裁剪/重绘、manifest、diff 和校验记录 |
| `/app/output` | 最终演示稿、渲染预览、证据映射和 `result.json` |

最终交付至少包括：

- `/app/output/result.json`：`case_id`、`output_contract` **全部原字段**，以及 `status`、`sources`、`uncertainty`、`changes`；
- `/app/output/deck.pptx`：可编辑源文件，含真实文本框、实际图片和演讲备注；
- `/app/output/deck.pdf`、`deck-*.png`：真实渲染预览；
- `/app/output/mapping.json`：页级证据与视觉元素映射；
- `/app/output/manifest.json`、`diff.json`：页序、图片、备注、模板哈希和逐页版本差异。

提交给平台的作品本身只含 Skill 文本资源；上述 PPTX/PDF/PNG 是**运行案例时生成的交付物**，不得预放入提交包。

## 3. 依赖

- `scripts/ppt_workbench.py`：仅用 Python 标准库读写 PPTX（`zipfile`、`xml.etree.ElementTree`）。
- `soffice`/LibreOffice 与 `pdftoppm`：渲染 PDF/PNG 预览。
- 论文正文用 `pdf-text-tool`，扫描件用 `ocr-tool`，原图裁剪用 `pdf-render-tool`；字体问题用 `font-discovery`。
- 图片插入接受真实 PNG/JPEG；PDF/SVG 先渲染为 PNG。不得用占位图代替论文原图或数据图。

## 4. 执行步骤

### 第 0 步：读取真实输入并确定工作模式

```bash
cat /input/case.json && cat /input/task.md && ls /input
python3 scripts/ppt_workbench.py scaffold --out /app/work/deck.schema.json
```

读取实际论文和起始 deck，不从文件名或领域标签推断内容。若 `case.json` 指定 `starting_deck`、模板或既有 PPTX，进入**编辑模式**；否则进入**新建模式**。

### 第 1 步：抽取主线与页级证据（模型判断）

写 `/app/work/deck_spec.json`：

- `constraints`：受众、时长、页数上限、语言、起始 deck；
- `slides[]`：`id`、`section`（title/outline/question/method/result/conclusion/limitation）、单一页主张 `title`、短要点 `bullets`；
- `evidence[]`：每页至少一条 `type/ref/source`，定位图、表、章节、页码、公式或数据；数字、单位、图注和编号逐字保留；
- `visuals[]`：`kind` 为 `original`、`redraw`、`schematic` 或 `table`。原图给出来源和真实图片；重绘图必须另有 `data_source`；示意图必须明确不是实验测量；
- `speaker_notes`：写过渡、强调点、被问时的补充证据，**不重复页面文字**；
- `changes`：第二轮起记录版本、页码、修改原因和前后内容。

### 第 2 步：编辑既有 deck（有起始文件时必走）

先检查原稿的页序、占位符、已有备注、图片和模板哈希：

```bash
python3 scripts/ppt_workbench.py inspect /input/starting.pptx --out /app/work/base_manifest.json
```

将局部修改写成 `/app/work/edits.json`，并把 `base_manifest.json` 的 `template_hashes` 填入 `expected_template_hashes`：

```json
{
  "expected_template_hashes": {"<从 inspect 复制>": "<sha256>"},
  "operations": [
    {"op": "replace_text", "slide": 3, "shape": "Title 1", "old": "<原文>", "new": "<新文>"},
    {"op": "set_notes", "slide": 3, "text": "<独立讲稿/备查证据>"},
    {"op": "insert_image", "slide": 3, "path": "/app/work/fig3.png", "source": "paper Fig 3A p8", "left": 1.0, "top": 1.5, "width": 5.0, "height": 3.0}
  ]
}
```

执行：

```bash
python3 scripts/ppt_workbench.py edit /input/starting.pptx /app/work/edits.json --out /app/output/deck.pptx
```

该命令只改指定页的文本、备注或图片关系；前后母版、版式、主题哈希必须一致，且页数不得改变。替换文本要求原文精确匹配且唯一，避免误改其他页。图片坐标使用英寸，越界会失败。

### 第 3 步：新建骨架（仅在无起始 deck 时）

```bash
python3 scripts/ppt_workbench.py build /app/work/deck_spec.json --out /app/work/deck_base.pptx
python3 scripts/ppt_workbench.py edit /app/work/deck_base.pptx /app/work/edits.json --out /app/output/deck.pptx
```

`build` 生成最简 16:9 可编辑骨架和备注；真实图表仍通过 `edit/insert_image` 插入。若 spec 中存在 `starting_deck`，`build` 会拒绝执行，以防绕过模板。

### 第 4 步：校验、映射、diff 与真实渲染

```bash
python3 scripts/ppt_workbench.py validate /app/work/deck_spec.json --out /app/work/validate.json
python3 scripts/ppt_workbench.py map /app/work/deck_spec.json --out /app/output/mapping.json
python3 scripts/ppt_workbench.py inspect /app/output/deck.pptx --out /app/output/manifest.json
python3 scripts/ppt_workbench.py render /app/output/deck.pptx --out-prefix /app/output/deck
```

校验覆盖：主线页、页数、证据完整性、备注独立、视觉绑定、信息密度和变更记录。逐页检查渲染预览中的文字溢出、图片裁切、缺字、编号和图注；不能只依据 PPTX 能打开就判定合格。

多轮修改保留 `deck_v1/v2` spec、PPTX、manifest 和预览，并生成：

```bash
python3 scripts/ppt_workbench.py diff /app/work/deck_v1.pptx /app/output/deck.pptx --out /app/output/diff.json
```

`diff` 同时比较页面文本、演讲备注、图片及其来源目标，并报告模板是否保持不变；回退到已保存的上一版，不反向猜测修改。

### 第 5 步：写结构化结果

`result.json` 字段名以 `output_contract` 为准，至少保留：

```json
{
  "case_id": "<来自 case.json>",
  "<output_contract 每个字段>": "...",
  "status": "success | partial | failed | unjudgeable",
  "sources": ["第4页 Fig 3B ← paper p8；数值与单位未改写"],
  "uncertainty": ["Fig 2 为示意图，仅作背景，未作为实验结果"],
  "changes": ["第4页标题按指令压缩；新增 Fig 3B 原图；模板哈希未变"]
}
```

## 5. 异常处理

| 情况 | 处置 |
|-|-|
| PDF 加密、缺图或图片位图无法取数 | 用 OCR/渲染工具尽量读取；不能确认的标 `uncertainty`，不编造 |
| 只有示意图，没有实验数据 | 标为 `schematic`，不得冒充实测曲线 |
| 重绘缺少数据列/行 | `visual_binding` 失败；改用原图或标 `partial` |
| 起始 deck 与 manifest 哈希不符 | 停止编辑，重新 `inspect`，避免覆盖他人新版本 |
| 模板槽位不足、文本替换不唯一 | 不强行替换；定位具体形状或标出限制 |
| 需要增删页、改母版或编辑复杂嵌入对象 | 本脚本不静默重建；可用 office automation 时另行处理并复核，否则 `partial` 说明 |
| 字体缺失、图片越界、渲染失败 | 回退字体/调整几何；保留 PPTX，`partial` 写明原因；无 PDF 不得报成功 |

## 6. 最小调用示例（示意）

> 以下为接口示意，不是正式案例、白板或成绩。

```bash
python3 scripts/ppt_workbench.py scaffold --out deck.schema.json
python3 scripts/ppt_workbench.py inspect starting.pptx --out base_manifest.json
python3 scripts/ppt_workbench.py edit starting.pptx edits.json --out deck.pptx
python3 scripts/ppt_workbench.py validate deck_spec.json --out validate.json
python3 scripts/ppt_workbench.py map deck_spec.json --out mapping.json
python3 scripts/ppt_workbench.py render deck.pptx --out-prefix deck
python3 scripts/ppt_workbench.py diff starting.pptx deck.pptx --out diff.json
```

示意 `deck_spec.json` 片段：

```json
{
  "version": "v2",
  "slides": [{
    "id": "s4", "section": "result", "title": "Treatment lowers the readout",
    "bullets": ["Direction matches Fig 3B"],
    "evidence": [{"type": "figure", "ref": "Fig 3B", "source": "paper p8"}],
    "visuals": [{"kind": "original", "ref": "Fig 3B", "source": "paper p8", "image": "/app/work/fig3b.png"}],
    "speaker_notes": "Emphasize direction; use the source table for magnitude if asked."
  }]
}
```

示意 `edit` 返回：`slide_count` 不变、`template_preserved: true`、逐项 `changes`；示意 `render` 返回实际 `deck.pdf` 和 `deck-*.png`。

## 7. 已知限制

- 科学主线、页序、数字与图表含义由模型依据真实材料判断，脚本不代替科学审读。
- `replace_text` 覆盖普通 `p:sp` 文本形状；表格单元格、SmartArt、嵌入式图表和复杂组合对象需专用 Office 工具处理。
- 局部编辑固定页数，不增删页、不改母版；这类需求不能用本脚本伪装完成。
- 新建模式使用最简 16:9 版式，不含复杂动画或母版主题；有模板时必须走编辑模式。
- 模板哈希不变证明母版/版式/主题未被脚本改写，不等于版面质量合格；最终仍以逐页渲染预览和证据映射复核。