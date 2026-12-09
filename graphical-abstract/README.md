# weekly-skill：制作可编辑的科研图形摘要（3.0）

`abstract-workbench/3.0` 把实际研究描述、论文 PDF、CSV/JSON 数据或 supplied SVG 转成可编辑、可导出、可复核的单页图形摘要。模型负责中心信息、科学实体、关系方向、结果取舍与结论边界；脚本只验证来源锚点和声明结构，并完成确定性布局、编辑、真实导出检查及 Harbor 结果组装。

本目录**不含正式测试案例、白板、预生成正式答案或平台成绩**。所有示例和测试均为明确标注的合成材料；运行时才会生成 SVG/PNG/PDF 等二进制案例产物。

## 1. 文件

| 文件 | 作用 |
|-|-|
| `SKILL.md` | Agent 执行指令：真实输入、来源、中心信息、四阶段语义、数据、布局、编辑、复核与异常 |
| `scripts/abstract_workbench.py` | `scaffold/render/validate/map/edit/check-exports/run` 单文件确定性工具 |
| `tests/test_abstract_workbench.py` | 真实子进程合成回归；生成并解码真实 SVG/PNG/PDF |
| `README.md` | 独立使用说明、最小合成示例、schema、依赖、限制与维护 |
| `SUBMISSION.md` | 本版实质改动、实际验证范围和阻塞 |
| `GITHUB_URL.txt` | 既有链接记录；本次修改未上传或重新声明链接有效性 |

## 2. 方法不是“画四个框”

每案例在模型写好规格后只需一个 `run` 接口：

```text
实际 case/task/材料与 spec
  → 输入文件 SHA-256、逐字 quote 与页/行/JSON pointer 定位
  → 中心信息 ← results findings → conclusion 的证据链
  → inputs → methods → results → conclusion 固定阅读顺序
  → 实体/方向/图例/真实值与单位映射
  → 可编辑 SVG，或 supplied SVG 的 guarded atomic edit
  → 实际文字 bbox、实体重叠、字号、画布和跳过边检查
  → PNG 像素、PDF 打开/嵌入字体/首页重渲染检查
  → 全部原始 output_contract 字段 + sources/uncertainties/changes
```

`success` 还必须有对当前 PNG 的哈希绑定视觉复核。缺复核、来源未核验、导出不完整或契约有 null/未映射字段时不会伪装成功。

## 3. 依赖

| 能力 | 工具 |
|-|-|
| JSON、来源文本、结构校验、mapping | Python 3.8+ 标准库 |
| 新建 SVG/PNG/PDF | Matplotlib |
| 真实 PDF 来源抽取 | `pypdf` 或 Poppler `pdftotext` |
| PNG 解码、非空和尺寸检查 | Pillow |
| PDF 打开、字体和首页重渲染 | Poppler `pdfinfo`、`pdffonts`、`pdftoppm` |
| supplied SVG 的 PNG/PDF 派生导出 | CairoSVG、Inkscape、rsvg-convert、ImageMagick 至少一种 |

无需联网、个人文件或手工跨软件搬运。字体按实际字符的 glyph 覆盖选择；不能仅凭 rcParams 声称字体已嵌入。

## 4. 最小调用示例（合成，非正式案例结果）

以下完整示例只演示接口。在 `weekly-skill` 目录运行：

```bash
D=/tmp/abstract-synthetic-demo
mkdir -p "$D/input" "$D/work" "$D/output"
printf '%s\n' \
  'Study question: Does Marker M change in Sample S?' \
  'Assay A measures Marker M in Sample S.' > "$D/input/study.txt"
printf '%s\n' 'entity,metric,value,unit' 'Marker M,abundance,2.5,fold' > "$D/input/results.csv"
printf '%s\n' 'Marker M abundance was 2.5 fold in Sample S.' > "$D/input/conclusion.txt"
printf '%s\n' 'Synthetic interface example only; create SVG, PNG and PDF.' > "$D/input/task.md"
cat > "$D/input/case.json" <<'JSON'
{
  "case_id": "synthetic-demo-not-official",
  "output_contract": {
    "case_id": "identifier",
    "status": "run state",
    "editable_source": "SVG",
    "export_files": "PNG and PDF",
    "data_mapping": "source map",
    "sources": "source records",
    "uncertainties": "uncertainty list",
    "changes": "actual changes",
    "export_validation": "real checks"
  }
}
JSON
cat > "$D/work/abstract_spec.json" <<'JSON'
{
  "schema_version": "abstract-workbench/3.0",
  "mode": "generate",
  "title": "Synthetic marker example",
  "sources": [
    {"id":"Q", "file":"study.txt", "quote":"Study question: Does Marker M change in Sample S?", "locator":{"lines":[1,1]}},
    {"id":"M", "file":"study.txt", "quote":"Assay A measures Marker M in Sample S.", "locator":{"lines":[2,2]}},
    {"id":"D", "file":"results.csv", "quote":"Marker M,abundance,2.5,fold", "locator":{"lines":[2,2]}},
    {"id":"C", "file":"conclusion.txt", "quote":"Marker M abundance was 2.5 fold in Sample S."}
  ],
  "research_question": {"text":"Does Marker M change in Sample S?", "source":"Q"},
  "central_message": {"text":"Marker M abundance was 2.5 fold in Sample S", "source":"C", "supported_by":["f1"]},
  "panels": [
    {"id":"inputs", "role":"inputs", "order":1, "title":"Inputs & question",
     "text":"Sample S", "source":"Q",
     "entities":[{"id":"sample", "label":"Sample S", "kind":"sample", "source":"Q"}]},
    {"id":"methods", "role":"methods", "order":2, "title":"Methods",
     "text":"Assay A measurement", "source":"M",
     "entities":[{"id":"assay", "label":"Assay A", "kind":"method", "source":"M"}]},
    {"id":"results", "role":"results", "order":3, "title":"Results",
     "text":"Observed Marker M abundance", "source":"D",
     "entities":[{"id":"marker", "label":"Marker M", "kind":"molecule", "source":"D"}],
     "findings":[{"id":"f1", "text":"Marker M abundance: 2.5 fold", "data_ids":["d1"], "source":"D"}]},
    {"id":"conclusion", "role":"conclusion", "order":4, "title":"Conclusion",
     "text":"Marker M abundance was 2.5 fold in Sample S", "source":"C", "supported_by":["f1"], "entities":[]}
  ],
  "relations": [
    {"id":"r1", "from":"sample", "to":"assay", "type":"sequence", "direction":"forward", "source":"M"},
    {"id":"r2", "from":"assay", "to":"marker", "type":"measurement", "direction":"forward", "source":"D"}
  ],
  "data_encoding": [
    {"id":"d1", "entity":"marker", "group":"primary", "channel":"color", "metric":"abundance",
     "value":2.5, "unit":"fold", "source":"D", "palette":"viridis"}
  ],
  "layout": {"width":16, "height":9, "dpi":120, "auto_expand":true}
}
JSON
python3 scripts/abstract_workbench.py run \
  --case "$D/input/case.json" --task "$D/input/task.md" \
  --spec "$D/work/abstract_spec.json" --input-root "$D/input" \
  --work-dir "$D/work" --out-dir "$D/output"
```

这次应留下真实图稿和完整契约结果，但因尚未看图，退出码为 `3`、状态为 `partial`。先实际打开 `$D/output/abstract.png` 和 `$D/work/abstract_pdf_rendercheck.png`，再运行 `sha256sum "$D/output/abstract.png"`，将真实哈希填入 `$D/work/visual_review.json`：

```json
{
  "passed": true,
  "reviewer": "native model",
  "reviewed_png_sha256": "<paste actual current PNG hash after viewing>",
  "checks": {
    "central_message_and_narrative": true,
    "entities_and_relations": true,
    "data_and_legend": true,
    "typography_and_overlap": true,
    "source_alignment": true
  },
  "notes": "Describe what was actually checked; do not auto-generate this review."
}
```

随后用同一主命令加 `--visual-review "$D/work/visual_review.json"` 重跑。若图被修改，必须重新查看并更新哈希。上述合成实体和数值不得复制为正式案例科学答案。

## 5. 规格速查

### 5.1 通用与来源

- `schema_version`: `abstract-workbench/3.0`。
- `mode`: `generate` 或 `edit`；有 `source_svg` 时自动按 edit 处理。
- `sources[]`: 文本/PDF 使用 `id/file/quote`，可选 `page`、`locator.lines/row`、`json_pointer`、`sha256` 和版本标签。
- PNG/JPEG/TIFF/WebP 视觉证据使用 `observation` 和可选像素/归一化 `locator.region`；只核验图像与区域，不自动证明科学观察，图表数值仍需真实文本/数据 quote。
- `source` / `source_ids`: 引用注册 ID；任意 `figure03`、`table1` 字符串本身不是已验证证据。
- `uncertainty[]`: 缺失、歧义、冲突和科学限制；软件异常另列 errors。
- `unjudgeable` + `unjudgeable_reason`: 材料不足以支持可辩护图稿时显式使用。
- `contract_values`: 自动映射无法表达的案例特有契约字段。
- `human_confirmation`: 默认 `not provided`，脚本不会自动改成已确认。

可生成占位脚手架；占位符不是可运行事实：

```bash
python3 scripts/abstract_workbench.py scaffold --mode generate --out /tmp/abstract-scaffold.json
python3 scripts/abstract_workbench.py scaffold --mode edit --out /tmp/edit-scaffold.json
```

### 5.2 中心信息与叙事

- `research_question`: `text/source`。
- `central_message`: `text/source/supported_by`；支持项必须来自 results findings，并纳入 conclusion 证据链。
- `panels[]`: 必须恰好包含 `inputs/methods/results/conclusion`，order 为 1/2/3/4。
- 面板共有 `id/role/order/title/text/source`；`entities[]`、`relations[]` 和 `findings[]` 按语义归位。
- `findings[]`: `id/text/source`，可选 `data_ids`；只允许位于 results。
- conclusion 的 `supported_by` 不允许为空；中心信息不是无来源的宣传句。

### 5.3 实体、关系与数据

- 实体：`id/label/kind/source`；kind 支持 molecule/gene/protein/cell/tissue/organism/material/device/sample/method/dataset/process/other。
- 关系：`id/from/to/type/direction/source`。类型为 activation/inhibition/binding/sequence/flow/transport/containment/measurement/association。
- 有向类型用 forward/backward/bidirectional；binding/containment/association 用 none。
- 数据：`id/entity/group/channel/metric/value/unit/source/palette`，可选显式 `scale.domain_min/domain_max`。默认在实体卡显示源值（length 在条旁显示），可用 `style.show_data_values:false` 关闭非 label 的额外值标签。
- channel 为 color/length/area/brightness/label；数值与单位必须在自己的已验证 quote 中，同组不能混指标、单位、通道或色阶。
- 图例按实际关系和数据自动生成；可选 `legend[]` 若声明，必须覆盖实际关系类型。

### 5.4 布局与 SVG 编辑

- `layout`: `width/height/dpi/auto_expand`；默认 16×9 英寸、300 dpi。
- `layout.positions.<entity>`: 面板内 0–1 的 `x/y`。显式重叠不会被静默修复，而会进入验证与 uncertainty。
- 新建 SVG 使用真实文本、唯一 ID 和语义图层；相同 spec 得到相同结构与坐标。
- 编辑支持 `set_text/set_attribute/set_style/move`，要求 expected old guard、reason 和已验证来源；默认 atomic rollback。
- 保留检查比较 XML 结构内容，不承诺序列化后的字节格式一致；不支持任意隐式增删子树、复杂嵌套文本或 Office/PPTX 原位保真编辑。

## 6. 输出与结果字段

标准输出位于 `/app/output`：

- 主交付：`abstract.svg`、`abstract.png`、`abstract.pdf`；
- 可复跑输入：`abstract_spec.json`；
- 证据：`mapping.json`、`source_manifest.json`；
- 质量：`validate.json`、`render_report.json`、`export_checks.json`；
- 变更与复核：`changes.json`、`visual_review.json`（提供复核时）；
- Harbor 汇总：`result.json`。

`result.json` 含 `case_id`、全部原始 `output_contract` 字段、`status`、`sources`、`uncertainty`/`uncertainties`、`changes`、`validation`、`export_checks` 和 `output_contract_coverage`。自动映射无法确定的字段保持 `null`，不会被删除或用占位文本冒充。模型特有值放 `contract_values`；实际计算字段优先，不可被覆盖成虚构证据。

状态：

- `success`：来源/结构/布局、真实导出、契约和当前哈希视觉复核均通过；仍不声称脚本证明科学正确。
- `partial`：存在可用 SVG 或部分交付，但有来源、布局、导出、契约或复核缺口。
- `failed`：输入/流水线失败，或原子编辑回滚后没有可交付 SVG。
- `unjudgeable`：模型明确判定材料不足或冲突到无法形成可辩护图稿。

CLI 退出码依次为 `0/3/2/4`。

## 7. 真实检查与限制

已实现：

- text/CSV/JSON/PDF 的真实字节、quote、页/行/JSON pointer 和 SHA-256 绑定，以及图像字节/区域与模型 observation 的明确分权；
- 中心信息—结果—结论证据链及固定阅读顺序；
- 实体 ID、方向、数据组、值/单位、图例和显式 domain 检查；
- 内容驱动换行/纵向扩展，实际文字 bbox、文字/实体重叠、标签适配、最小字号和未渲染关系检查；
- SVG XML/文本/ID/图层、PNG 解码/非空/尺寸、PDF 打开/嵌入字体/首页重渲染；
- supplied SVG 的 guarded atomic edit、非目标 XML 保留、实际转换器尝试记录和派生导出检查；
- 缺输入、来源缺口、不可判断、契约缺字段与陈旧复核的诚实状态。

限制：

- 脚本不自动判断科研主旨是否正确、实验是否合理或统计是否显著；模型必须读原文并实际看图。
- 确定性模板适合清晰的四阶段主线；复杂空间机制、密集网络或大型图表仍需模型给坐标、删减非关键内容或说明拆图需求。
- 长度/面积在组内归一化，不是未声明的绝对比例尺；单值色标会明确标为 single-value scale。
- supplied SVG 导出质量取决于运行时转换器；ImageMagick 等可能产生 raster/path-only PDF。无字体资源会明确记录，不冒充可编辑 PDF 文本。
- 完整 PDF 检查依赖 Poppler；缺工具时不会把“文件存在”写成检查通过。

## 8. 合成回归与维护

```bash
python3 -m py_compile scripts/abstract_workbench.py
python3 -m unittest discover -s tests -v
```

测试在临时目录生成自己的文本、CSV、PDF、图像和 supplied SVG，通过真实子进程及直接来源检查覆盖：完整生成流水线、四阶段与中心信息证据链、契约字段、真实导出、重复布局稳定、PDF 来源、图像字节/区域、数值/单位/数据组、来源三态、显式重叠、SVG 保留式编辑与原子回滚、视觉复核哈希、缺 spec 和 unjudgeable。

修改后至少：运行全部测试；实际打开一张生成 PNG 与 PDF 重渲染预览；检查 PDF 字体和重叠记录；确认契约键来自测试 case；不加入二进制模板、缓存、个人路径、正式答案或分数声明。
