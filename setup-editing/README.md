# weekly-skill：实验装置图与技术路线图

`setup-workbench/2.0` 是一个面向 Harbor 案例执行的科研绘图 Skill：模型读取实际材料并作科学判断，确定性脚本完成来源绑定、拓扑/布局、可编辑 SVG、PNG/PDF 导出、源保留编辑、真实文件检查和 `result.json` 组装。

本仓库**不含正式测试案例、白板、预生成正式答案或平台成绩**。文中的泵—反应器仅是可复现的合成调用示例。

## 1. 文件

| 文件 | 作用 |
|-|-|
| `SKILL.md` | Agent 执行指令：输入、三种模式、证据规则、主命令、异常和最终科学复核 |
| `scripts/setup_workbench.py` | 单文件运行工具；无网络、无个人路径、无预制案例内容 |
| `tests/test_workbench.py` | 明确标注的合成回归；通过真实子进程生成并检查 SVG/PNG/PDF |
| `README.md` | 使用、schema、方法、依赖、限制和维护说明 |
| `SUBMISSION.md` | 本次实现变化、实际验证范围与诚实边界 |
| `REFERENCES.md` | Graphviz/Nature/W3C 方法来源、具体应用及 search-text-only 限制 |
| `GITHUB_URL.txt` | 既有作品链接记录；本次修改未执行上传或链接有效性声明 |

全部提交资源均为 UTF-8 文本；运行时图稿由用户案例实际生成。

## 2. 为什么不是“四个分散绘图命令”

每案例只需在模型写好规格后运行一次 `run`。它会按固定顺序完成：

```text
实际 case/task/spec
  → 输入与来源 SHA-256
  → 逐字 quote 定位（真实文本/CSV/JSON/PDF）
  → 节点/端口/边/顺序/环/数据/布局校验
  → mapping.json
  → 拓扑布图 + 新建渲染，或原 SVG 精准编辑
  → SVG XML / PNG 像素 / PDF 字体与重渲染检查
  → 全部 output_contract 字段 + result.json
```

失败不会把已有 SVG 删除或把导出通过当作科学正确。主命令退出码为 `0 success / 3 partial / 4 unjudgeable / 2 failed`，并尽量始终留下可读的 `result.json`。

## 3. 依赖

| 能力 | 必需/可选工具 |
|-|-|
| 基础 JSON、来源文本、校验、映射 | Python 3.8+ 标准库 |
| 新建 SVG/PNG/PDF | Matplotlib（Harbor scientific-python 通常提供） |
| 真实 PDF 来源抽取 | `pypdf` 或 Poppler `pdftotext` |
| PNG 像素检查 | Pillow |
| PDF 打开、字体、重渲染检查 | Poppler `pdfinfo`、`pdffonts`、`pdftoppm` |
| 外部 SVG 编辑后的 PNG/PDF | CairoSVG、Inkscape、rsvg-convert、ImageMagick 中至少一种；全部缺失时诚实 `partial` |

工具不联网安装依赖，不假定作者本机字体。新建图根据实际文字选择 glyph 覆盖合适的已安装字体，并用 `pdffonts` 检查 PDF 中字体是否**实际嵌入**，而不是仅凭 rcParams 声称嵌入。

## 4. 最小调用示例（合成，非正式案例结果）

在 `weekly-skill` 目录执行以下命令可创建一套临时输入。quote、数值和实体只用于演示接口：

```bash
D=/tmp/weekly-skill-synthetic-demo
mkdir -p "$D/input" "$D/work" "$D/output"
printf '%s\n' 'Pump P1 outlet feeds Reactor R1 inlet at 25 mL/min.' > "$D/input/methods.md"
printf '%s\n' 'Synthetic example: draw the declared apparatus at 300 dpi.' > "$D/input/task.md"
cat > "$D/input/case.json" <<'JSON'
{
  "case_id": "synthetic-demo-not-official",
  "output_contract": {
    "editable_source": "editable SVG path",
    "export_files": "PNG and PDF paths",
    "evidence_sources": "verified evidence",
    "data_mapping": "mapping path",
    "modification_record": "actual changes",
    "export_validation": "export checks"
  }
}
JSON
cat > "$D/work/setup_spec.json" <<'JSON'
{
  "schema_version": "setup-workbench/2.0",
  "mode": "apparatus",
  "title": "Synthetic source-bound apparatus example",
  "sources": [{
    "id": "M1",
    "file": "methods.md",
    "quote": "Pump P1 outlet feeds Reactor R1 inlet at 25 mL/min."
  }],
  "components": [
    {"id": "pump1", "label": "Pump P1", "kind": "pump",
     "ports": [{"id": "in", "side": "left"}, {"id": "out", "side": "right"}], "source": "M1"},
    {"id": "reactor1", "label": "Reactor R1", "kind": "reactor",
     "ports": [{"id": "in", "side": "left"}, {"id": "out", "side": "right"}], "source": "M1"}
  ],
  "links": [{
    "id": "feed", "from": "pump1", "from_port": "out",
    "to": "reactor1", "to_port": "in", "flow": "material",
    "direction": "forward", "source": "M1"
  }],
  "data_mappings": [{
    "id": "flow", "target": "feed", "channel": "edge_label",
    "name": "Flow", "value": 25, "unit": "mL/min", "source": "M1"
  }],
  "layout": {"width": 9, "height": 5.5, "dpi": 300, "auto_expand": false}
}
JSON
python3 scripts/setup_workbench.py run \
  --case "$D/input/case.json" --task "$D/input/task.md" \
  --spec "$D/work/setup_spec.json" --input-root "$D/input" \
  --work-dir "$D/work" --out-dir "$D/output"
```

先查看 `$D/output/result.json`，再实际打开 `setup.png`。完整依赖可用且上述材料未被改动时，工具会生成真实 SVG/PNG/PDF；不要将这段示例复制为任何正式案例的科学答案。

## 5. 规格速查

### 5.1 通用字段

| 字段 | 含义 |
|-|-|
| `schema_version` | 当前为 `setup-workbench/2.0` |
| `mode` | `apparatus`、`route` 或 `edit` |
| `title` | 图题，不用于补造科学结论 |
| `sources` | 来源注册表；每项 `id/file/quote`，可选 `page/locator.lines/json_pointer/version` |
| `source` / `source_ids` | 元素引用一个或多个注册 ID |
| `layout` | 英寸画布、dpi、自动扩展、节点尺寸、`rankdir`、`splines` 和可选显式/归一化坐标 |
| `data_mappings` | 源值到 `label/edge_label/node_color/stroke_width` 的显式编码 |
| `contract_values` | 自动映射无法表达的案例特有契约字段 |
| `uncertainty` | 材料缺失、歧义、冲突和限制；与软件错误区分 |
| `unjudgeable` / `unjudgeable_reason` | 科学材料不足以形成可靠图稿时使用 |
| `human_confirmation` | 默认 `not provided`；脚本不会自动写成已确认 |

布局字段：

- `rankdir`: `LR`（默认）/`RL`/`TB`/`BT`，仅控制层级几何方向；科学方向仍由边和端口声明。
- `splines`: `ortho`（默认）/`polyline`/`spline`/`curved`，兼容别名 `true→spline`、`false→polyline`。不安装或调用 Graphviz。
- `ortho` 用实际命名端口、非关联节点障碍和确定性 A* 选路；代价包含长度、弯折、与已有边的交叉和重叠。简单无交叉 dogleg 走快速路径。
- 同层以重心排序减少分支/合流交叉，边上的多个连接按对端几何顺序分离，回流优先走外侧通道。`render_report.json` 记录 waypoints 和实际几何诊断。
- `positions` 可用 `layout.normalized:true` 或逐项 `normalized:true` 指定 0–1 坐标。长标签不再静默截断，自动扩展会考虑所需节点高度。
- 默认图内不显示来源 ID（`style.show_source_tags:false`），来源账本不受影响；需要图内标签时再打开。
- 默认文字统一检查 WCAG `4.5:1`；深色源映射节点自动切换高对比文字。边交叉、边/节点相交、文字/文字及边标签/节点重叠的残余诊断为警告，必须打开预览复核，但不单独导致 `partial`。

`scaffold` 可生成带占位符的结构，占位符不是可运行事实：

```bash
python3 scripts/setup_workbench.py scaffold --mode apparatus --out /tmp/apparatus-scaffold.json
python3 scripts/setup_workbench.py scaffold --mode route --out /tmp/route-scaffold.json
python3 scripts/setup_workbench.py scaffold --mode edit --out /tmp/edit-scaffold.json
```

### 5.2 apparatus

- `components[]`: `id/label/kind/ports/source`。
- 端口：`{"id":"out","side":"right"}`；side 也可为 `left/top/bottom/auto`。
- `links[]`: `id/from/from_port/to/to_port/flow/direction/source`。
- `flow`: `material` 实线、`energy` 虚线、`info` 点线，并由图例冗余标色。
- `direction`: `forward` 或 `bidirectional`。箭头从源端口指向目标端口，不再从部件中心盲目连线；首末段受声明端口 side 约束。
- 回边加 `role:"recycle"`；其余环报错。默认正交路由绕开非关联部件，回流走外侧通道。脚本检查结构，不推断源文中的箭头语义。

### 5.3 route

- `steps[]`: `id/label/order/stage/source`；order 为正整数且唯一。
- `step_links[]`: `sequence/branch/merge/recycle/waste`。
- 前四类（除 recycle）推进顺序，recycle 回到较早顺序；所有端点必须存在。
- `milestones[]`: `id/at/label/source`。
- 拓扑层级从左到右（可改 `rankdir`）；同层分支分行，多个分支/合流按对端位置分配边界连接点，回流为外侧弧线或正交通道，里程碑为菱形，阶段有文字和色块图例。

### 5.4 数据映射

| channel | 额外字段 | 图面效果 |
|-|-|-|
| `label` | `name/value/unit` | 节点中追加源值 |
| `edge_label` | `name/value/unit` | 边上追加源值 |
| `node_color` | `value/color` | 源类别对应明确 `#RRGGBB` |
| `stroke_width` | 数值 `value`，可选 `scale` | 按显式 domain 映射线宽；无 scale 不擅自改线宽 |

每个显示值及其单位必须能在**该映射自身的已验证 quote**中找到。数值比较支持等价数值写法，字符串采用规范化空白后的逐字包含；脚本不偷偷做单位换算。

### 5.5 edit

| op | 必要字段 | 行为 |
|-|-|-|
| `set_text` | `target/value`，建议 `expected` | 修改唯一文本叶子 |
| `set_attribute` | `target/name/value`，建议 `expected` | 修改一个非 href 属性 |
| `set_style` | `target/name/value`，建议 `expected` | 保留其他 CSS 声明并修改一项 |
| `move` | `target/dx/dy` | 在原 transform 后追加平移 |

`atomic:true` 在任一操作失败时回滚所有操作。保存前后 SHA-256、ID 列表、XML 直接内容指纹和实际操作列表。保证的是**除指定目标外的 XML 内容保留**，不是字节级不变；Office/PPTX 原位编辑不在当前保证范围内。

## 6. 输出字段与复核

标准输出位于 `/app/output`：

- 主交付：`setup.svg`、`setup.png`、`setup.pdf`；
- 可复跑规格：`setup_spec.json`；
- 证据：`mapping.json`、`source_manifest.json`；
- 质量记录：`validation.json`、`render_report.json`（含端口 waypoints、交叉诊断、对比度、导出 SHA-256）、`export_checks.json`；
- 变更：`changes.json`；
- Harbor 汇总：`result.json`，包含 `case_id`、原始 `output_contract` 全部字段、`status/sources/uncertainty/changes`。

`result.json` 另外保留 `output_contract_coverage`，列出自动字段、模型提供字段和未映射字段。未映射字段不会被删除；其值为 `null` 并导致 `partial`。通用计算字段不能被 `contract_values` 覆盖成虚构证据。

`mapping.json` 是复核账本，不是“科学金标准”：quote 真实存在并不能证明模型选择了正确关系。最终必须打开图稿，逐条比较原文与节点/端口/方向/步骤/数值。

## 7. 真实检查与已知限制

### 已实现

- 实际文件 SHA-256、PDF 页定位、文本行定位和 JSON 字符串定位；
- 唯一 ID、命名端口、边端点、显式方向、路线顺序、回流/非回流环、里程碑、图例；
- 拓扑层级布图、四向 `rankdir`、重心排序、端口到端口箭头、正交障碍绕路、曲线/直线模式、外侧回流、分支/合流/废料几何；
- 节点边界/重叠、实际文字像素边界、节点标签适配、默认文字 4.5:1 对比、跳过边检查；边交叉/节点相交保留非致命警告供预览复核；
- 真实 SVG 文本/层、PNG 解码/非空/尺寸、PDF 打开/页信息/嵌入字体/首页重渲染；固定 SVG ID 盐并去除可变日期，回归比较跨进程三种导出 SHA-256；
- 外部 SVG 原子编辑、非目标保留和转换尝试记录；有效栅格 PDF 与可编辑 SVG 并存时明确记录 raster-only 警告而不过度降级；
- 缺 spec、缺材料、quote 失败、导出不完整、无法判断分别形成诚实状态。

### 限制

- 不自动判断实验方案合理性，不把结构检查当科学审查。
- 复杂拓扑仍可能需要显式坐标、人工可读性调整或拆图；A* 是确定性启发式路由，不保证任意图全局无交叉。直线/曲线模式可能留下警告，必须看实际预览。
- 新建图导出字节稳定性以同一运行环境、工具与字体版本为边界，不承诺跨平台哈希一致；外部 SVG 转换器只记录实际哈希，不保证字节稳定。运行耗时和完成时间等非图稿元数据本来就会变化。
- 公开方法资料仅按 `REFERENCES.md` 记录的搜索摘要应用；原页全文抓取失败，不声称全文审阅或完整 WCAG/期刊认证。
- 外部 SVG 的转换质量取决于运行时渲染器；某些 ImageMagick PDF 是栅格 PDF。编辑模式下，如果 PDF 可打开、重渲染非空且可编辑 SVG 另附，无字体对象会作为 raster-only 限制记录而不是误判 partial；含实际未嵌入字体、打不开或空白仍失败。新建矢量图仍要求字体嵌入。
- SVG 编辑器不支持隐式任意增删子树、嵌套多文本整体重写或 Office 保真编辑。
- 不做未声明的数据拟合、单位换算、统计推断或图间比较。

## 8. 合成回归与维护

```bash
python3 -m unittest discover -s tests -v
```

测试在临时目录生成自己的文本、CSV、PDF 和 SVG，使用真实子进程调用 `run`，覆盖：新建装置、复杂路线、命名端口障碍绕行与外侧回流、四向布局语义中的 TB 实跑、曲线/正交/直线导出、长标签不截断、文字对比度、交叉警告不降级、跨进程布局及 SVG/PNG/PDF 字节稳定、CSV/PDF 证据、数值错配、错误端口、来源不符、SVG 精确编辑与原子回滚、契约缺字段、缺 spec 失败、unjudgeable，以及实际 SVG/PNG/PDF 检查。

修改脚本后至少：

1. 编译并运行全部合成回归；
2. 实际打开装置与复杂路线 PNG，检查方向、遮挡、回流、里程碑和图例；
3. 检查 `export_checks.json` 中 PDF 字体和重渲染结果，而非只看文件大小；
4. 确认 `result.json` 契约键来自测试 case，不包含虚构分数或正式案例结论；
5. 保持资源数量/大小符合 Harbor 限制，不加入二进制模板、缓存或个人路径。
