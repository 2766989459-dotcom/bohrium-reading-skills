# 生物机制与通路图 Skill：4.0 实现说明

## 本版范围

本版把来源绑定和实际 supplied SVG 编辑纳入同一案例流水线，同时保留既有 pathway 语义、动态图例、数据色标、分层 SVG 和契约字段处理。

### 实际 SVG 保留式编辑

- `edit` 现在读取 `mode: "edit"` 规格中的真实 `source_svg`，不再把修改 JSON 规格当作源图编辑。
- 支持 `set_text`、`set_attribute`、`set_style`、`move`；所有操作按唯一 XML ID 定位，要求原因、已核验来源和 expected-old 保护。
- 可声明 supplied SVG 的 SHA-256；默认任一操作失败即全量回滚，不发布半成品 SVG 或派生导出。
- 成功前后比较所有直接 XML 节点的 tag、属性、文本与 tail，并检查 ID 集合不变；非目标变化会阻止成功。
- `changes.json` 保存逐项 old/new、理由、来源绑定和保留检查。
- PNG/PDF 由编辑后的 SVG 实际转换，记录每种转换器的尝试，不以重新生成另一张图代替。

### 可解析的来源绑定

- `source` 引用注册 ID，注册项必须解析到输入根目录内的真实 text/CSV/JSON/PDF。
- 记录实际文件哈希、字节数、逐字引文和适用的行号、CSV 行、JSON pointer 或 PDF 页码。
- 明确区分 `verified`、`unverified`、`missing`；未注册 ID 也属于 missing。
- 数值编码额外检查显示值与单位是否出现在自己的已核验引文中。
- `import-data` 同时产生行级编码和可验证来源记录，避免只给表名或任意标签。
- 校验和 mapping 均声明：来源与结构检查不证明科学正确性。

### 案例闭环与视觉复核

- `run` 自动识别生成/编辑模式，输出 spec、mapping、validate、render/export reports、source manifest、changes 和 result。
- `result.json` 保留 `case_id` 与全部 `output_contract` 字段；无法自动映射的字段保持空值并明确列出。
- 输入错误、来源缺口、编辑回滚、转换失败和缺复核分别形成诚实状态与限制，不抹去已存在的部分产物。
- 新增可选 SVG/PDF 哈希及必需 PNG 哈希的视觉复核记录。当前导出哈希不匹配、复核项不全或未提供复核时，不返回 `success`。
- 哈希门控只绑定被查看的版本，不把视觉复核或结构通过包装成科学证明。

## 验证方法

`tests/test_pathway_workbench.py` 使用临时创建的合成材料，直接调用模块并测试 CLI 失败路径。测试包括：

- 实际 text、CSV、JSON 和 PDF 来源解析；
- CSV/JSON 数值及单位绑定；
- 新图 SVG/PNG/PDF 渲染与解码、PDF 打开/字体/栅格检查；
- 完整契约保留、缺失字段和来源三态；
- 实际 supplied SVG 的文本/样式修改、非目标内容不变和 PNG/PDF 再导出；
- 多操作中旧值不匹配后的原子回滚；
- 匹配及过期视觉复核哈希的状态门控；
- 非法输入仍写失败结果。

运行命令：

```bash
python3 tests/test_pathway_workbench.py
```

这些是软件回归测试，不是正式案例、预生成答案或科学正确性证明。

## 已知边界

- 既有 SVG 的派生导出依赖 CairoSVG、Inkscape、rsvg-convert 或 ImageMagick；不存在可用转换器时只能诚实交付部分结果。
- 完整 PDF 检查依赖相应 Poppler 工具；缺工具不会被记为完整通过。
- XML 保留检查比较结构内容，不保证序列化后的字节格式不变。
- 保留式编辑不隐式处理复杂节点增删、嵌套文本或路径化文字。
- 密集通路仍需模型提供布局约束或拆图，最终科学语义仍需实际看图与来源对照。
