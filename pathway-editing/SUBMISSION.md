# 生物机制与通路图绘制 Skill：6.0 修订与验证说明

## 1. 基线、回滚与目标

本轮先保存原 `weekly-skill` v5 到 `../rollback-v5-before-v6/`，再从 `../playground-arm-v3.zip` 的 `skills/weekly-skill/` 精确恢复 v3 的 SKILL/README/SUBMISSION/GITHUB_URL 和脚本。zip 内 v3 脚本 SHA-256 为 `9009e27637a51e1cf6c1da8ca06a4f461286926d4d9f4681747d7d9398a79ad7`。随后只针对用户提供的只读审计实施 focused 6.0；v3 zip 没有真正的 v3 测试，因此测试文件全部重新编写。

实际历史分数完整记录：v1 Attempt151489 = 55.6667；v2 Attempt151700 = 65.3333；v3 Attempt152066 = **66.6667（最佳）**；v3 精确重交 = 60.3333 与 66.3333；v4 = 59.0；v5 = 61.0。v6 尚未提交，没有新分数。目标是 **aspirational 75，不作保证**；精确重交波动也提示不能把本地回归当作平台分数预测。

本轮没有网络或外部研究，`last30days` 设置仍 pending；没有上传/submit，没有编辑 `raw-messages.jsonl` 或其他原始日志。`GITHUB_URL.txt` 保持原公开链接。

## 2. 精确改动

### 2.1 当前运行与 output_contract

- `run` 改为在最终输出目录旁创建全新 `.pathway-stage-*` 空目录，所有 `_artifacts`、导出检查和状态判断只看该目录；完成后重基化报告中的路径并原子交换目录。发布异常会恢复旧目录。失败结果也在新 stage 生成，失败重跑后旧图不会留在新输出中。
- 单独 `render` 也在空 sibling stage 中生成整套 SVG/PNG/PDF/DOT；发布前暂存旧文件，任一移动失败则删除本次已发布件并恢复旧文件，避免半套新导出。
- malformed spec 的 CLI 异常通过独立 stage 写 `failed` result；case 可读取时保留其全部 output_contract 字段。
- 契约只自动映射确切标准键；删除按 `svg/source/output/...` 子串猜测任意自定义键的逻辑，自定义键必须来自 `result_fields`。
- 新增 `incomplete/missing_artifacts` 值感知覆盖：null、未映射、缺失当前产物和声明但不存在的文件均不完整；`all_fields_present` 不再被误当作值完整。
- run 对 success/partial/failed 分别返回 0/3/2；普通 render 的 disclosed partial 和 edit-svg 转换失败也返回非零。
- scaffold 删除虚假的 `visual_review.passed=false` 占位。未提供复核仍为 `not_provided`，显式提供的过期/失败复核才限制 success。

### 2.2 结构检查与布局

- 新增区室 ID 缺失/重复、order 非有限、实体引用未知区室检查。
- 在任何输出文件创建前检查画布宽高/DPI 有限且为正、DPI 整数、rank 有限非负、x/y 有限且在界内、rankdir/splines、source_policy 合法。
- 增加资源安全上限：100 英寸/边、1200 DPI、单轴 32768 像素、总计 1 亿像素；非法值不会传入 Matplotlib 分配。
- 非法 `source_policy` 现在抛错，不再静默按 advisory；失败 run 的结果中如实标 `invalid`。
- 仅保留 missing legend 的矛盾放宽：renderer 自动从真实关系补项；实体/关系/区室/数据科学结构错误仍硬失败。

### 2.3 图形语义与预览可读性

- 抑制不再使用可能被误读为箭头/方括号的样式；以实线段加垂直端线绘制真正 T 端。forward/backward 先交换实际流向，bidirectional 两端各画 T，报告 `terminal=tee/arrowheads=0`。
- 自环从实际节点右边界起止，使用扩大的弧；标签放在环外而非退化中点。关系报告记录 self-loop 和标签位置。
- 保留 v3 大字体（实体 8.2、标题 11、区室 8.5、关系 6.5 pt）。英文普通单词不再硬拆，CJK 连续文本和极端 token 可硬换行；节点宽高与关系边界随换行内容更新。
- 检测 CJK 并搜索已知 CJK 字体；没有可用字体时写 `font_warnings` 和 uncertainty，不安装字体、不声称字形完整。
- 保留 SVG 真实文字、可访问名称/描述、语义 data 属性、对比色与冗余编码；DOT 仅为普通生成的真实拓扑伴随文件。

### 2.4 单位安全编码与来源

- 以精确 `(metric,unit)` 分组。单一组可自动绘制；混合组只有显式 `primary_encoding` 才绘制该组，其他组全部列入 excluded 并使 delivery partial；无 primary 时没有任何共享色标，不默认第一项。
- 单值色标改为单色，只设置实际值一个 tick，并标 `single value`。
- 来源审核区分 `verified/unverified/mismatch`。已知值/单位 mismatch 的项从颜色编码排除并披露 partial；advisory 下未核验项可以绘制但逐实体标 `unverified`，不会写成 verified。
- SourceBinder 每次运行缓存来源结果，mapping/validate/render 重复调用不重复提取 PDF 或源文件。

### 2.5 两类编辑隔离

- 保留公开 `edit BASE EDITS --out` JSON-spec 命令和其余 v3 命令；新增 `edit-svg`，`edit` 不再重载实际 SVG。
- JSON 关系的 update/remove 支持 direction 选择器；匹配数量必须恰好为 1，否则失败。显式 `--input-root` 传入来源验证，不再用 shell 当前目录替代。
- `run` 只有 `mode=edit` 才走实际 SVG；`source_svg` 单独出现不会把 generate 变成 edit。
- 实际 SVG 操作 ID 必须显式唯一，源 XML ID 必须唯一；保留 expected-old、源哈希锁、内存全量回滚、源字节不变、非目标 XML tag/attributes/text/tail 比较和 ID 保留。
- 实际 SVG 的 PNG/PDF 只由编辑后的 XML 转换。每格式最多 4 次尝试、外部进程 30 秒超时，无运行时安装。当前导出成功只由本次临时文件原子发布决定，绝不因旧目标存在而成功；失败时 files 中缺失格式为 null。

## 3. 新鲜合成回归

执行：

```bash
python3 -m py_compile scripts/pathway_workbench.py tests/test_pathway_workbench.py
python3 tests/test_pathway_workbench.py
```

结果：**32 个测试，全部通过（OK）**。当前运行时的成功 SVG 转换测试实际执行，没有 skip。测试从零动态创建临时输入，不含正式案例、预置科学答案或原始日志。

覆盖范围：

1. scaffold 不含失败视觉复核；scaffold-to-run 无复核可 success；
2. 成功后的非法重跑及 malformed JSON 均不重用旧产物，并写全 failed 契约；
3. null 自定义值、任意自定义键和缺失转换产物的值感知 incomplete；
4. 动态图例；混合单位无 primary/显式 primary；单值单色单 tick；
5. 三种抑制方向真实 T 端、零箭头；自环标签偏移；
6. 缺失/重复区室、未知区室、非法画布/DPI/rank/像素分配/source_policy 在渲染前失败；
7. JSON 关系方向选择、update/remove 歧义拒绝和正确 input-root；
8. 实际 SVG 文本编辑、非目标保留、源哈希锁、expected-old 第二操作失败全回滚、重复操作/target ID 拒绝；
9. 缺转换器时 edit-svg CLI=3、run=partial、当前 SVG 可用而 PNG/PDF 为 null；
10. 有转换器时 PNG/PDF 从实际编辑 SVG 产生并检查真实签名；
11. 屏蔽 Pillow/Poppler/pypdf 后普通生成和核心签名检查仍通过，深度检查如实 incomplete；
12. SVG/PNG/PDF/DOT 重复渲染哈希一致；
13. 长标签换行、缺 CJK 字体警告、来源 mismatch 排除、advisory unverified 标记、来源缓存；
14. CSV 单位/行号/哈希导入和非有限值拒绝；source_svg 单独出现仍普通生成；所有公开 CLI 命令存在。

## 4. 实际预览检查与驱动的修正

实际生成并查看了 `/tmp/pathway-v6-preview/pathway.png` 和 Poppler 生成的 `/tmp/pathway-v6-preview/work/pathway_pdf_rendercheck.png`。合成图包含三种抑制方向、自反馈、长英文标签、动态图例和显式 primary 的混合指标；PNG/PDF 核心与可用深度检查均通过，混合指标按设计为 partial。

第一次预览发现两个纯测试断言不易暴露的问题：

- `exceptionally` 被硬拆成 `exception/ally`，可读性差；
- 自反馈弧较小，且起止点未考虑长标签导致的扩宽节点，部分弧可能落入节点区域。

据此改为普通英文按词换行（仅 CJK/极端 token 硬拆），预先计算每个节点尺寸，让普通连线与自环都从真实边界起止，并扩大自环。重新生成并查看后，英文单词完整、实体标签均在节点内、自环及其箭头可见、三种抑制 T 端位置可辨、动态图例与单色/单位色标逻辑没有遮挡。

另对实际 supplied SVG 执行 strict source-bound `set_text` 和 ImageMagick 转换，查看 `/tmp/pathway-v6-svg-edit/pathway.png`：显示新文本 `New synthetic label`，非目标 `Preserve me` 保留；源 SVG SHA-256 未变，编辑 SVG/PNG/PDF 均真实存在，PDF 头有效。预览文件均为临时合成检查件，未放入文本-only Skill 资源。

## 5. 限制与未执行事项

- 没有提交 v6，因而没有新平台成绩；aspirational 75 不保证，也不从本地测试数量或局部修复推断分数。
- 未使用网络/外部研究；本轮 REFERENCES 只记录任务审计和本地验证依据，不新增科学引用。
- 当前环境无 CairoSVG/Inkscape/rsvg-convert；实际 SVG 成功导出通过已有 ImageMagick 完成。缺转换器分支由 mock 实际执行，未安装任何依赖。
- CJK 缺字体路径由合成测试强制覆盖并报告；本工具不安装字体，缺字形仍需运行环境解决。
- 密集图仍可能需要显式坐标/拆图；Matplotlib 路由不保证全局无交叉。科学内容和最终图面仍需模型/人工真实复核。
- 实际 SVG 编辑不支持隐式复杂增删、路径文字恢复或任意嵌套文本；转换失败是 partial 而不是伪装成功。
- 可访问性不等于完整 WCAG 认证；PDF 文本可提取不等于整份 PDF 完全可编辑；SBGN-inspired 声明不等于 SBGN 合规。
