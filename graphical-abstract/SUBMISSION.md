# SUBMISSION：abstract-workbench 3.0

## 范围

本次是对既有“制作可编辑的科研图形摘要”Skill 的实质性重构，不是提示词换写。实现复用了已验证的逐字来源绑定、guarded atomic SVG edit、真实导出检查和契约组装模式，并针对图形摘要新增中心信息—结果—结论证据链与内容驱动四阶段布局。

未生成正式固定案例答案、白板或平台成绩，未执行平台提交或 GitHub 上传；`raw-messages.jsonl` 未修改，`GITHUB_URL.txt` 保持原记录。

## 针对原实现的具体缺口

1. **来源只是非空字符串**：原校验不读取实际文件，无法验证 quote、页码、行号、JSON pointer 或版本哈希。
2. **缺少中心信息证据链**：原四面板只检查 role 名称，没有研究问题、results finding、conclusion 支持与中心信息之间的语义约束。
3. **没有案例级闭环**：原 `scaffold/render/validate/map` 不读取实际 case/task，也不生成含全部原始 `output_contract` 字段的 result。
4. **布局过弱**：原 2×2 等距实体和 `wrap=True` 不能发现文字/实体重叠、标签溢出、不可读字号或跳过关系。
5. **数据编码不完整**：原实现把不同数值放入同一 viridis 映射，未检查组内指标/单位一致性、显式 domain、finding—data 链接或值是否在自己的 quote 中；length/area/brightness 仅有声明而没有真实图面效果。
6. **没有来源保留编辑**：不能对 supplied SVG 做 old-value 保护、原子回滚、非目标 XML 保留和实际再导出。
7. **导出检查停留在配置声明**：原实现主要凭 `savefig` 和 rcParams 声称 PNG/PDF/字体合格，没有 SVG XML、PNG 像素或 PDF 打开/字体/重渲染检查。
8. **没有实际看图门控与诚实状态**：缺复核、科学不可判断、契约 null、编辑回滚和软件失败不能可靠区分。

## 本版实现

### 中心信息与叙事语义

- 新增强制 `research_question` 和 `central_message`，中心信息必须引用 results 中的 findings，并纳入 conclusion 的 `supported_by` 证据链。
- 四面板固定为 inputs→methods→results→conclusion；研究问题高亮，中心信息单独置于全宽横幅。
- methods 必须有实际步骤/方法实体，results 必须有 source-bound finding，findings 不得错放到其他面板。
- 科学主旨、转述、方向和结论强度仍由模型判断；脚本明确不把 quote 匹配或导出通过当作科学证明。

### 可核验来源与真实数据

- 注册来源解析 `/input` 内真实 text/CSV/JSON/PDF，记录 SHA-256、字节数、逐字 quote、页/行/JSON pointer 与 verified/unverified/missing 三态。
- 支持 figure03 一类 PNG/JPEG/TIFF/WebP 视觉证据：核验真实图像和可选区域，另存模型 observation，并明确“图像/区域核验不证明生物学解释”。数值图表不能从该路径补造。
- 每个问题、中心信息、面板、实体、关系、finding、数据编码和编辑操作均进入 mapping。
- color/length/area/brightness/label 均有实际渲染；自动生成关系与数据图例。值和单位必须在自己的已验证 quote 中，同组不能混通道/指标/单位/色阶，显式 domain 不得裁掉源值。

### 可编辑、可读、可复跑布局

- 默认横向 16×9 单页，四阶段有固定阅读箭头；长文本按宽度换行，按实际内容纵向扩展。
- SVG 保留真实 `<text>`、唯一稳定 ID 和 panel/entity/relation/finding/central/legend/data/title 语义层。
- 测量真实文字像素 bbox，检查文字重叠、实体重叠、标签适配、画布溢出、最小 7.5 pt 字号、跳过关系和数据裁切；不通过静默省略或极小字体隐藏问题。
- 同一 spec 的结构、坐标和导出尺寸可复现；可选面板归一化实体坐标也有边界/重叠检查。

### 来源保留 SVG 编辑

- `edit` 直接读取实际 supplied SVG，支持 `set_text/set_attribute/set_style/move`。
- 每项操作要求唯一 XML ID、reason、已核验来源和 expected-old guard；新文本/属性/样式值必须受自己的 quote 支持。
- 默认任一失败全量回滚，不发布半成品 SVG/PNG/PDF，源文件不变。
- 成功后比较所有 XML 节点的 tag、属性、text、tail 与 ID 集合，逐项记录 old/new、来源和保留范围；PNG/PDF 由编辑后的实际 SVG 转换。

### 一键案例闭环与真实检查

`run` 统一完成 case/task/spec 快照、输入清单与哈希、来源绑定、叙事/关系/数据校验、mapping、渲染或编辑、导出检查、changes 和 result。所有原始 `output_contract` 键始终保留；未映射及 null 必需值单独列出，不能伪装成完整结果。

- SVG：XML 可解析、ID 唯一、真实文本、所需语义图层。
- PNG：真实解码、非空像素、DPI 元数据和声明画布尺寸。
- PDF：`pdfinfo` 打开、`pdffonts` 实际字体检查、`pdftoppm` 首页重渲染后再检查非空；新建图要求嵌入字体和 glyph 覆盖通过。
- 视觉复核：必须实际打开 PNG，复核记录绑定当前 PNG 哈希；可选 SVG/PDF 哈希也会核对。缺失、项不全或哈希过期最多 `partial`。
- 状态区分 `success/partial/failed/unjudgeable`，退出码为 0/3/2/4。

## 文档与资源

- `SKILL.md`：完整 Agent 执行约束、来源/图像证据、中心信息、数据、布局、编辑、主命令、视觉复核与异常。
- `README.md`：可独立运行的合成最小示例、schema、输出、依赖、限制和维护。
- `tests/test_abstract_workbench.py`：动态创建合成材料并运行真实回归，不含正式案例内容。
- 全部随 Skill 提交资源为 UTF-8 文本；测试图稿只在临时运行目录生成。

## 实际验证

开发沙箱执行：

```bash
python3 -m py_compile weekly-skill/scripts/abstract_workbench.py weekly-skill/tests/test_abstract_workbench.py
python3 -m unittest discover -s weekly-skill/tests -v
```

最终 **11 项合成回归全部通过**，覆盖：

1. 完整生成流水线、全部契约字段、真实 SVG/PNG/PDF、重复布局稳定及 success 复核门控；
2. 中心信息/结论必须连接 results findings，研究问题不可缺；
3. 数值与单位自身 quote 绑定、数据组混单位/通道拒绝；
4. color/length 主流程及 area/brightness/label 专项真实 SVG 标记和导出检查；
5. missing/unverified 来源和未映射契约字段的诚实 partial；
6. 显式重叠坐标的实际检测；
7. 真实 PDF 创建后重新抽取 quote，不依赖预抽取答案层；
8. 真实图像字节和归一化区域核验，越界区域拒绝；
9. supplied SVG 文本/样式/位置编辑、非目标保留及实际 PNG/PDF 再导出；
10. 第二操作旧值不符时原子回滚且失败结果契约键完整；
11. 缺 spec 的 failed 与材料不可判断的 unjudgeable 分离，另含陈旧视觉哈希拒绝。

还实际执行了 `README.md` 的合成最小案例，并打开检查：

- `/tmp/abstract-synthetic-demo/output/abstract.png`；
- `/tmp/abstract-synthetic-demo/work/abstract_pdf_rendercheck.png`。

目视看到单一中心信息、清晰 inputs→methods→results→conclusion 主线、source 标签、关系箭头、实体和 finding 上的 2.5 fold 数值与 single-value 色标；未见裁切或文字碰撞。写入对当前字节的真实复核记录后，同一 `run` 接口返回 `success`。该例 PNG 为 1920×1080，DPI 元数据与声明一致；9 个契约字段均有效填充，4 个来源均 verified；PDF 页尺寸匹配、可打开、首页重渲染非空且字体实际嵌入。此结果仅是合成软件验证，不是正式案例结论或科学认证。

## 诚实边界与阻塞

- 无法访问组织方隐藏案例、白板和内部评分分档；未运行 DeepSeek Harness，未作平台质量/增益或新分数声明。
- 本次未上传 GitHub、未提交平台，也未重新验证既有公开链接。
- 当前沙箱没有 CairoSVG/Inkscape/rsvg-convert；supplied SVG 编辑回归使用实际 ImageMagick 转换。其 PDF 为无字体对象的 raster/path-only PDF，记录会明确说明；可编辑主源仍是 SVG。ImageMagick PDF 字节可随转换时间变化，因此测试仅用 PNG+SVG 绑定该复核，PDF 仍执行真实打开和重渲染检查。
- 完整导出检查依赖 Matplotlib、Pillow 和 Poppler；缺工具时结果会说明验证不完整，不伪造通过。
- 不保证 Office/PPTX 保真原位编辑，不支持任意嵌套 SVG 子树隐式增删；复杂空间机制和密集图表仍可能需要模型显式坐标、删减或拆图。
- 所有科学关系、主旨与结论仍须模型对实际原材料和图稿作最终判断；结构、来源、导出和哈希门控不构成科学正确性的自动证明。
