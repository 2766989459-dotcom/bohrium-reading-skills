# weekly-skill：学术 PPT 模板与格式适配

本作品针对 challenge `ppt-710fbc72`，把论文主线与证据映射放入**真实模板结构**，并交付可编辑 PPTX、真实 PDF/PNG 和可复核记录。核心不是更换封面颜色，而是保留/建立可检查的 master、layout、placeholder 和 theme 关系。

## 文件

| 文件 | 作用 |
|-|-|
| `SKILL.md` | Agent 执行流程、两种真实输入路径、输出契约、异常处理和限制 |
| `scripts/template_workbench.py` | `profile / instantiate / audit / fit-images` |
| `scripts/ppt_workbench.py` | `scaffold / build / inspect / edit / validate / map / diff / render / finalize` |
| `scripts/selftest.py` | 标准库合成 PPTX/PNG 的 7 项集成测试，运行时临时生成二进制 |
| `SUBMISSION.md` | 好任务、好作品、好效果说明 |
| `GITHUB_URL.txt` | 既有公开作品链接；本次未上传或修改远端 |

全部资源为 UTF-8 文本；不附预制 PPTX、PDF、PNG、正式案例答案或白板。

## 主要改进

### 1. 只有模板时也能真正生成 deck

`instantiate` 直接处理 OOXML：移除模板示例页，给新页建立实际 layout relationship，克隆该 layout 的可编辑占位符、样式与几何，并写入备注和真实图片。输入与输出的全部 master/layout/theme 部件必须保持相同 SHA-256；不是调用普通 `build` 后宣称继承模板。

缺槽位默认失败。显式 `allow_textbox_fallback` 仅作为可审计降级，报告具体页/角色，最终不能因此声称完整占位符继承。

### 2. 图表、备注和内容约束

- 新插图默认 `contain`，按原始像素等比缩放并居中；只有显式 `fit:"stretch"` 才允许拉伸，审计仍可发现。
- `fit-images` 修复已有 PNG/JPEG 的页面比例，记录原/新容器；源文件缺失或越界失败。
- 原图/重绘必须有 caption，重绘必须绑定 data_source；所有视觉必须有真实图片和来源。
- 多行备注写成实际多个 DrawingML 段落，读取时保留换行；检查空备注、重复/过短备注和 notes relationship。
- 支持精确页数与最大页数；页级 mapping 同时保留 layout、证据、视觉和备注。

### 3. 可解释的整册审计

硬检查覆盖模板增删/改动、画布、逐页 layout、对象边界、图片关系与比例、notes 关系。复核项覆盖备注、字号、CJK/Latin 溢出、autofit 缩字、占位符、标题位置、页脚/页码。比例检查考虑 `srcRect` 裁切；矢量或无法读尺寸的媒体单列为人工复核，不伪装成已验证。

profile 输出全部 theme、master→theme/layout 链接、主题色、Latin/EA/CS 和脚本字体。`fc-match` 给出当前环境实际解析；PDF 字体表由 `pdffonts` 记录。字体回退是环境证据，不被误报为科学质量结论。

### 4. 一键交付与真实预览

`ppt_workbench.py finalize` 一次生成 `result.json`、mapping、validation、manifest、profile、audit、diff 和渲染报告，并逐页核对规格中的标题、要点、备注和图来源是否真正写入 PPTX。`output_contract` 的每个原字段都会存在；案例特有值由 `--overrides` 提供，未决字段为 `null` 并进入异常，不会自动编造。

渲染使用独立 LibreOffice profile 和全新临时目录，验证 PDF 文件头、页数、PPTX 页数及逐页 PNG 数，清理同一前缀的陈旧编号 PNG。失败报告保留阶段、返回码及可用的 stdout/stderr；没有新 PDF 时不能成功。

自动生成的预览仍需 Agent 实际逐页查看。`--review` 必须绑定当前 `deck_sha256`，且每页引用当前输出 PNG；缺复核、deck/路径不匹配为 `partial`，通过后才可为 `success`。

## 调用概览

```bash
S=/skills/weekly-skill/scripts
# 只有模板
python3 $S/template_workbench.py profile /input/template.pptx --out /app/output/template_profile.json
python3 $S/template_workbench.py instantiate /input/template.pptx /app/work/deck_spec.json --out /app/work/deck.pptx --report /app/output/instantiation.json
# 有起始 deck 则改用 inspect + edit
python3 $S/ppt_workbench.py finalize --case /input/case.json --deck /app/work/deck.pptx \
  --spec /app/work/deck_spec.json --template /input/template.pptx --out-dir /app/output
# 查看所有 deck-N.png，写 visual_review.json 后，对同一命令追加 --review 再跑一次
```

完整参数和规格见 `SKILL.md`；脚本均有 `--help`。

## 本地合成验证（非平台成绩）

运行：

```bash
python3 scripts/selftest.py
```

当前实际结果为 **7/7 通过**，覆盖：模板原生占位符和备注、示例页移除、重复实例化字节一致、默认等比插图、显式拉伸检测与修复、broken media、缺槽位失败/显式降级、contract 与自定义 overrides、失败时 result.json、真实 PDF/PNG 和陈旧预览清理。

另一次四页合成端到端运行中，模板哈希保持、四个备注可读、800×400 图在方形容器内以 2:1 放置；LibreOffice 生成 4 页 PDF 和 4 张 2001×1125 PNG。人工查看四页后，匹配路径的 review 使 `result.json` 达到 `success`，全部公共接口字段存在。未提供 review 时为 `partial`，引用另一输出目录的 PNG 会被拒绝。这些只证明合成工具行为，不是固定案例、基础 Agent 对照或评分。

## 依赖、限制与维护

脚本只需 Python 3 标准库；真实预览需要 LibreOffice 和 poppler (`pdftoppm`，可选 `pdfinfo/pdffonts`)。SmartArt、嵌入图表、复杂组合对象、自动裁切和母版改写不在局部 OOXML 编辑器范围内。文本溢出为启发式风险，最终以当前 PNG 复核为准。不同 Office 环境仍可能产生不同字体/渲染，必须随交付保留环境记录。

交付检查：实际源文件是否可读；PPTX 是否可编辑；模板继承是否逐页可查；页数、证据、caption、单位与备注是否完整；所有 contract 字段是否有值或异常；PDF/PNG 是否属于当前 deck 且已逐页查看；是否保留 profile/audit/manifest/mapping/diff/render/result；是否未编造科学内容、案例、成绩或日志。
