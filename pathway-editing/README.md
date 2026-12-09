# weekly-skill：来源绑定的生物机制与通路图 Skill（4.0）

将实际机制文本、论文 PDF、CSV/JSON 数据或既有 SVG 转为可编辑、可导出、可审计的 pathway 交付。科学实体、关系、方向与区室由模型阅读真实材料后声明；工具只验证来源锚点、规格、XML 保留和导出，不代替科学评审。

## 文件

| 文件 | 作用 |
|-|-|
| `SKILL.md` | 完整运行契约、生成/编辑流程、视觉复核、状态和异常处理 |
| `scripts/pathway_workbench.py` | `scaffold/render/validate/map/edit/import-data/check-exports/run` |
| `tests/test_pathway_workbench.py` | 合成回归；不包含正式案例、预置答案或平台记录 |
| `SUBMISSION.md` | 本版实现范围、验证方法与限制 |
| `GITHUB_URL.txt` | 提交目录原有的公开链接配置 |

所有随 Skill 提供的资源均为 UTF-8 文本。运行时才生成 SVG/PNG/PDF 等案例产物。

## 核心接口

### 1. 来源注册与验证

每个科学元素或编辑操作以 `source: "S1"` 引用注册表。注册项解析实际 text/CSV/JSON/PDF 文件，并记录：

- 实际路径、字节数和 SHA-256；声明哈希不符会失败；
- 逐字 `quote`，以及适用的 PDF `page`、文本 `locator.lines/row` 或 `json_pointer`；
- `verified`、`unverified`、`missing` 三态及错误原因。

未注册的引用按 `missing` 处理。`mapping.json` 把绑定逐项附到实体、关系、区室、数据编码或编辑操作上。来源匹配仅证明文字存在于指定实际来源范围，不证明模型选对了实体或边。

### 2. 新图生成

```bash
python3 scripts/pathway_workbench.py scaffold --mode generate --out pathway_spec.json
python3 scripts/pathway_workbench.py validate pathway_spec.json --input-root /input --out validate.json
python3 scripts/pathway_workbench.py render pathway_spec.json --input-root /input --out-prefix work/pathway
```

规格保留基因/蛋白/复合物/家族/细胞类型、alias/species、区室、关系类型、方向和证据强度。渲染包含有向/反向/双向边、T 形抑制端、修饰标签、反馈弧、动态图例、viridis 数据色阶和单位。SVG 使用真实文本及带唯一 ID 的语义图层。

### 3. 源数据导入

```bash
python3 scripts/pathway_workbench.py import-data /input/values.csv \
  --entity-column entity --value-column value --unit-column unit \
  --metric abundance --source TABLE --out imported.json
```

将输出的 `data_encoding` 与 `sources` 合并进规格。每个观察值带独立行号或 JSON pointer、引文和文件哈希；显示值及单位还会与自己的已核验引文比对。缺少观察值、单位或有限数值时不补造。

### 4. 实际 SVG 的保留式编辑

```bash
python3 scripts/pathway_workbench.py scaffold --mode edit --out edit_spec.json
python3 scripts/pathway_workbench.py edit edit_spec.json --input-root /input \
  --out-prefix work/edited/pathway --report work/edited/edit_report.json
```

`source_svg` 必须解析到输入根目录内的实际 SVG。`set_text`、`set_attribute`、`set_style` 要求精确 `expected` 旧值；`move` 要求 `expected_transform`。每项有 `reason` 和已核验来源，新文本/属性/样式值须出现在来源引文中。

默认原子执行：任一操作失败就不发布编辑文件，原 SVG 不变。成功后比较所有 XML 节点，确保仅显式目标改变且 ID 全保留；逐项记录 old/new、原因和来源绑定。PNG/PDF 从编辑后的实际 SVG 转换，并记录转换器和失败原因。

### 5. 视觉复核与完整案例运行

先实际查看当前 PNG，并记录其 SHA-256：

```json
{
  "passed": true,
  "reviewer": "native model",
  "reviewed_png_sha256": "<current pathway.png SHA-256>",
  "checks": {
    "entities_and_relations": true,
    "direction_and_compartments": true,
    "legend_and_data": true,
    "labels_and_overlap": true
  }
}
```

然后运行：

```bash
python3 scripts/pathway_workbench.py run pathway_spec.json \
  --case /input/case.json --task /input/task.md --input-root /input \
  --work-dir /app/work --out-dir /app/output --visual-review visual_review.json
```

生成与编辑共用该闭环。`result.json` 保留 `case_id` 和每个 `output_contract` 字段；案例特有值来自 `result_fields`。缺失字段保持 `null` 并进入覆盖报告，不用占位文本冒充结果。

`success` 还要求结构/来源通过、SVG/PNG/PDF 实际检查通过、视觉复核哈希匹配。缺少复核、来源未核验或导出不完整时为 `partial`；原子回滚且无 SVG 时为 `failed`；材料无法支持可辩护图稿时可显式标为 `unjudgeable`。

## 依赖

- Python 3.8+、matplotlib。
- Pillow 用于 PNG 解码和非空像素检查。
- `pypdf` 或 `pdftotext` 用于 PDF 来源提取。
- `pdfinfo`、`pdffonts`、`pdftoppm` 用于 PDF 打开、字体和栅格化检查；完整通过需要这些检查实际执行并通过。无字体资源会标为可能 raster/path-only，不声称 PDF 文本可编辑。
- 既有 SVG 转换支持 CairoSVG、Inkscape、rsvg-convert、ImageMagick；运行环境至少需要其中一种才能完成这两种派生导出。

无需网络服务、个人绝对路径或预生成图稿。所有路径通过命令参数指定。

## 合成回归

```bash
python3 tests/test_pathway_workbench.py
```

测试动态创建临时材料，覆盖：

1. text/CSV/JSON/PDF 的实际引文、定位、指针与哈希绑定；
2. CSV/JSON 观察值导入，以及值/单位来源检查；
3. 新生成图的真实 SVG/PNG/PDF、完整契约字段和三态来源状态；
4. supplied SVG 的文本与样式编辑、非目标保留、变更历史及实际 PNG/PDF 转换；
5. 第二操作旧值不匹配时的全量回滚和源文件不变；
6. 缺失/未注册来源、陈旧视觉复核哈希及输入 JSON 错误的诚实状态。

测试只证明软件行为，不构成科学内容或正式案例结论。

## 限制与维护

- 布局为确定性区室/秩布局，密集网络仍可能需要显式坐标或拆图。
- 保留式编辑不支持隐式增删节点、嵌套文本猜测或路径化文字转文本；这些情形须说明并选择合适流程。
- 导出检查依赖运行时工具，缺工具不会被写成通过。
- 视觉复核哈希绑定版本，不自动判断科学正确性。
- 修改渲染、来源或编辑逻辑时，应同步更新规格说明并运行完整合成回归。
