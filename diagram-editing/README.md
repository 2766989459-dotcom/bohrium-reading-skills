# weekly-skill：科研示意图生成与编辑

`diagram-workbench 2.0` 将实际科研材料转换为**可追溯、分层可编辑、真实导出并检查的 SVG/PNG/PDF**，也可对已有 SVG 做旧值保护、原子回滚的源保留编辑。它不是文生图包装器：模型负责阅读全文和科学判断，脚本负责可重复的证据绑定、关系图语法、布局、数据映射、编辑与检查。

## 文件

| 文件 | 作用 |
|-|-|
| `SKILL.md` | Agent 执行契约、完整规格、主命令、科学/视觉复核与异常处理 |
| `scripts/diagram_workbench.py` | 自包含 Python 工作台：`run/scaffold/validate/map/render/edit/check-exports` |
| `tests/test_workbench.py` | 明确标注为非正式的合成子进程回归，包含真实渲染和像素检查 |
| `SUBMISSION.md` | 本次实质修改、实际验证和阻塞说明 |
| `GITHUB_URL.txt` | 原有仓库链接；本次未上传或重新宣称验证 |

全部 Skill 资源均为 UTF-8 文本；运行产生的 SVG/PNG/PDF 不属于预置答案。

## 方法

### 1. 来源不是任意字符串

每个 `sources` 项解析 `/input` 内真实文件并计算 SHA-256。支持：

- UTF-8 文本/Markdown/SVG；
- CSV 与可选一基行范围；
- JSON 与可选 JSON Pointer；
- 实际 PDF 页抽取（`pypdf` 或 `pdftotext`）与一基页码；
- 可选版本哈希。

quote 只做空白规范化后逐字匹配。对象名、组名、注释、编辑后文字以及数据值、单位、类别都要在自己的证据 quote 中出现。`mapping.json` 将每个图面对象连回实际页/行和文件哈希。

### 2. 显式科学图语法

- `from` 是作用者/上游，`to` 是靶点/下游；无含糊 `backward`。
- activation/catalysis/transport 等为靶端箭头；inhibition 为靶端 T 形；binding 为无方向线。
- 相互调控拆成两个有来源的关系；只有明确双向 flow/transport 可用双箭头。
- `groups[].contains` 表示包含，支持 `parent` 嵌套；包含不再伪装成有向边。
- 对象 kind、实际关系和数据类别共用同一渲染映射自动生成图例。

这些检查帮助发现声明矛盾，但不替代模型判断原文是否真的支持所选谓词。

### 3. 真正可编辑与可继续维护

新生成 SVG 保留真实 `<text>`、稳定 id、语义图层，以及 `relation--ID` 的 `data-from/data-to/data-relation-type/data-direction`。实体、关系、组、注释、图例可分别编辑。标签只换行不静默截断。

数据改动能通过修改 source-bound spec 并重跑同步更新；图例不是独立手画清单。

已有 SVG 支持：

- `set_text`：旧文字前置条件；
- `set_attribute` / `set_style`：目标属性/CSS 编辑；
- `move`：显式位移，不伪装成自动重连；
- `set_relation_type`：对本工具生成的语义 SVG 切换箭头/T 形/无方向线。

默认所有操作原子执行；失败回滚。保存后比较元素/id 和非目标 XML 指纹，记录源/输出哈希。隐藏关系符号还对实际路径设置 `fill/stroke:none`，避免宽松 SVG 转换器在 PNG 中“复活”箭头。

### 4. 布局和真实导出检查

自动布局按有向拓扑分层，支持显式坐标、归一化坐标、自动扩展、feedback 曲线。硬检查包括：

- 节点越界、节点重叠、完整标签溢出；
- 实测文字像素框越界或互相遮挡；
- 组边界是否包住声明成员；
- 关系是否漏画、穿过无关节点或与其他非关联边交叉；
- PNG 非白内容是否碰到画布边缘。

导出检查不是 `savefig` 成功就算合格：

- **SVG**：实际 XML 解析、唯一 id、文本清单、语义图层和关系元数据；
- **PNG**：真实解码、像素尺寸、DPI、非空、颜色通道和裁边；
- **PDF**：`pdfinfo` 打开和页尺寸、`pdffonts` 实际嵌入字体、`pdftoppm` 重渲染首页后再次检查像素非空。

## 依赖

必需：

- Python 3.9+
- Matplotlib
- Pillow

来源/检查工具：

- `pypdf` 或 `pdftotext`：实际 PDF 文字；
- Poppler `pdfinfo`、`pdffonts`、`pdftoppm`：完整 PDF 检查；
- 外部 SVG 导出：CairoSVG、Inkscape 或 rsvg-convert 优先，ImageMagick 为实际回退。

无需网络。缺依赖时结果说明检查不完整，不伪造软件状态。新建图按实际字符选择字体，记录字体路径、回退和缺字；SVG 使用所选字体的真实 family 名称，PDF 嵌入 TrueType。

## 每案例一次完整调用

模型阅读实际材料并写好 `/app/work/diagram_spec.json` 后：

```bash
python3 /skills/weekly-skill/scripts/diagram_workbench.py run \
  --case /input/case.json \
  --task /input/task.md \
  --spec /app/work/diagram_spec.json \
  --input-root /input \
  --work-dir /app/work \
  --out-dir /app/output
```

检出目录运行时把脚本路径换成 `scripts/diagram_workbench.py`。退出码：`0 success`、`3 partial`、`4 unjudgeable`、`2 failed`。

`result.json` 含实际 `case_id`、原始 `output_contract` 所有顶层字段、主结果、来源、不确定性、变化和检查。特有契约字段通过 `contract_values` 提供；未映射字段为 `null` 并明确列出，不会静默遗漏。

主要产物：`figure.svg/png/pdf`、`figure_spec.json`、`mapping.json`、`source_manifest.json`、`validation.json`、`render_report.json`、`export_checks.json`、`changes.json` 和 `result.json`。

## 最小合成运行（非正式案例）

仓库测试自造一个“Kinase A → Protein B ⊣ Process C”的虚拟关系及 `5 nM` 虚拟标注，仅用于验证软件，不表示科研事实或正式答案：

```bash
python3 -m unittest discover -s weekly-skill/tests -v
```

测试会创建临时 `/input`、`case.json/task.md`、spec 和真实来源文件，通过命令行执行工作台，并检查：

- 完整契约、真实 SVG/PNG/PDF 和重复运行布局稳定；
- 激活、抑制、无向 binding、feedback、包含边界、子图编号和图例；
- CSV 行与 PDF 页 quote、数值/单位/类别和版本哈希；
- 无来源标签、错误方向、contains 误用、数据/图例不符；
- 节点重叠、边交叉、损坏 PNG；
- 文本/样式/移动/关系符号编辑、非目标保留、原子回滚及编辑后实际像素；
- 缺失规格、特有契约字段与不可判断状态。

保留某个测试的临时产物以人工查看：

```bash
DIAGRAM_WORKBENCH_KEEP=1 python3 -m unittest discover -s weekly-skill/tests -k complex_group -v
```

随后打开测试打印路径下的 `output/figure.png` 和 `work/figure_pdf_rendercheck.png`。

## 维护与限制

修改脚本后至少执行：

```bash
python3 -m py_compile weekly-skill/scripts/diagram_workbench.py
python3 -m unittest discover -s weekly-skill/tests -v
```

并实际打开新生成图、PDF 重渲染图和编辑图，不能只依赖单元测试。

已知边界：复杂拓扑可能需要显式坐标或拆图；纯扫描图缺少可验证文本层时必须保留不确定性；任意外部 SVG 不保证可编辑文字或语义关系组；`move` 不重连关系；外部 SVG 的向量 PDF 和字体嵌入取决于转换器，栅格 PDF 会得到诚实的 `partial`。科学正确性最终由模型/人工对原文和实际图面复核，不能由技术通过状态推出。
