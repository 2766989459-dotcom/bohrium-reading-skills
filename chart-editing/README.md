# weekly-skill：科研数据图表生成与编辑

`chart-workbench/2.0` 将实际科研表格变成**数值可回溯、图元可测量、SVG 可继续编辑、PNG/PDF 可真实检查**的图稿。模型负责选择变量与科研语义，脚本负责读取 CSV/JSON、绘图、核查和交付；不靠一段“请认真绘图”的提示词代替执行。

本目录不含正式案例、白板、预生成正式答案或平台成绩。下面数据均为**合成接口示例**。

## 1. 文件

| 文件 | 作用 |
|-|-|
| `SKILL.md` | Agent 执行指令、schema、主命令、异常和最终科学复核 |
| `scripts/chart_workbench.py` | 自包含运行工具；无网络和个人路径依赖 |
| `tests/test_workbench.py` | 合成数据上的真实子进程回归及数值/导出断言 |
| `README.md` | 独立使用说明、最小示例、依赖、输出与限制 |
| `SUBMISSION.md` | 本次改动、实际验证范围和诚实边界 |
| `GITHUB_URL.txt` | 既有链接记录；本次修改未上传或重新声明链接有效性 |

## 2. 相对分散绘图命令的工作流

模型写好规格后，每案例只需一次 `run`：

```text
实际 case/task/材料
  → 全部输入 SHA-256 与真实 CSV/JSON 单元格解析
  → 文字证据 quote/页码/行号/版本核验
  → 图型、形状、误差、样本量、单位、图例、颜色和 scale 检查
  → 用源单元格绘图（规格中的复制值不是权威）
  → 实际 artist 的柱高/点坐标/误差端点/色值/箱线汇总核查
  → 可编辑 SVG + PNG + PDF
  → SVG XML / PNG 像素 / PDF 字体与重渲染检查
  → 全部原始 output_contract 字段 + result.json
```

状态为 `0 success / 3 partial / 4 unjudgeable / 2 failed`。即使失败也尽量保留可读 `result.json` 和已生成 SVG；不会把导出通过写成科学正确。

## 3. 依赖

| 能力 | 工具 |
|-|-|
| JSON、CSV、来源、映射、结构检查 | Python 3.8+ 标准库 |
| 新建 SVG/PNG/PDF | Matplotlib、NumPy |
| PNG 像素、DPI、RGB/RGBA 检查与转换 | Pillow |
| PDF 打开、页尺寸、嵌入字体、重渲染 | Poppler `pdfinfo`、`pdffonts`、`pdftoppm` |
| PDF 文字来源（如有） | `pypdf` 或 Poppler `pdftotext` |
| 外部 SVG 编辑后的 PNG/PDF | CairoSVG、Inkscape、rsvg-convert、ImageMagick 中至少一种；全部缺失时诚实 `partial` |

工具在案例中不联网安装依赖。Harbor 应使用 `environment/resources.yaml` 提供的 scientific-python 与系统工具；独立环境可用自己的虚拟环境安装 `matplotlib numpy pillow pypdf`，PDF 检查工具由操作系统的 Poppler 包提供。字体按实际字符选择并记录缺字；PDF 字体是否嵌入由 `pdffonts` 实测，而不是由 rcParams 推断。

本次实际回归环境：Python 3.12.4、Matplotlib 3.10.9、NumPy 2.3.2、Pillow 12.2.0、pypdf 6.10.2、Poppler 24.02.0。代码保持 Python 3.8+ 语法/标准库接口，但旧运行时仍需按所选 Matplotlib 版本的 Python 要求安装并重跑回归，不能把上述实测版本声明扩展到未测试环境。

## 4. 最小可运行示例（合成，非正式案例）

在 `weekly-skill` 目录执行：

```bash
D=/tmp/chart-workbench-synthetic-demo
mkdir -p "$D/input" "$D/work" "$D/output"
printf '%s\n' 'time,control_mean,control_sem' '0,1.0,0.1' '1,1.5,0.2' '2,2.5,0.1' > "$D/input/data.csv"
printf '%s\n' 'Synthetic example only: Time is in h, Response is in a.u. Error bars are SEM; n=3.' > "$D/input/methods.md"
printf '%s\n' 'Synthetic example only: create the declared chart at 200 dpi.' > "$D/input/task.md"
cat > "$D/input/case.json" <<'JSON'
{
  "case_id": "synthetic-chart-demo-not-official",
  "output_contract": {
    "editable_source": "editable SVG path",
    "export_files": "PNG and PDF paths",
    "evidence_sources": "source records and hashes",
    "data_mapping": "per-mark source mapping",
    "modification_record": "actual changes",
    "export_validation": "real export checks"
  }
}
JSON
cat > "$D/work/chart_spec.json" <<'JSON'
{
  "schema_version": "chart-workbench/2.0",
  "mode": "chart",
  "chart_type": "bar",
  "title": "Synthetic source-bound bar chart",
  "sources": [{
    "id": "M", "file": "methods.md",
    "quote": "Synthetic example only: Time is in h, Response is in a.u. Error bars are SEM; n=3."
  }],
  "category_source": {"file":"data.csv", "column":"time", "rows":"all"},
  "series": [{
    "id":"control", "name":"Control", "color":"#0072B2",
    "source":{"file":"data.csv", "column":"control_mean", "rows":"all"},
    "values":[1.0,1.5,2.5],
    "error_source":{"file":"data.csv", "column":"control_sem", "rows":"all"},
    "errors":[0.1,0.2,0.1], "error_type":"SEM", "evidence_source":"M"
  }],
  "sample_size":{"n":3, "evidence_source":"M"},
  "x_axis":{"label":"Time", "unit":"h", "scale":"linear", "evidence_source":"M"},
  "y_axis":{"label":"Response", "unit":"a.u.", "scale":"linear", "evidence_source":"M"},
  "legend":["Control"],
  "style":{"width":6.0,"height":4.0,"dpi":200,"png_color_mode":"RGB"}
}
JSON
python3 scripts/chart_workbench.py run \
  --case "$D/input/case.json" --task "$D/input/task.md" \
  --spec "$D/work/chart_spec.json" --input-root "$D/input" \
  --work-dir "$D/work" --out-dir "$D/output"
```

完整依赖可用且材料未改变时，命令生成真实 SVG/PNG/PDF。先读 `$D/output/result.json`，再打开 `chart.png` 和 `$D/work/chart_pdf_rendercheck.png`。`values/errors` 是可选的复制核对字段，删除后仍由源表格绘图；若故意改成与 CSV 不符，工具按 CSV 绘图并报告 `partial`。

## 5. 数据引用速查

### 5.1 记录定位

| 源 | 示例 | 含义 |
|-|-|-|
| CSV 列 | `{"file":"data.csv","column":"mean","rows":[1,2]}` | 表头后的第 1、2 条记录；映射另给实际物理行 |
| JSON 对象数组 | `{"file":"data.json","json_pointer":"/records","column":"mean","rows":"all"}` | `/records/0/mean` 等实际标量 |
| JSON 标量数组 | `{"file":"data.json","json_pointer":"/control","rows":"all"}` | `/control/0` 等实际标量 |
| JSON 列数组对象 | `{"file":"data.json","json_pointer":"","column":"control","rows":"all"}` | 根对象中的 `control` 数组 |

`rows` 支持整数、整数数组、`"1-3"` 和 `"all"`。不支持跨 `/input` 的路径逃逸、缺列、重复表头、不规则 CSV、空数值、NaN/Inf 或静默类型转换。原始 token、解析值、文件哈希、列、记录和定位都进入映射。

### 5.2 图型字段

| 图型 | 必要数据字段 | 实测图元 |
|-|-|-|
| `bar` | `category_source`、各系列 `source` | 每根柱的中心/高度/零基线；有误差时上下端 |
| `line` | 同上 | 每个顶点的真实 x/y；有误差时上下端 |
| `scatter` | 各系列 `x_source/y_source` | 每个 offset 的 x/y；可选数值色数组和 RGBA |
| `boxplot` | `distributions[].source` | Q1、中位数、Q3；全部原始观测反向定位 |
| `heatmap` | `matrix_source.columns/rows`、`row_label_source` | 每格位置和按实际 cmap/norm 计算的 RGBA |

对称误差用 `error_source`；非对称误差用 `lower_error_source/upper_error_source`。误差必须非负、长度一致、声明 `error_type`，并提供有证据的 `sample_size.n`。脚本不根据“常见做法”推断 SEM/SD/CI。

### 5.3 轴、色阶、图例与样式

- `x_axis/y_axis`: `label/unit/scale/min/max/evidence_source`；`scale=linear|log|symlog`。
- `color_scale`: `label/unit/cmap/scale/vmin/vmax/evidence_source`，用于热图或散点 `color_source`。
- 图例列表与系列名称、数量和顺序一致；实际 artist 颜色与声明 RGB 核查。
- 多系列同色时必须给不同 marker/linestyle；默认调色板为固定 Okabe–Ito 序列。
- `style.width/height` 为英寸，`dpi` 控制实际 PNG 像素；`png_color_mode=RGB|RGBA`，透明背景必须为 RGBA。
- 长 x 刻度默认自动旋转；实际文字边界和相邻刻度重叠进入验证。

## 6. 映射和独立复核

`mapping.json` 同时支持两个方向：

- `marks[]`：图元 key、稳定 SVG ID、vertex/cell、显示值、源文件/哈希/列/记录、原始 token，以及 `numeric_checks`。
- `reverse_source_index`：从 `文件|JSON Pointer` 或 `文件|record+column` 找回图元 key。

`data_to_mark_verified` 只有在实际 artist 的原生数据坐标或颜色核查通过后才为真。`provided_value_fidelity` 专门发现“规格复制的数字与真实单元格不符”；`data_to_mark_verification` 则发现“源值读对了，但图元画错了”。两者不能互相替代。

`source_manifest.json` 保存全部实际输入清单；`resolved_data.json` 保存真正用于绘图的值；`render_report.json` 保存实际 axis scale、legend、字体、文字边界、导出尝试与每次测量。

## 7. SVG 编辑保证与限制

`mode=edit` 支持：

| op | 行为 |
|-|-|
| `set_text` | 修改唯一非嵌套 text/tspan 叶子，支持 expected 旧值 |
| `set_attribute` | 修改非 href、非数值几何属性 |
| `set_style` | 保留其他 CSS 声明并修改一项 |
| `move` | 在原 transform 后追加平移 |

`atomic:true` 时任一失败全部回滚。`render_report.json` 记录实际操作、源/输出哈希、ID 保留和非目标 XML 直接内容指纹。保证的是除显式目标外的 XML 内容保留，不是字节级不变。

柱高、点位置、矩阵值等数值改变必须回到 `chart` 模式重新绑定数据，不能用 `set_attribute` 改 `d/width/height/x/y/points` 后声称完成源数据编辑。Office/PPTX 原位编辑、任意嵌套子树增删不在当前能力内。

## 8. 输出与状态

标准输出：`chart.svg`、`chart.png`、`chart.pdf`、`chart_spec.json`、`resolved_data.json`、`mapping.json`、`validation.json`、`render_report.json`、`export_checks.json`、`source_manifest.json`、`changes.json`、`result.json`。

- `success`：必要数据/标注/逐图元检查通过，SVG/PNG/PDF 真实检查完整通过，契约无未映射字段，且无 `blocking_uncertainty`。
- `partial`：有可编辑主图但仍有数据复制不符、来源/标注问题、布局/导出检查失败或契约缺字段；限制逐项列出。
- `failed`：无法读取必要输入、无法解析源数据/形状/log 域，或渲染前没有主结果。
- `unjudgeable`：模型判断科学材料不足/冲突，原因与软件错误分开。

`result.json` 的 `output_contract_coverage` 记录自动字段、模型提供字段和未映射字段。案例特有值放入 `contract_values`；不能用该字段覆盖计算得到的状态、来源、验证或导出证据。

## 9. 合成回归与维护

```bash
python3 -m py_compile scripts/chart_workbench.py
python3 -m unittest discover -s tests -v
```

测试在临时目录自行生成 CSV/JSON/SVG，使用真实子进程运行，覆盖：数值与误差几何、JSON Pointer、log scale、非对称误差、数值色、热图逐格矢量色值、箱线描述统计、CJK/长标签、复制值错配、缺列/空值、图例错配、证据不符、源保留编辑、原子回滚、契约缺字段、失败/不可判断以及 PNG 损坏重检。

修改后至少：

1. 运行全部测试和编译；
2. 实际打开新建柱状图、数值色散点图、热图以及 PDF 重渲染预览；
3. 检查 `mapping.json` 的失败项不是被总状态掩盖；
4. 检查 `export_checks.json` 的字体、像素和 PDF 预览，而非只看文件大小；
5. 保持资源不超过 Harbor 的 50 个 UTF-8 文本文件、单文件 500KB、总计 2MB、无符号链接限制。

## 10. 已知限制

- 当前是单面板图表工具；复杂多面板需拆图或扩展，不假装自动适配所有期刊版式。
- 科研变量选择、实体命名、误差/显著性语义与最终视觉审查仍需模型完成；确定性与导出检查不构成科学证明。
- 箱线图核查描述性 Q1/中位数/Q3，不判断分布、显著性方法或实验设计。
- 外部 SVG 的转换质量取决于运行时转换器；ImageMagick 可能生成无嵌入字体对象的栅格 PDF，此时保持 `partial`。
- 不支持 XLSX 直接读取、任意嵌套 SVG 子树编辑或 Office 保真编辑；遇到这些输入应说明并转换/扩展，不能假称完成。
